"""Style test (DESIGN.md section 10.2).

On positions from my held-out test games, how often does each pick match the move I
actually played?
    patricia   the base engine's best move (MultiPV 1; Patricia unless --engine says otherwise)
    davinci    DaVinci's style choice (one result per margin), in either search mode:
               multipv  among Patricia's top K lines from one search
               verify   Patricia's line 1 from a 70% search, plus the top `checks` style
                        favourites checked by short searches of the position after each
    model      the style model alone, over all legal moves (no engine)

With --book, DaVinci first tries my most common book move in each position (the book is
built without the test games), checked against Patricia like the engine does.

Usage:
    python -m tools.style_test --positions 1000 --movetime 100

Each position gets two fresh searches (ucinewgame before each), so neither benefits
from the other's hash. The K-line search doesn't depend on the margin, so every margin
is evaluated from the same search.
"""

import argparse
import json
import math
import random
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
from multiprocessing.util import Finalize

from style.book import Book
from style.build_dataset import my_positions, read_jsonl, split_of
from style.features import game_phase
from style.model import load_weights, score_moves
from wrapper.base_engine import BaseEngine
from wrapper.engine import BASE_MOVE_OVERHEAD_MS, FULL_STRENGTH
from wrapper.engine import MAIN_SEARCH_SHARE
from wrapper.select import choose_move, from_reply, style_checks, within_margin
from wrapper.uci_parse import Candidate, append_move

PHASES = ("opening", "middlegame", "endgame")

_engine: BaseEngine | None = None
_weights = None
_book: Book | None = None


def _init_worker(engine_path: str, weights_path: str, book_path: str | None) -> None:
    global _engine, _weights, _book
    _book = Book.load(book_path) if book_path else None
    _engine = BaseEngine(engine_path)
    _engine.handshake()
    _engine.set_option("Threads", 1)
    _engine.set_option("Hash", 16)
    _engine.set_option("Skill_Level", FULL_STRENGTH)
    _engine.set_option("Move_Overhead", BASE_MOVE_OVERHEAD_MS)
    _engine.isready()
    _weights = load_weights(weights_path)
    Finalize(_engine, _engine.quit, exitpriority=10)  # quit Patricia cleanly when the worker exits


def _search(fen: str, multipv: int, movetime: int):
    _engine.send("ucinewgame")
    _engine.isready()
    _engine.set_multipv(multipv)
    return _engine.search(f"position fen {fen}", f"go movetime {movetime}", movetime)


def _check(board: chess.Board, fen: str, moves: list[str], total_ms: int) -> list[Candidate]:
    """Score moves by short searches of the position after each (reusing the hash)."""
    candidates = []
    each_ms = max(10, total_ms // max(1, len(moves)))
    for uci in moves:
        after = board.copy(stack=False)
        after.push_uci(uci)
        if after.is_checkmate():
            candidates.append(Candidate(0, 0, uci, None, 1))
            continue
        if after.is_game_over():
            candidates.append(Candidate(0, 0, uci, 0, None))
            continue
        # Same process, no ucinewgame: the checks reuse the main search's hash, as in the engine.
        reply = _engine.search(append_move(f"position fen {fen}", uci), f"go movetime {each_ms}", each_ms)
        if reply.ranked():
            candidates.append(from_reply(uci, reply.ranked()[0]))
    return candidates


def _verify_candidates(board: chess.Board, fen: str, movetime: int, checks: int):
    """Emulates DaVinci's verify mode (wrapper/engine.py DaVinci.verify). Returns the
    candidates and the main search result."""
    main_ms = int(movetime * MAIN_SEARCH_SHARE)
    main = _search(fen, 1, main_ms)
    moves = style_checks(board, _weights, exclude=main.bestmove, count=checks)
    return main.ranked()[:1] + _check(board, fen, moves, movetime - main_ms), main


def _book_pick(board: chess.Board, fen: str, movetime: int, book_margin: int) -> tuple[str | None, bool]:
    """Emulates the engine's book step: (book move or None, whether it passed its check)."""
    move = _book.pick(board) if _book else None
    if move is None:
        return None, False
    main_ms = int(movetime * MAIN_SEARCH_SHARE)
    main = _search(fen, 1, main_ms)
    if main.bestmove == move:
        return move, True
    checked = _check(board, fen, [move], movetime - main_ms)
    ok = bool(main.ranked() and checked and within_margin(main.ranked()[0], checked[0], book_margin))
    return move, ok


def _evaluate(task):
    fen, played, phase, movetime, k, margins, mode, checks, book_margin = task
    board = chess.Board(fen)
    single = _search(fen, 1, movetime)
    book_move, book_ok = _book_pick(board, fen, movetime, book_margin)
    if mode == "verify":
        candidates, _ = _verify_candidates(board, fen, movetime, checks)
    else:
        candidates = _search(fen, k, movetime).ranked()

    legal = list(board.legal_moves)
    model_scores = score_moves(_weights, board, legal)
    model_pick = legal[max(range(len(legal)), key=lambda i: model_scores[i])].uci()

    davinci = {}
    for margin in margins:
        if book_ok:
            davinci[margin] = book_move
            continue
        choice = choose_move(board, candidates, _weights, margin)
        davinci[margin] = choice.move if choice else single.bestmove
    return {
        "phase": phase,
        "played": played,
        "patricia": single.bestmove,
        "model": model_pick,
        "book": book_move,
        "book_ok": book_ok,
        "davinci": davinci,
        "survivors": {m: len(choose_move(board, candidates, _weights, m).survivors)
                      for m in margins if choose_move(board, candidates, _weights, m)},
    }


def sample_positions(games_path: str, n: int, seed: int) -> list[tuple[str, str, int]]:
    """(fen, my move in UCI, phase) for a random sample of my positions in the test games."""
    positions = []
    for game_number, record in enumerate(read_jsonl(games_path)):
        if split_of(game_number) != "test":
            continue
        for board, moves, chosen in my_positions(record):
            positions.append((board.fen(), moves[chosen].uci(), game_phase(board)))
    random.Random(seed).shuffle(positions)
    return positions[:n]


def rate(hits: list[bool]) -> float:
    return sum(hits) / len(hits) if hits else float("nan")


def paired_diff(a: list[bool], b: list[bool]) -> tuple[float, float]:
    """Mean of (a - b) in percentage points and its 95% confidence half-width."""
    diffs = [int(x) - int(y) for x, y in zip(a, b)]
    n = len(diffs)
    mean = sum(diffs) / n
    var = sum((d - mean) ** 2 for d in diffs) / (n - 1) if n > 1 else 0.0
    return 100 * mean, 100 * 1.96 * math.sqrt(var / n)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--games", default="data/games.jsonl")
    parser.add_argument("--engine", default="engines/patricia")
    parser.add_argument("--weights", default="style/weights.json")
    parser.add_argument("--positions", type=int, default=1000)
    parser.add_argument("--movetime", type=int, default=100, help="ms per search")
    parser.add_argument("--mode", choices=("verify", "multipv"), default="verify")
    parser.add_argument("--candidates", type=int, default=5, help="multipv mode: lines")
    parser.add_argument("--checks", type=int, default=2, help="verify mode: style favourites checked")
    parser.add_argument("--book", default=None, help="opening book to try first, e.g. style/book.json")
    parser.add_argument("--book-margin", type=int, default=50, help="BookMargin, tenths of a percent")
    parser.add_argument("--margins", default="0,5,10,15,25,50,100", help="StyleMargin values to evaluate")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default=None, help="save raw results as JSON")
    args = parser.parse_args(argv)

    margins = [int(m) for m in args.margins.split(",")]
    positions = sample_positions(args.games, args.positions, args.seed)
    tasks = [(fen, played, phase, args.movetime, args.candidates, margins, args.mode, args.checks, args.book_margin)
             for fen, played, phase in positions]
    detail = f"K={args.candidates}" if args.mode == "multipv" else f"{args.checks} checks"
    print(f"{len(tasks)} positions from held-out games, {args.movetime} ms per move, "
          f"{args.mode} mode ({detail}), {args.workers} workers")

    start = time.time()
    with ProcessPoolExecutor(args.workers, initializer=_init_worker,
                             initargs=(str(Path(args.engine).resolve()), args.weights, args.book)) as pool:
        results = list(pool.map(_evaluate, tasks, chunksize=8))
    print(f"done in {time.time() - start:.0f}s\n")

    patricia = [r["patricia"] == r["played"] for r in results]
    model = [r["model"] == r["played"] for r in results]
    print(f"{'pick':<24}{'matches me':>11}{'vs base engine':>22}{'avg survivors':>15}")
    print(f"{'Base engine (MultiPV 1)':<24}{100 * rate(patricia):>10.1f}%")
    print(f"{'style model alone':<24}{100 * rate(model):>10.1f}%")
    summary = {"positions": len(results), "patricia": rate(patricia), "model": rate(model), "davinci": {}}
    for m in margins:
        hits = [r["davinci"][m] == r["played"] for r in results]
        diff, ci = paired_diff(hits, patricia)
        surv = [r["survivors"].get(m, 1) for r in results]
        print(f"{f'DaVinci margin {m / 10:g}%':<24}{100 * rate(hits):>10.1f}%"
              f"{f'{diff:+.1f} ± {ci:.1f} pp':>22}{sum(surv) / len(surv):>15.2f}")
        summary["davinci"][m] = {"rate": rate(hits), "diff_pp": diff, "ci_pp": ci}

    in_book = [r for r in results if r["book"]]
    if args.book:
        used = [r for r in in_book if r["book_ok"]]
        print(f"\nBook: {len(in_book)} positions in the book, {len(used)} book moves passed their check; "
              f"those match me {100 * rate([r['book'] == r['played'] for r in used]):.1f}% "
              f"(base engine {100 * rate([r['patricia'] == r['played'] for r in used]):.1f}% there)")

    m = 5 if 5 in margins else margins[0]
    print(f"\nBy phase (DaVinci at margin {m / 10:g}%):")
    for p, name in enumerate(PHASES):
        sub = [r for r in results if r["phase"] == p]
        if sub:
            pat = rate([r["patricia"] == r["played"] for r in sub])
            dav = rate([r["davinci"][m] == r["played"] for r in sub])
            print(f"  {name:<11}{len(sub):>6} positions   base engine {100 * pat:5.1f}%   DaVinci {100 * dav:5.1f}%")

    if args.out:
        Path(args.out).write_text(json.dumps({"summary": summary, "results": results}, indent=1))
        print(f"\nSaved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

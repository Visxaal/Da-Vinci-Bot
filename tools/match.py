"""Engine-vs-engine matches with real clocks (DESIGN.md section 10.3 and 10.5).

    python -m tools.match --a ./davinci --b ./davinci --opts-b StyleOff=true \
        --games 200 --tc 10+0.1 --concurrency 3 --pgn match.pgn

Each opening is played twice with colors swapped. Clocks are wall-clock time measured
by the referee, so the wrapper's own overhead counts. A side loses if it flags, plays an
illegal move, crashes or stops answering.

Adjudication uses only scores reported for MultiPV line 1 (python-chess merges info
lines, so a multi-line engine's last score may belong to another line):
    win   a side reports >= 1000 cp (or a mate) for itself on 4 consecutive own moves
    draw  after move 40, a side reports |score| <= 10 cp on 10 consecutive own moves
"""

import argparse
import math
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import chess
import chess.engine
import chess.pgn

# 50 well-known balanced openings, as UCI moves from the start position.
OPENINGS = [
    "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6",                     # Ruy Lopez
    "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5",                     # Italian
    "e2e4 e7e5 g1f3 g8f6 f3e5 d7d6",                     # Petroff
    "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6",  # Najdorf
    "e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 e7e5",  # Sveshnikov
    "e2e4 c7c5 g1f3 e7e6 d2d4 c5d4 f3d4 b8c6",           # Taimanov
    "e2e4 c7c5 b1c3 b8c6 g2g3 g7g6",                     # Closed Sicilian
    "e2e4 c7c5 c2c3 g8f6 e4e5 f6d5",                     # Alapin
    "e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 c1g5 f8e7",           # French Classical
    "e2e4 e7e6 d2d4 d7d5 b1d2 c7c5",                     # French Tarrasch
    "e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6",           # French Advance
    "e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5",           # Caro-Kann Classical
    "e2e4 c7c6 d2d4 d7d5 e4e5 c8f5",                     # Caro-Kann Advance
    "e2e4 d7d6 d2d4 g8f6 b1c3 g7g6",                     # Pirc
    "e2e4 g7g6 d2d4 f8g7 b1c3 d7d6",                     # Modern
    "e2e4 d7d5 e4d5 d8d5 b1c3 d5a5",                     # Scandinavian
    "e2e4 g8f6 e4e5 f6d5 d2d4 d7d6",                     # Alekhine
    "e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4 g8f6",           # Scotch
    "e2e4 e7e5 b1c3 g8f6 f2f4 d7d5",                     # Vienna
    "e2e4 e7e5 g1f3 b8c6 f1b5 g8f6 e1g1 f6e4",           # Berlin
    "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8e7",           # Two Knights, quiet
    "e2e4 e7e5 g1f3 d7d6 d2d4 g8f6",                     # Philidor
    "e2e4 c7c5 g1f3 d7d6 f1b5 c8d7",                     # Moscow
    "e2e4 c7c5 g1f3 g7g6 d2d4 c5d4 f3d4 b8c6",           # Accelerated Dragon
    "e2e4 c7c5 g1f3 b8c6 f1b5 g7g6",                     # Rossolimo
    "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7",           # Queen's Gambit Declined
    "d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4",           # Slav
    "d2d4 d7d5 c2c4 d5c4 g1f3 g8f6 e2e3 e7e6",           # Queen's Gambit Accepted
    "d2d4 g8f6 c2c4 e7e6 g1f3 d7d5 b1c3 c7c6",           # Semi-Slav
    "d2d4 d7d5 c2c4 e7e6 b1c3 c7c5",                     # Tarrasch
    "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4",                     # Nimzo-Indian
    "d2d4 g8f6 c2c4 e7e6 g1f3 b7b6",                     # Queen's Indian
    "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6",           # King's Indian
    "d2d4 g8f6 c2c4 g7g6 b1c3 d7d5",                     # Grunfeld
    "d2d4 g8f6 c2c4 c7c5 d4d5 e7e6",                     # Benoni
    "d2d4 g8f6 c2c4 e7e6 g2g3 d7d5",                     # Catalan
    "d2d4 f7f5 g2g3 g8f6 f1g2 g7g6",                     # Dutch Leningrad
    "d2d4 g8f6 g1f3 e7e6 c1g5 c7c5",                     # Torre
    "d2d4 d7d5 c1f4 g8f6 e2e3 c7c5",                     # London
    "d2d4 g8f6 c2c4 e7e6 g1f3 c7c5 d4d5 e6d5",           # Modern Benoni via Nf3
    "c2c4 e7e5 b1c3 g8f6 g1f3 b8c6",                     # English Four Knights
    "c2c4 c7c5 b1c3 b8c6 g2g3 g7g6",                     # Symmetrical English
    "c2c4 g8f6 b1c3 e7e6 e2e4 d7d5",                     # Mikenas
    "c2c4 e7e6 b1c3 d7d5 d2d4 f8e7",                     # QGD via English
    "g1f3 d7d5 g2g3 g8f6 f1g2 g7g6",                     # King's Indian Attack
    "g1f3 g8f6 c2c4 b7b6 g2g3 c8b7",                     # Reti, double fianchetto
    "g1f3 d7d5 c2c4 e7e6 g2g3 g8f6",                     # Reti
    "b2b3 e7e5 c1b2 b8c6 e2e3 g8f6",                     # Larsen
    "f2f4 d7d5 g1f3 g8f6 e2e3 g7g6",                     # Bird
    "e2e4 e7e5 g1f3 b8c6 b1c3 g8f6",                     # Four Knights
]

MAX_PLIES = 400
WIN_CP, WIN_MOVES = 1000, 4
DRAW_CP, DRAW_MOVES, DRAW_AFTER_MOVE = 10, 10, 40


@dataclass
class EngineConfig:
    command: str
    options: dict = field(default_factory=dict)
    name: str = ""

    def open(self) -> chess.engine.SimpleEngine:
        engine = chess.engine.SimpleEngine.popen_uci(self.command.split())
        if self.options:
            engine.configure(self.options)
        return engine


def parse_tc(tc: str) -> tuple[float, float]:
    """'10+0.1' -> (10.0, 0.1) seconds."""
    base, _, inc = tc.partition("+")
    return float(base), float(inc or 0)


def parse_opts(items: list[str]) -> dict:
    opts = {}
    for item in items:
        key, _, value = item.partition("=")
        low = value.lower()
        opts[key] = True if low == "true" else False if low == "false" else int(value) if value.lstrip("-").isdigit() else value
    return opts


def _score_for_mover(info: dict, color: chess.Color) -> int | None:
    """Line-1 score from the mover's point of view, in cp (mates as +-100000), else None."""
    if info.get("multipv", 1) != 1 or "score" not in info or info.get("lowerbound") or info.get("upperbound"):
        return None
    return info["score"].pov(color).score(mate_score=100000)


def play_game(opening: str, white: EngineConfig, black: EngineConfig, base_s: float, inc_s: float) -> dict:
    board = chess.Board()
    for uci in opening.split():
        board.push_uci(uci)
    start_ply = board.ply()
    clocks = {chess.WHITE: base_s, chess.BLACK: base_s}
    configs = {chess.WHITE: white, chess.BLACK: black}
    engines = {}
    win_streak = {chess.WHITE: 0, chess.BLACK: 0}
    draw_streak = {chess.WHITE: 0, chess.BLACK: 0}
    result, reason = None, None
    max_think = 0.0

    try:
        for color in (chess.WHITE, chess.BLACK):
            try:
                engines[color] = configs[color].open()
            except (chess.engine.EngineError, chess.engine.EngineTerminatedError, OSError) as e:
                result, reason = ("0-1" if color == chess.WHITE else "1-0"), f"{configs[color].name} failed to start: {e}"
                break

        while result is None:
            outcome = board.outcome(claim_draw=True)
            if outcome is not None:
                result, reason = outcome.result(), outcome.termination.name.lower()
                break
            if board.ply() >= MAX_PLIES:
                result, reason = "1/2-1/2", "max length"
                break

            side = board.turn
            loss = "0-1" if side == chess.WHITE else "1-0"
            limit = chess.engine.Limit(white_clock=clocks[chess.WHITE], black_clock=clocks[chess.BLACK],
                                       white_inc=inc_s, black_inc=inc_s)
            t0 = time.monotonic()
            try:
                play = engines[side].play(board, limit, info=chess.engine.INFO_SCORE)
            except (chess.engine.EngineError, chess.engine.EngineTerminatedError) as e:
                result, reason = loss, f"{configs[side].name} crashed or misbehaved: {e}"
                break
            used = time.monotonic() - t0
            max_think = max(max_think, used)
            clocks[side] -= used
            if clocks[side] < 0:
                result, reason = loss, f"{configs[side].name} lost on time"
                break
            clocks[side] += inc_s
            if play.move is None or play.move not in board.legal_moves:
                result, reason = loss, f"{configs[side].name} played illegal move {play.move}"
                break

            score = _score_for_mover(play.info, side)
            if score is not None:
                win_streak[side] = win_streak[side] + 1 if abs(score) >= WIN_CP else 0
                draw_streak[side] = draw_streak[side] + 1 if abs(score) <= DRAW_CP else 0
                if win_streak[side] >= WIN_MOVES:
                    winner = side if score > 0 else not side
                    result, reason = ("1-0" if winner == chess.WHITE else "0-1"), "adjudicated win"
                if draw_streak[side] >= DRAW_MOVES and board.fullmove_number > DRAW_AFTER_MOVE:
                    result, reason = "1/2-1/2", "adjudicated draw"
            board.push(play.move)
    finally:
        for engine in engines.values():
            try:
                engine.quit()
            except Exception:
                engine.close()

    game = chess.pgn.Game.from_board(board)
    game.headers.update({"White": white.name, "Black": black.name, "Result": result, "Termination": reason,
                         "Opening": opening})
    return {"result": result, "reason": reason, "plies": board.ply() - start_ply, "max_think": max_think,
            "pgn": str(game), "white": white.name, "black": black.name}


def elo_from_score(score: float) -> float:
    score = min(max(score, 1e-6), 1 - 1e-6)
    return -400 * math.log10(1 / score - 1)


def summarize(points: list[float]) -> tuple[float, float, float]:
    """Elo of A with a 95% interval, from A's per-game points (1, 0.5, 0)."""
    n = len(points)
    mean = sum(points) / n
    var = sum((p - mean) ** 2 for p in points) / n
    half = 1.96 * math.sqrt(var / n)
    return elo_from_score(mean), elo_from_score(mean - half), elo_from_score(mean + half)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Engine match with real clocks.")
    parser.add_argument("--a", required=True, help="command for engine A")
    parser.add_argument("--b", required=True, help="command for engine B")
    parser.add_argument("--opts-a", nargs="*", default=[], help="UCI options for A, e.g. StyleOff=false")
    parser.add_argument("--opts-b", nargs="*", default=[], help="UCI options for B")
    parser.add_argument("--name-a", default="A")
    parser.add_argument("--name-b", default="B")
    parser.add_argument("--games", type=int, default=200)
    parser.add_argument("--tc", default="10+0.1", help="base+increment in seconds")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--pgn", default=None)
    args = parser.parse_args(argv)

    a = EngineConfig(args.a, parse_opts(args.opts_a), args.name_a)
    b = EngineConfig(args.b, parse_opts(args.opts_b), args.name_b)
    base_s, inc_s = parse_tc(args.tc)
    schedule = []
    for i in range(args.games):
        opening = OPENINGS[(i // 2) % len(OPENINGS)]
        schedule.append((opening, a, b) if i % 2 == 0 else (opening, b, a))

    points, reasons, problems = [], Counter(), []
    max_think = 0.0
    lock = threading.Lock()
    pgn_file = open(args.pgn, "w") if args.pgn else None
    start = time.time()
    print(f"{args.name_a} vs {args.name_b}: {args.games} games at {args.tc}, concurrency {args.concurrency}", flush=True)

    with ThreadPoolExecutor(args.concurrency) as pool:
        futures = [pool.submit(play_game, *job, base_s, inc_s) for job in schedule]
        for done, future in enumerate(as_completed(futures), 1):
            g = future.result()
            a_white = g["white"] == args.name_a
            pts = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}[g["result"]]
            with lock:
                points.append(pts if a_white else 1 - pts)
                reasons[g["reason"].split(":")[0]] += 1
                max_think = max(max_think, g["max_think"])
                if any(word in g["reason"] for word in ("time", "illegal", "crash", "failed")):
                    problems.append(g["reason"])
                if pgn_file:
                    pgn_file.write(g["pgn"] + "\n\n")
                    pgn_file.flush()
            if done % 10 == 0 or done == len(futures):
                w = points.count(1.0)
                d = points.count(0.5)
                l = points.count(0.0)
                elo, lo, hi = summarize(points)
                print(f"  {done:>4}/{len(futures)}  +{w} ={d} -{l}  Elo {elo:+.0f} [{lo:+.0f}, {hi:+.0f}]"
                      f"  ({time.time() - start:.0f}s)", flush=True)

    if pgn_file:
        pgn_file.close()
    elo, lo, hi = summarize(points)
    print(f"\n{args.name_a} vs {args.name_b}: +{points.count(1.0)} ={points.count(0.5)} -{points.count(0.0)}")
    print(f"Elo of {args.name_a}: {elo:+.1f}  (95% interval {lo:+.1f} to {hi:+.1f})")
    print(f"Longest single think: {max_think:.2f}s")
    print("Endings: " + ", ".join(f"{k} {v}" for k, v in reasons.most_common()))
    print(f"Time losses, illegal moves, crashes: {len(problems)}")
    for p in problems:
        print(f"  {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

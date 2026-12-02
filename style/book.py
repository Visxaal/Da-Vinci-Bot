"""Opening book from my own games: in positions I've reached often, play my moves.

    python -m style.book data/games.jsonl --out style/book.json

Positions are keyed by EPD (board, side to move, castling, en passant), so transpositions
merge. Only my moves are counted, only in the first `max_ply` plies, and only positions I
reached at least `min_count` times are kept. The held-out test games are left out, so the
style test isn't scored on games the book learned from.
"""

import argparse
import json
import random
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

import chess

from style.build_dataset import read_jsonl, split_of

DEFAULT_MAX_PLY = 20  # my first 10 moves
DEFAULT_MIN_COUNT = 3


def build_book(records: Iterable[dict], min_count: int = DEFAULT_MIN_COUNT,
               max_ply: int = DEFAULT_MAX_PLY) -> dict[str, dict[str, int]]:
    """{epd: {my move in UCI: times played}} for positions I reached at least min_count times."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for record in records:
        me = chess.WHITE if record["my_color"] == "white" else chess.BLACK
        board = chess.Board()
        for san in record["san_moves"][:max_ply]:
            move = board.parse_san(san)
            if board.turn == me:
                counts[board.epd()][move.uci()] += 1
            board.push(move)
    return {epd: dict(moves) for epd, moves in counts.items() if sum(moves.values()) >= min_count}


class Book:
    def __init__(self, positions: dict[str, dict[str, int]]):
        self.positions = positions

    @classmethod
    def load(cls, path: str | Path) -> "Book":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f)["positions"])

    def save(self, path: str | Path, meta: dict) -> None:
        data = {"meta": meta, "positions": self.positions}
        Path(path).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    def entry(self, board: chess.Board) -> dict[str, int]:
        """My legal book moves in this position with their counts ({} if none)."""
        moves = self.positions.get(board.epd(), {})
        legal = {m.uci() for m in board.legal_moves}
        return {uci: n for uci, n in moves.items() if uci in legal}

    def pick(self, board: chess.Board, sample: bool = False, rng: random.Random | None = None) -> str | None:
        """My most common move here (ties: alphabetical), or with sample=True a move drawn in
        proportion to how often I played it. None if the position isn't in the book."""
        moves = self.entry(board)
        if not moves:
            return None
        if sample:
            ucis = sorted(moves)
            return (rng or random).choices(ucis, weights=[moves[u] for u in ucis])[0]
        return min(moves, key=lambda u: (-moves[u], u))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build my opening book from games.jsonl.")
    parser.add_argument("games", help="normalized games, e.g. data/games.jsonl")
    parser.add_argument("--out", default="style/book.json")
    parser.add_argument("--min-count", type=int, default=DEFAULT_MIN_COUNT)
    parser.add_argument("--max-ply", type=int, default=DEFAULT_MAX_PLY)
    args = parser.parse_args(argv)

    records = [r for n, r in enumerate(read_jsonl(args.games)) if split_of(n) != "test"]
    positions = build_book(records, args.min_count, args.max_ply)
    meta = {"games": len(records), "min_count": args.min_count, "max_ply": args.max_ply,
            "excludes": "held-out test games"}
    Book(positions).save(args.out, meta)
    print(f"Book: {len(positions)} positions from {len(records)} games -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

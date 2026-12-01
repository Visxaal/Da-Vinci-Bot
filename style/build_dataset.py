"""Turn data/games.jsonl into training examples for the style model.

One example per position where it's my move and there are at least 2 legal moves:
the features of every legal move, plus which one I played.

Usage:
    python -m style.build_dataset data/games.jsonl --out style/dataset.npz

Storage is "ragged" (like a sparse CSR matrix), because positions have different
numbers of legal moves and moves have different numbers of active features:

    feat      all active feature indices, concatenated
    move_ptr  move m's features are feat[move_ptr[m]:move_ptr[m+1]]
    pos_ptr   position p's moves are moves pos_ptr[p]..pos_ptr[p+1]-1
    label     index (within its position) of the move I played
    phase     game_phase() of each position: 0 opening, 1 middlegame, 2 endgame
    game      game number of each position (its line in games.jsonl, from 0)
"""

import argparse
import json
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import chess
import numpy as np

from style.features import features, game_phase

SPLITS = ("train", "val", "test")
FIELDS = ("feat", "move_ptr", "pos_ptr", "label", "phase", "game")


@dataclass
class Dataset:
    feat: np.ndarray
    move_ptr: np.ndarray
    pos_ptr: np.ndarray
    label: np.ndarray
    phase: np.ndarray
    game: np.ndarray

    @property
    def n_positions(self) -> int:
        return len(self.pos_ptr) - 1

    @property
    def n_moves(self) -> int:
        return len(self.move_ptr) - 1

    @cached_property
    def n_legal(self) -> np.ndarray:
        """Number of legal moves in each position."""
        return np.diff(self.pos_ptr)

    @cached_property
    def move_pos(self) -> np.ndarray:
        """For each move, the position it belongs to."""
        return np.repeat(np.arange(self.n_positions), self.n_legal)

    @cached_property
    def chosen(self) -> np.ndarray:
        """For each position, the global move index of the move I played."""
        return self.pos_ptr[:-1] + self.label


def my_positions(record: dict) -> Iterator[tuple[chess.Board, list[chess.Move], int]]:
    """Yield (board, legal moves, index of the move I played) for each of my turns with 2+ legal moves.
    Each board is a separate copy."""
    me = chess.WHITE if record["my_color"] == "white" else chess.BLACK
    board = chess.Board()
    for san in record["san_moves"]:
        move = board.parse_san(san)
        if board.turn == me:
            legal = list(board.legal_moves)
            if len(legal) >= 2:
                yield board.copy(stack=False), legal, legal.index(move)
        board.push(move)


def split_of(game_number: int) -> str:
    """Split by game, never by position, so one game's positions can't leak across splits."""
    remainder = game_number % 10
    if remainder == 9:
        return "test"
    if remainder == 8:
        return "val"
    return "train"


class _Builder:
    def __init__(self):
        self.feat: list[int] = []
        self.move_ptr = [0]
        self.pos_ptr = [0]
        self.label: list[int] = []
        self.phase: list[int] = []
        self.game: list[int] = []

    def add(self, board: chess.Board, moves: list[chess.Move], chosen: int, game_number: int) -> None:
        for move in moves:
            self.feat.extend(features(board, move))
            self.move_ptr.append(len(self.feat))
        self.pos_ptr.append(len(self.move_ptr) - 1)
        self.label.append(chosen)
        self.phase.append(game_phase(board))
        self.game.append(game_number)

    def finish(self) -> Dataset:
        return Dataset(
            feat=np.array(self.feat, dtype=np.int32),
            move_ptr=np.array(self.move_ptr, dtype=np.int64),
            pos_ptr=np.array(self.pos_ptr, dtype=np.int64),
            label=np.array(self.label, dtype=np.int32),
            phase=np.array(self.phase, dtype=np.int8),
            game=np.array(self.game, dtype=np.int32),
        )


def build(records: Iterable[dict]) -> dict[str, Dataset]:
    """Build train/val/test datasets. A record's game number is its position in `records`."""
    builders = {name: _Builder() for name in SPLITS}
    for game_number, record in enumerate(records):
        builder = builders[split_of(game_number)]
        for board, moves, chosen in my_positions(record):
            builder.add(board, moves, chosen, game_number)
    return {name: builder.finish() for name, builder in builders.items()}


def save_npz(path: str | Path, splits: dict[str, Dataset]) -> None:
    arrays = {f"{name}_{field}": getattr(ds, field) for name, ds in splits.items() for field in FIELDS}
    np.savez_compressed(path, **arrays)


def load_npz(path: str | Path) -> dict[str, Dataset]:
    with np.load(path) as data:
        return {name: Dataset(**{field: data[f"{name}_{field}"] for field in FIELDS}) for name in SPLITS}


def read_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the style-model dataset from games.jsonl.")
    parser.add_argument("games", help="normalized games, e.g. data/games.jsonl")
    parser.add_argument("--out", required=True, help="output .npz, e.g. style/dataset.npz")
    args = parser.parse_args(argv)

    start = time.time()
    splits = build(read_jsonl(args.games))
    save_npz(args.out, splits)

    print(f"Built in {time.time() - start:.0f}s -> {args.out}")
    for name, ds in splits.items():
        games = len(set(ds.game.tolist()))
        print(f"  {name:<6}{games:>6} games{ds.n_positions:>8} positions{ds.n_moves:>10} moves")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

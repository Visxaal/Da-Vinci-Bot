"""Milestone 3: style/build_dataset.py."""

import chess
import numpy as np
import pytest

from style.build_dataset import Dataset, build, load_npz, my_positions, save_npz, split_of
from style.features import features, game_phase


def record(san_moves, my_color="white"):
    return {
        "src": "chesscom", "time_class": "blitz", "my_color": my_color, "result": "W",
        "termination": "", "date": "2026-01-01T00:00:00Z", "link": "x", "san_moves": san_moves,
    }


def test_my_positions_white():
    positions = list(my_positions(record(["e4", "e5", "Nf3"])))
    assert len(positions) == 2
    board, moves, chosen = positions[0]
    assert board.fen() == chess.STARTING_FEN
    assert len(moves) == 20
    assert moves[chosen] == chess.Move.from_uci("e2e4")
    board, moves, chosen = positions[1]
    assert len(moves) == 29
    assert moves[chosen] == chess.Move.from_uci("g1f3")


def test_my_positions_black_skips_forced_move():
    # After 1. e4 f6 2. Qh5+ Black's only legal move is g6, so that position is skipped.
    positions = list(my_positions(record(["e4", "f6", "Qh5+", "g6", "Nf3", "Nc6"], my_color="black")))
    played = [moves[chosen] for _, moves, chosen in positions]
    assert played == [chess.Move.from_uci("f7f6"), chess.Move.from_uci("b8c6")]
    assert all(board.turn == chess.BLACK for board, _, _ in positions)


def test_my_positions_boards_are_independent():
    # Each yielded board is a snapshot, not the same object mutated later.
    positions = list(my_positions(record(["e4", "e5", "Nf3", "Nc6", "Bb5"])))
    fens = [board.fen() for board, _, _ in positions]
    assert len(set(fens)) == 3


def test_my_positions_empty_game():
    assert list(my_positions(record([]))) == []


@pytest.mark.parametrize(
    "game_number, split",
    [(0, "train"), (7, "train"), (8, "val"), (9, "test"), (18, "val"), (19, "test"), (20, "train")],
)
def test_split_of(game_number, split):
    assert split_of(game_number) == split


def test_build_layout():
    games = [record(["e4", "e5", "Nf3"]), record(["d4", "d5", "c4", "e6"], my_color="black")]
    splits = build(games)
    ds = splits["train"]  # game numbers 0 and 1 are both train
    assert splits["val"].n_positions == 0 and splits["test"].n_positions == 0
    assert ds.n_positions == 4  # 2 white positions + 2 black positions
    assert ds.pos_ptr[0] == 0 and ds.pos_ptr[-1] == ds.n_moves
    assert ds.move_ptr[0] == 0 and ds.move_ptr[-1] == len(ds.feat)
    assert len(ds.label) == len(ds.phase) == len(ds.game) == ds.n_positions
    assert list(ds.game) == [0, 0, 1, 1]

    # The stored features of every move match features() exactly (no train/serve skew).
    expected = []
    for rec in games:
        for board, moves, chosen in my_positions(rec):
            expected.append((moves, chosen, game_phase(board), [features(board, m) for m in moves]))
    for p, (moves, chosen, phase, feats) in enumerate(expected):
        lo, hi = ds.pos_ptr[p], ds.pos_ptr[p + 1]
        assert hi - lo == len(moves)
        assert ds.label[p] == chosen
        assert ds.phase[p] == phase
        for j, move_feats in enumerate(feats):
            m = lo + j
            assert list(ds.feat[ds.move_ptr[m]:ds.move_ptr[m + 1]]) == move_feats


def test_build_splits_by_game():
    games = [record(["e4", "e5", "Nf3"]) for _ in range(10)]
    splits = build(games)
    assert set(splits["train"].game) == set(range(8))
    assert set(splits["val"].game) == {8}
    assert set(splits["test"].game) == {9}


def test_npz_round_trip(tmp_path):
    splits = build([record(["e4", "e5", "Nf3"]) for _ in range(10)])
    path = tmp_path / "ds.npz"
    save_npz(path, splits)
    loaded = load_npz(path)
    assert set(loaded) == {"train", "val", "test"}
    for name in splits:
        for field in ("feat", "move_ptr", "pos_ptr", "label", "phase", "game"):
            np.testing.assert_array_equal(getattr(loaded[name], field), getattr(splits[name], field))


def test_move_pos_and_chosen():
    ds = Dataset(
        feat=np.array([1, 2, 3, 4, 5], dtype=np.int32),
        move_ptr=np.array([0, 1, 2, 3, 4, 5]),
        pos_ptr=np.array([0, 2, 5]),
        label=np.array([1, 0], dtype=np.int32),
        phase=np.array([0, 1], dtype=np.int8),
        game=np.array([0, 0], dtype=np.int32),
    )
    assert list(ds.move_pos) == [0, 0, 1, 1, 1]
    assert list(ds.chosen) == [1, 2]
    assert list(ds.n_legal) == [2, 3]

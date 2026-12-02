"""Milestone 3: style/model.py, the serving side used by the engine."""

import json

import chess
import numpy as np
import pytest

from style.features import FEATURE_VERSION, NUM_FEATURES, features
from style.model import WeightsError, load_weights, score_moves
from style.train import save_weights


def test_load_round_trip(tmp_path):
    path = tmp_path / "w.json"
    w = np.linspace(-1, 1, NUM_FEATURES)
    save_weights(path, w, {})
    np.testing.assert_allclose(load_weights(path), w, atol=1e-6)


def test_load_rejects_other_feature_version(tmp_path):
    path = tmp_path / "w.json"
    save_weights(path, np.zeros(NUM_FEATURES), {})
    data = json.loads(path.read_text())
    data["feature_version"] = FEATURE_VERSION + "-old"
    path.write_text(json.dumps(data))
    with pytest.raises(WeightsError, match="feature version"):
        load_weights(path)


def test_load_rejects_wrong_length(tmp_path):
    path = tmp_path / "w.json"
    save_weights(path, np.zeros(NUM_FEATURES), {})
    data = json.loads(path.read_text())
    data["weights"] = data["weights"][:-1]
    path.write_text(json.dumps(data))
    with pytest.raises(WeightsError):
        load_weights(path)


def test_score_moves_is_sum_of_feature_weights():
    rng = np.random.default_rng(0)
    w = rng.normal(size=NUM_FEATURES)
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
    moves = list(board.legal_moves)
    scores = score_moves(w, board, moves)
    assert len(scores) == len(moves)
    for move, score in zip(moves, scores):
        assert score == pytest.approx(sum(w[i] for i in features(board, move)))

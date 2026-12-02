"""Milestone 3: style/train.py."""

import json
import math

import numpy as np
import pytest

from style.build_dataset import Dataset
from style.features import FEATURE_VERSION, NUM_FEATURES
from style.train import evaluate, log_probs, loss_and_grad, move_scores, save_weights, top_weights, train


def tiny():
    """Two positions. Position 0: moves {774}, {775}. Position 1: moves {774, 776}, {777}, {778}.
    Chosen: move 0 in position 0, move 2 in position 1."""
    return Dataset(
        feat=np.array([774, 775, 774, 776, 777, 778], dtype=np.int32),
        move_ptr=np.array([0, 1, 2, 4, 5, 6]),
        pos_ptr=np.array([0, 2, 5]),
        label=np.array([0, 2], dtype=np.int32),
        phase=np.array([0, 2], dtype=np.int8),
        game=np.array([0, 1], dtype=np.int32),
    )


def weights(**values):
    w = np.zeros(NUM_FEATURES)
    for k, v in values.items():
        w[int(k[1:])] = v
    return w


def test_move_scores():
    w = weights(f774=1.0, f776=0.5, f778=-2.0)
    np.testing.assert_allclose(move_scores(w, tiny()), [1.0, 0.0, 1.5, 0.0, -2.0])


def test_log_probs_by_hand():
    w = weights(f774=1.0, f776=0.5, f778=-2.0)
    lp = log_probs(move_scores(w, tiny()), tiny())
    z0 = math.exp(1.0) + 1
    z1 = math.exp(1.5) + 1 + math.exp(-2.0)
    np.testing.assert_allclose(
        lp,
        [1.0 - math.log(z0), -math.log(z0), 1.5 - math.log(z1), -math.log(z1), -2.0 - math.log(z1)],
    )


def test_log_probs_stable_for_huge_scores():
    w = weights(f774=1000.0)
    lp = log_probs(move_scores(w, tiny()), tiny())
    assert np.all(np.isfinite(lp))


def test_loss_by_hand():
    w = weights(f774=1.0, f776=0.5, f778=-2.0)
    loss, _ = loss_and_grad(w, tiny(), l2=0.0)
    z0 = math.exp(1.0) + 1
    z1 = math.exp(1.5) + 1 + math.exp(-2.0)
    expected = -((1.0 - math.log(z0)) + (-2.0 - math.log(z1))) / 2
    assert loss == pytest.approx(expected)


def test_gradient_matches_finite_differences():
    rng = np.random.default_rng(0)
    w = rng.normal(size=NUM_FEATURES) * 0.3
    ds = tiny()
    l2 = 0.01
    _, grad = loss_and_grad(w, ds, l2=l2)
    for i in [774, 775, 776, 777, 778, 0, 500]:
        e = np.zeros(NUM_FEATURES)
        e[i] = 1e-6
        numeric = (loss_and_grad(w + e, ds, l2)[0] - loss_and_grad(w - e, ds, l2)[0]) / 2e-6
        assert grad[i] == pytest.approx(numeric, rel=1e-4, abs=1e-8), i


def synthetic(n_positions=300, seed=1):
    """Positions of 5 moves each. Each move has a random 'square' feature, and exactly one
    move per position also has 774 ('gives check'). That move is always the one chosen."""
    rng = np.random.default_rng(seed)
    feat, move_ptr, pos_ptr, label = [], [0], [0], []
    for _ in range(n_positions):
        target = int(rng.integers(5))
        for j in range(5):
            move_feats = [int(rng.integers(0, 768))]
            if j == target:
                move_feats.append(774)
            feat.extend(sorted(move_feats))
            move_ptr.append(len(feat))
        pos_ptr.append(len(move_ptr) - 1)
        label.append(target)
    return Dataset(
        feat=np.array(feat, dtype=np.int32),
        move_ptr=np.array(move_ptr),
        pos_ptr=np.array(pos_ptr),
        label=np.array(label, dtype=np.int32),
        phase=np.zeros(n_positions, dtype=np.int8),
        game=np.arange(n_positions, dtype=np.int32),
    )


def test_train_learns_obvious_preference():
    w, history = train(synthetic(seed=1), synthetic(seed=2), max_steps=200)
    assert w[774] == max(w)
    assert history[-1]["train_loss"] < history[0]["train_loss"]
    assert evaluate(w, synthetic(seed=3))["top1"] == 1.0


def test_train_early_stops():
    w, history = train(synthetic(seed=1), synthetic(seed=2), max_steps=5000, patience=5)
    assert len(history) < 5000


def test_evaluate_top_k_and_ties():
    ds = tiny()
    # All-zero weights: every move ties. Ties break by move order, so position 0 (chosen
    # first move) is a top-1 hit, and position 1 (chosen third move) is rank 3: top-3 only.
    m = evaluate(np.zeros(NUM_FEATURES), ds)
    assert m["positions"] == 2
    assert m["top1"] == 0.5
    assert m["top3"] == 1.0
    assert m["random_top1"] == pytest.approx((1 / 2 + 1 / 3) / 2)
    assert m["mean_log_likelihood"] == pytest.approx(-(math.log(2) + math.log(3)) / 2)
    assert m["by_phase"]["opening"] == {"positions": 1, "top1": 1.0, "top3": 1.0}
    assert m["by_phase"]["endgame"] == {"positions": 1, "top1": 0.0, "top3": 1.0}
    assert m["by_phase"]["middlegame"] == {"positions": 0, "top1": None, "top3": None}


def test_evaluate_perfect_weights():
    m = evaluate(weights(f774=5.0, f778=10.0), tiny())
    # Position 0: 774 wins (chosen). Position 1: 778 (chosen) beats 774+776.
    assert m["top1"] == 1.0


def test_top_weights_skips_square_features():
    w = np.zeros(NUM_FEATURES)
    w[5] = 100.0  # a square feature: ignored
    w[774] = 2.0
    w[810] = 1.0
    w[780] = -3.0
    best, worst = top_weights(w, k=2)
    assert best == [(774, "gives check", 2.0), (810, "pawn storm", 1.0)]
    assert worst[0] == (780, "lands on undefended attacked square", -3.0)


def test_save_weights(tmp_path):
    path = tmp_path / "weights.json"
    w = np.arange(NUM_FEATURES) / 1000
    save_weights(path, w, {"top1": 0.3})
    data = json.loads(path.read_text())
    assert data["feature_version"] == FEATURE_VERSION
    assert data["num_features"] == NUM_FEATURES
    assert isinstance(data["model_version"], str)
    assert data["metrics"] == {"top1": 0.3}
    np.testing.assert_allclose(data["weights"], w, atol=1e-6)

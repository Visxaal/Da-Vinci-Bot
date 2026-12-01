"""Milestone 6: wrapper/select.py, the style choice among the base engine's candidates."""

import math

import chess
import numpy as np
import pytest

from style.features import NUM_FEATURES
from wrapper.select import choose_move, win_prob
from wrapper.uci_parse import Candidate


def c(multipv, move, cp=None, mate=None, depth=12):
    return Candidate(multipv=multipv, depth=depth, move=move, cp=cp, mate=mate)


def prefer(*indices, value=5.0):
    """Weights that like the given feature indices."""
    w = np.zeros(NUM_FEATURES)
    for i in indices:
        w[i] = value
    return w


START = chess.Board()
RANK_PLUS_2 = 805  # e.g. a2a4, e2e4: pawn double steps
KNIGHT_TO_C3 = 384 + 1 * 64 + 18
PAWN_TO_E4 = 384 + 0 * 64 + 28  # only e2e4 has it; b1c3 is also a "rank +2" move


def test_win_prob():
    assert win_prob(c(1, "e2e4", cp=0)) == pytest.approx(50.0)
    assert win_prob(c(1, "e2e4", cp=100)) == pytest.approx(100 / (1 + math.exp(-0.368208)))
    assert win_prob(c(1, "e2e4", mate=3)) == 100.0
    assert win_prob(c(1, "e2e4", mate=-2)) == 0.0


def test_picks_style_favourite_within_margin():
    candidates = [c(1, "d2d4", cp=30), c(2, "e2e4", cp=25), c(3, "b1c3", cp=0)]
    choice = choose_move(START, candidates, prefer(RANK_PLUS_2, KNIGHT_TO_C3), margin=15)
    # b1c3 is 30 cp worse (about 2.8% win probability): outside 1.5%. d2d4 and e2e4 both
    # get the rank +2 weight and tie on style, so Patricia's order decides.
    assert choice.move == "d2d4"
    assert choice.survivors == ["d2d4", "e2e4"]


def test_style_overrides_engine_order():
    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=25)]
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15)
    assert choice.move == "e2e4"
    assert choice.engine_move == "b1c3"
    assert choice.overridden


def test_margin_zero_keeps_only_equal_scores():
    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=29)]
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=0).move == "b1c3"


def test_wide_margin():
    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=0)]
    # 30 cp is about 2.8% win probability.
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=25).move == "b1c3"
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=30).move == "e2e4"


def test_forced_mate_is_never_overridden():
    candidates = [c(1, "b1c3", mate=5), c(2, "e2e4", mate=7)]
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4), margin=100)
    assert choice.move == "b1c3"
    assert "mate" in choice.reason


def test_never_walk_into_mate_when_best_is_not_mated():
    # Best line is very bad but not a forced loss; a mated line is within the margin by
    # win probability, but must still be dropped.
    candidates = [c(1, "b1c3", cp=-1500), c(2, "e2e4", mate=-4)]  # wp 0.4 vs 0
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15)
    assert choice.move == "b1c3"


def test_all_lines_mated_style_can_choose():
    candidates = [c(1, "b1c3", mate=-3), c(2, "e2e4", mate=-3)]
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15).move == "e2e4"


def test_illegal_and_duplicate_candidates_skipped():
    candidates = [c(1, "b1c3", cp=30), c(2, "e2e5", cp=29), c(3, "b1c3", cp=28), c(4, "e2e4", cp=28)]
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15)
    assert choice.survivors == ["b1c3", "e2e4"]
    assert choice.move == "e2e4"


def test_illegal_top_line_uses_first_legal_as_best():
    candidates = [c(1, "e2e5", cp=500), c(2, "b1c3", cp=30), c(3, "e2e4", cp=29)]
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15).move == "e2e4"


def test_no_usable_candidates():
    assert choose_move(START, [], prefer(), margin=15) is None
    assert choose_move(START, [c(1, "e2e5", cp=0)], prefer(), margin=15) is None


def test_reason_mentions_scores():
    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=25)]
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15)
    assert "e2e4" in choice.reason and "b1c3" in choice.reason

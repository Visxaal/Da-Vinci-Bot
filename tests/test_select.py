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


# --- Little DaVinci: sampling -----------------------------------------------------

def test_survivor_probabilities():
    from wrapper.select import survivor_probabilities

    assert survivor_probabilities([0.0, 0.0], 1.0) == pytest.approx([0.5, 0.5])
    assert survivor_probabilities([0.0, math.log(3)], 1.0) == pytest.approx([0.25, 0.75])
    # Higher temperature flattens: log(3) at T=2 is like sqrt(3) odds.
    assert survivor_probabilities([0.0, math.log(3)], 2.0) == pytest.approx([1 / (1 + 3**0.5), 3**0.5 / (1 + 3**0.5)])
    assert sum(survivor_probabilities([5.0, -2.0, 0.3, 1000.0], 0.7)) == pytest.approx(1.0)


def test_sampling_follows_style_probabilities():
    import random

    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=29)]
    weights = prefer(PAWN_TO_E4, value=math.log(3))  # e2e4 is 3x as likely as b1c3
    rng = random.Random(1)
    picks = [choose_move(START, candidates, weights, margin=15, temperature=1.0, rng=rng).move for _ in range(4000)]
    assert picks.count("e2e4") / len(picks) == pytest.approx(0.75, abs=0.03)


def test_sampling_reports_probabilities():
    import random

    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=29)]
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4, value=math.log(3)), margin=15,
                         temperature=1.0, rng=random.Random(0))
    assert choice.probabilities == pytest.approx([0.25, 0.75])
    assert "sampled" in choice.reason


def test_sampling_keeps_safety_rules():
    import random

    rng = random.Random(0)
    weights = prefer(PAWN_TO_E4, value=50.0)  # overwhelmingly likes e2e4
    # Outside the margin: never sampled.
    far = [c(1, "b1c3", cp=300), c(2, "e2e4", cp=-300)]
    assert all(choose_move(START, far, weights, 100, 1.0, rng).move == "b1c3" for _ in range(200))
    # Forced mate: always played.
    mate = [c(1, "b1c3", mate=3), c(2, "e2e4", cp=2000)]
    assert all(choose_move(START, mate, weights, 1000, 1.0, rng).move == "b1c3" for _ in range(200))
    # Walking into mate: never, even with a huge margin.
    doom = [c(1, "b1c3", cp=-1500), c(2, "e2e4", mate=-2)]
    assert all(choose_move(START, doom, weights, 1000, 1.0, rng).move == "b1c3" for _ in range(200))


def test_temperature_zero_is_deterministic_favourite():
    candidates = [c(1, "b1c3", cp=30), c(2, "e2e4", cp=29)]
    choice = choose_move(START, candidates, prefer(PAWN_TO_E4, value=0.1), margin=15, temperature=0.0)
    assert choice.move == "e2e4" and choice.probabilities is None


# --- Verify mode helpers -------------------------------------------------------------

def test_from_reply_flips_scores():
    from wrapper.select import from_reply

    assert from_reply("e2e4", c(1, "e7e5", cp=-20, depth=11)) == Candidate(0, 11, "e2e4", 20, None)
    assert from_reply("e2e4", c(1, "e7e5", mate=-3)).mate == 3  # they get mated: my mate
    assert from_reply("e2e4", c(1, "e7e5", mate=2)).mate == -2  # they mate me


def test_style_checks_ranks_by_style_and_excludes_best():
    from wrapper.select import style_checks

    weights = prefer(PAWN_TO_E4, value=3.0)
    weights[KNIGHT_TO_C3] = 2.0
    assert style_checks(START, weights, exclude=None, count=2) == ["e2e4", "b1c3"]
    assert style_checks(START, weights, exclude="e2e4", count=1) == ["b1c3"]
    assert style_checks(START, weights, exclude="e2e4", count=0) == []


def test_verified_candidates_go_through_choose_move():
    from wrapper.select import from_reply

    # Main search: b1c3 +30. Check of e2e4: opponent's best reply scores -25 for them.
    candidates = [c(1, "b1c3", cp=30), from_reply("e2e4", c(1, "e7e5", cp=-25))]
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15).move == "e2e4"
    # If the check shows e2e4 is much worse, Patricia's move stands.
    candidates = [c(1, "b1c3", cp=30), from_reply("e2e4", c(1, "e7e5", cp=120))]
    assert choose_move(START, candidates, prefer(PAWN_TO_E4), margin=15).move == "b1c3"


def test_within_margin():
    from wrapper.select import within_margin

    assert within_margin(c(1, "b1c3", cp=30), c(0, "e2e4", cp=25), 15)
    assert not within_margin(c(1, "b1c3", cp=30), c(0, "e2e4", cp=-30), 15)
    assert within_margin(c(1, "b1c3", cp=30), c(0, "e2e4", cp=-30), 100)
    assert not within_margin(c(1, "b1c3", mate=4), c(0, "e2e4", cp=900), 1000)  # never give up mate
    assert not within_margin(c(1, "b1c3", cp=-1500), c(0, "e2e4", mate=-3), 1000)  # never walk into mate

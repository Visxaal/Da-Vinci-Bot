"""The style choice (DESIGN.md section 6, steps 4 to 7).

Among the base engine's MultiPV candidates, keep the ones whose win probability is
within `margin` tenths of a percent of the best line, then play the one the style
model scores highest (ties go to the engine's order).

With a temperature above 0 (Little DaVinci), sample instead: each survivor is played
with probability proportional to exp(style score / temperature). At temperature 1 that's
exactly the style model's own P(move), restricted to the survivors.
"""

import math
import random
from dataclasses import dataclass

import chess
import numpy as np

from style.model import score_moves
from wrapper.uci_parse import Candidate

WP_SCALE = 0.00368208


def win_prob(candidate: Candidate) -> float:
    """Win probability in percent for the side to move. Mate for me is 100, mate against me is 0."""
    if candidate.mate is not None:
        return 100.0 if candidate.mate > 0 else 0.0
    return 100.0 / (1.0 + math.exp(-WP_SCALE * candidate.cp))


def _mated(candidate: Candidate) -> bool:
    return candidate.mate is not None and candidate.mate <= 0


def within_margin(best: Candidate, candidate: Candidate, margin: int) -> bool:
    """Is `candidate` acceptable next to the engine's `best` line? Same rules as choose_move:
    a forced mate is never given up, and a move into a forced loss is never accepted when
    the best line isn't one."""
    if best.mate is not None and best.mate > 0:
        return candidate.move == best.move
    if _mated(candidate) and not _mated(best):
        return False
    return win_prob(best) - win_prob(candidate) <= margin / 10


@dataclass(frozen=True)
class Choice:
    move: str
    engine_move: str  # the best legal candidate (the engine's preference)
    survivors: list[str]  # candidates inside the margin, in engine order
    reason: str
    probabilities: list[float] | None = None  # sampling probability of each survivor (temperature > 0)

    @property
    def overridden(self) -> bool:
        return self.move != self.engine_move


def survivor_probabilities(scores: list[float], temperature: float) -> list[float]:
    """Softmax of style scores at the given temperature (> 0)."""
    top = max(scores)
    exps = [math.exp((s - top) / temperature) for s in scores]
    total = sum(exps)
    return [e / total for e in exps]


def choose_move(
    board: chess.Board,
    candidates: list[Candidate],
    weights: np.ndarray,
    margin: int,
    temperature: float = 0.0,
    rng: random.Random | None = None,
) -> Choice | None:
    """Pick a move from `candidates` (in engine order). `margin` is in tenths of a percent of
    win probability (15 = 1.5%). `temperature` 0 plays the style favourite; above 0 it samples.
    Returns None if no candidate is a legal move."""
    usable: list[Candidate] = []
    seen = set()
    for cand in candidates:
        try:
            move = chess.Move.from_uci(cand.move)
        except ValueError:
            continue
        if move in board.legal_moves and cand.move not in seen:
            usable.append(cand)
            seen.add(cand.move)
    if not usable:
        return None

    best = usable[0]
    if best.mate is not None and best.mate > 0:
        return Choice(best.move, best.move, [best.move], f"forced mate in {best.mate}: no style override")

    best_wp = win_prob(best)
    survivors = [
        cand for cand in usable
        if best_wp - win_prob(cand) <= margin / 10 and (_mated(best) or not _mated(cand))
    ]
    moves = [chess.Move.from_uci(cand.move) for cand in survivors]
    scores = score_moves(weights, board, moves)
    probabilities = None
    if temperature > 0:
        probabilities = survivor_probabilities(scores, temperature)
        pick = (rng or random).choices(range(len(survivors)), weights=probabilities)[0]
        detail = ", ".join(
            f"{cand.move} wp {win_prob(cand):.1f} p {p:.2f}" for cand, p in zip(survivors, probabilities)
        )
        reason = f"sampled {survivors[pick].move} (engine {best.move}) among {len(survivors)}: {detail}"
    else:
        pick = max(range(len(survivors)), key=lambda i: (scores[i], -i))  # ties: engine order
        detail = ", ".join(
            f"{cand.move} wp {win_prob(cand):.1f} style {score:+.2f}" for cand, score in zip(survivors, scores)
        )
        if pick == 0:
            reason = f"style agrees with engine among {len(survivors)}: {detail}"
        else:
            reason = f"style prefers {survivors[pick].move} over {best.move}: {detail}"
    return Choice(survivors[pick].move, best.move, [cand.move for cand in survivors], reason, probabilities)


def from_reply(move: str, reply: Candidate) -> Candidate:
    """Turn the opponent's best line in the position after `move` into a candidate for `move`,
    from my point of view. Their mate in k is my mate in -k, and vice versa."""
    return Candidate(
        multipv=0,
        depth=reply.depth,
        move=move,
        cp=None if reply.cp is None else -reply.cp,
        mate=None if reply.mate is None else -reply.mate,
    )


def style_checks(board: chess.Board, weights: np.ndarray, exclude: str | None, count: int) -> list[str]:
    """The `count` legal moves the style model likes most, other than `exclude` (in UCI)."""
    moves = [m for m in board.legal_moves if m.uci() != exclude]
    if not moves or count <= 0:
        return []
    scores = score_moves(weights, board, moves)
    ranked = sorted(range(len(moves)), key=lambda i: -scores[i])
    return [moves[i].uci() for i in ranked[:count]]

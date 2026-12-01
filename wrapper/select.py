"""The style choice (DESIGN.md section 6, steps 4 to 7).

Among the base engine's MultiPV candidates, keep the ones whose win probability is
within `margin` tenths of a percent of the best line, then play the one the style
model scores highest. Ties go to the engine's order.
"""

import math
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


@dataclass(frozen=True)
class Choice:
    move: str
    engine_move: str  # the best legal candidate (the engine's preference)
    survivors: list[str]  # candidates inside the margin, in engine order
    reason: str

    @property
    def overridden(self) -> bool:
        return self.move != self.engine_move


def choose_move(board: chess.Board, candidates: list[Candidate], weights: np.ndarray, margin: int) -> Choice | None:
    """Pick a move from `candidates` (in engine order). `margin` is in tenths of a percent of
    win probability (15 = 1.5%). Returns None if no candidate is a legal move."""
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
    pick = max(range(len(survivors)), key=lambda i: (scores[i], -i))  # ties: engine order

    detail = ", ".join(
        f"{cand.move} wp {win_prob(cand):.1f} style {score:+.2f}" for cand, score in zip(survivors, scores)
    )
    if pick == 0:
        reason = f"style agrees with engine among {len(survivors)}: {detail}"
    else:
        reason = f"style prefers {survivors[pick].move} over {best.move}: {detail}"
    return Choice(survivors[pick].move, best.move, [cand.move for cand in survivors], reason)

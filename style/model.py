"""Serving side of the style model: load weights.json and score candidate moves.

Score of a move = sum of the weights of its active features (DESIGN.md section 5).
The engine wrapper uses this; training uses the vectorized version in style/train.py.
"""

import json
from pathlib import Path

import chess
import numpy as np

from style.features import FEATURE_VERSION, NUM_FEATURES, features


class WeightsError(ValueError):
    """weights.json doesn't match the current feature code."""


def load_weights(path: str | Path) -> np.ndarray:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("feature_version") != FEATURE_VERSION:
        raise WeightsError(
            f"{path} was trained with feature version {data.get('feature_version')!r}, "
            f"but style/features.py is {FEATURE_VERSION!r}. Retrain the model."
        )
    weights = np.asarray(data.get("weights", []), dtype=np.float64)
    if weights.shape != (NUM_FEATURES,):
        raise WeightsError(f"{path} has {weights.size} weights, expected {NUM_FEATURES}.")
    return weights


def score_moves(weights: np.ndarray, board: chess.Board, moves: list[chess.Move]) -> list[float]:
    """Style score of each move (higher = more like me)."""
    return [float(weights[features(board, move)].sum()) for move in moves]

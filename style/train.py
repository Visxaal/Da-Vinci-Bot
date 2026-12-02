"""Train the style model: a conditional logit over each position's legal moves.

    score(move)        = sum of weights of its active features
    P(move | position) = softmax of scores over that position's legal moves
    loss               = mean negative log-likelihood of the move I played + l2 * |w|^2

Full-batch Adam with early stopping on the validation games. Reports metrics on
the held-out test games and saves style/weights.json.

Usage:
    python -m style.train style/dataset.npz --out style/weights.json
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np

from style.build_dataset import Dataset, load_npz
from style.features import FEATURE_VERSION, NUM_FEATURES, NO_CAPTURE, feature_name

MODEL_VERSION = "m1"
PHASES = ("opening", "middlegame", "endgame")


def move_scores(w: np.ndarray, ds: Dataset) -> np.ndarray:
    """Score of every move in the dataset."""
    if ds.n_moves == 0:
        return np.zeros(0)
    return np.add.reduceat(w[ds.feat], ds.move_ptr[:-1])


def log_probs(scores: np.ndarray, ds: Dataset) -> np.ndarray:
    """log P(move | its position) for every move: a log-softmax within each position."""
    if ds.n_positions == 0:
        return np.zeros(0)
    starts = ds.pos_ptr[:-1]
    shifted = scores - np.maximum.reduceat(scores, starts)[ds.move_pos]  # for numerical stability
    log_z = np.log(np.add.reduceat(np.exp(shifted), starts))
    return shifted - log_z[ds.move_pos]


def nll(w: np.ndarray, ds: Dataset) -> float:
    """Mean negative log-likelihood of my moves, without regularization."""
    return float(-log_probs(move_scores(w, ds), ds)[ds.chosen].mean())


def loss_and_grad(w: np.ndarray, ds: Dataset, l2: float) -> tuple[float, np.ndarray]:
    lp = log_probs(move_scores(w, ds), ds)
    n = ds.n_positions
    loss = -lp[ds.chosen].sum() / n + l2 * float(w @ w)

    # d(loss)/d(score) is P(move) - [move is the one I played], averaged over positions.
    d_scores = np.exp(lp)
    d_scores[ds.chosen] -= 1.0
    d_scores /= n
    # Each move's gradient flows to every one of its active features.
    grad = np.bincount(ds.feat, weights=np.repeat(d_scores, np.diff(ds.move_ptr)), minlength=NUM_FEATURES)
    return loss, grad + 2 * l2 * w


def train(
    train_ds: Dataset,
    val_ds: Dataset,
    l2: float = 1e-4,
    lr: float = 0.05,
    max_steps: int = 500,
    patience: int = 20,
    log_every: int = 0,
) -> tuple[np.ndarray, list[dict]]:
    """Full-batch Adam. Stops when validation loss hasn't improved for `patience` steps,
    and returns the weights with the best validation loss, plus the loss history."""
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    w = np.zeros(NUM_FEATURES)
    m = np.zeros(NUM_FEATURES)
    v = np.zeros(NUM_FEATURES)
    best_w, best_val, since_best = w.copy(), np.inf, 0
    history = []

    for step in range(1, max_steps + 1):
        train_loss, grad = loss_and_grad(w, train_ds, l2)
        m = beta1 * m + (1 - beta1) * grad
        v = beta2 * v + (1 - beta2) * grad**2
        w = w - lr * (m / (1 - beta1**step)) / (np.sqrt(v / (1 - beta2**step)) + eps)

        val_loss = nll(w, val_ds) if val_ds.n_positions else train_loss
        history.append({"step": step, "train_loss": train_loss, "val_loss": val_loss})
        if log_every and step % log_every == 0:
            print(f"  step {step:>4}  train {train_loss:.4f}  val {val_loss:.4f}")

        if val_loss < best_val - 1e-6:
            best_w, best_val, since_best = w.copy(), val_loss, 0
        else:
            since_best += 1
            if since_best >= patience:
                break
    return best_w, history


def evaluate(w: np.ndarray, ds: Dataset) -> dict:
    """Top-1 / top-3 accuracy, mean log-likelihood, random baselines, and accuracy by phase.
    Ties between moves are broken by move order (as the engine does)."""
    scores = move_scores(w, ds)
    lp = log_probs(scores, ds)
    n = ds.n_positions

    chosen_score = scores[ds.chosen][ds.move_pos]
    local_index = np.arange(ds.n_moves) - ds.pos_ptr[:-1][ds.move_pos]
    ahead = (scores > chosen_score) | ((scores == chosen_score) & (local_index < ds.label[ds.move_pos]))
    rank = np.bincount(ds.move_pos, weights=ahead, minlength=n)
    top1, top3 = rank == 0, rank < 3

    def mean(x):
        return float(np.mean(x)) if len(x) else None

    return {
        "positions": n,
        "top1": mean(top1),
        "top3": mean(top3),
        "mean_log_likelihood": mean(lp[ds.chosen]),
        "random_top1": mean(1 / ds.n_legal),
        "random_top3": mean(np.minimum(3, ds.n_legal) / ds.n_legal),
        "by_phase": {
            name: {
                "positions": int((ds.phase == p).sum()),
                "top1": mean(top1[ds.phase == p]),
                "top3": mean(top3[ds.phase == p]),
            }
            for p, name in enumerate(PHASES)
        },
    }


def top_weights(w: np.ndarray, k: int = 20) -> tuple[list[tuple], list[tuple]]:
    """The k largest and k smallest non-square weights, as (index, name, weight)."""
    indices = [i for i in range(NO_CAPTURE, NUM_FEATURES) if i != 811]
    ordered = sorted(indices, key=lambda i: w[i])
    as_rows = lambda idx: [(i, feature_name(i), float(w[i])) for i in idx]  # noqa: E731
    return as_rows(ordered[::-1][:k]), as_rows(ordered[:k])


def save_weights(path: str | Path, w: np.ndarray, metrics: dict) -> None:
    data = {
        "model_version": MODEL_VERSION,
        "feature_version": FEATURE_VERSION,
        "num_features": NUM_FEATURES,
        "metrics": metrics,
        "weights": [round(float(x), 6) for x in w],
    }
    Path(path).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def _pct(x):
    return "   -  " if x is None else f"{100 * x:5.1f}%"


def print_report(name: str, metrics: dict) -> None:
    print(f"\n{name}: {metrics['positions']} positions")
    print(f"  top-1 {_pct(metrics['top1'])}   (random {_pct(metrics['random_top1'])})")
    print(f"  top-3 {_pct(metrics['top3'])}   (random {_pct(metrics['random_top3'])})")
    print(f"  mean log-likelihood {metrics['mean_log_likelihood']:.3f}")
    for phase, m in metrics["by_phase"].items():
        print(f"  {phase:<11}{m['positions']:>7} positions  top-1 {_pct(m['top1'])}  top-3 {_pct(m['top3'])}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train the style model.")
    parser.add_argument("dataset", help="dataset from style.build_dataset, e.g. style/dataset.npz")
    parser.add_argument("--out", default="style/weights.json")
    parser.add_argument("--l2", type=float, default=1e-4)
    parser.add_argument("--lr", type=float, default=0.05)
    parser.add_argument("--max-steps", type=int, default=500)
    parser.add_argument("--patience", type=int, default=20)
    args = parser.parse_args(argv)

    splits = load_npz(args.dataset)
    start = time.time()
    print("Training (full-batch Adam, early stopping on validation games)")
    w, history = train(
        splits["train"], splits["val"], l2=args.l2, lr=args.lr,
        max_steps=args.max_steps, patience=args.patience, log_every=25,
    )
    best = min(history, key=lambda h: h["val_loss"])
    print(f"Stopped after {len(history)} steps in {time.time() - start:.0f}s; "
          f"best validation loss {best['val_loss']:.4f} at step {best['step']}")

    metrics = {name: evaluate(w, ds) for name, ds in splits.items()}
    for name in ("train", "test"):
        print_report(name, metrics[name])

    best_rows, worst_rows = top_weights(w)
    print("\nLargest positive style weights:")
    for i, name, value in best_rows:
        print(f"  {value:+.3f}  {name}  [{i}]")
    print("\nLargest negative style weights:")
    for i, name, value in worst_rows:
        print(f"  {value:+.3f}  {name}  [{i}]")

    save_weights(args.out, w, {"test": metrics["test"], "val": metrics["val"], "steps": len(history)})
    print(f"\nSaved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

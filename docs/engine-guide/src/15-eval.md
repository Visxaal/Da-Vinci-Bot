# Hand-crafted evaluation and Texel tuning

Even though you'll end with NNUE (chapter 16), build a hand-crafted evaluation (HCE) first:

- It makes the engine strong enough to generate **useful training data** for your first network.
- Writing it teaches you what positions are about.
- Tuning it teaches you the data pipeline you'll reuse for NNUE.

## Material and piece-square tables

The base is material plus a **piece-square table** (PST) per piece: a bonus or penalty for standing on each square. Write tables from White's point of view, and look up `sq ^ 56` for Black.

**Tapered evaluation:** what's good in the middlegame (king safety, keeping pieces) differs from the endgame (active king, passed pawns). Keep two scores, `mg` and `eg`, and blend them by the material left:

```cpp
// phase weights: N=1, B=1, R=2, Q=4 per piece; the starting position totals 24
int phase = std::min(24, 1 * knights + 1 * bishops + 2 * rooks + 4 * queens);
int score = (mg * phase + eg * (24 - phase)) / 24;
```

Store PST and term values as packed (mg, eg) pairs, so every term is tapered.

**Starting values** (these are *starting points*; tuning will move them):

| Piece | Middlegame | Endgame |
|---|---|---|
| Pawn | 82 | 94 |
| Knight | 337 | 281 |
| Bishop | 365 | 297 |
| Rook | 477 | 512 |
| Queen | 1025 | 936 |

Initialise the PSTs to small hand-written patterns (centralise knights, keep the king in the corner in the middlegame and in the centre in the endgame, advance pawns), then let tuning fill in the details. Don't spend hours hand-crafting 384 numbers.

## Terms worth adding, roughly by value

1. **Mobility:** for each knight, bishop, rook and queen, count attacked squares not occupied by your pieces and not attacked by enemy pawns. Score with a small table per piece type, indexed by the count.
2. **Passed pawns:** no enemy pawns in front of the pawn or on adjacent files. Give a bonus by rank (tapered: large in the endgame), more if the path is clear or the square ahead is defended.
3. **King safety:** count attacks by enemy pieces on the squares around your king ("king zone"), weighted by piece type. Turn the total into a penalty with a superlinear table, since one attacker is nothing and four is lethal. Add pawn shield and open files near the king.
4. **Pawn structure:** doubled, isolated and backward pawns, and connected or phalanx bonuses. Cache pawn terms in a **pawn hash table** keyed by a pawn-only Zobrist key. It's a big speedup.
5. **Bishop pair** bonus.
6. **Rooks** on open or half-open files, and on the 7th rank.
7. **Threats:** pieces attacked by pawns or lesser pieces, hanging pieces.
8. **Tempo:** a small bonus for the side to move (around 10 to 20 cp).

**Rule:** every term must be SPRT-tested (chapter 17). Many "obviously good" terms lose Elo because they slow the search down more than they help.

## Evaluation symmetry test

Flip the board colours (mirror vertically, swap colours, swap the side to move, mirror castling and en passant). The evaluation must be identical from the side to move's point of view. Run it over thousands of positions. It catches an astonishing number of bugs: a wrong `sq ^ 56`, a pawn direction, an asymmetric mask.

```cpp
assert(evaluate(p) == evaluate(flip(p)));
```

## Texel tuning

The idea: find evaluation weights that best **predict game results**. Take many positions labelled with the final result of their game (1 = White won, 0.5 draw, 0 = Black won). Convert the evaluation (White's view, in cp) into an expected score with a sigmoid:

```text
expected(q) = 1 / (1 + 10^(-K * q / 400))
```

Then minimise the mean squared error between `expected(eval(position))` and the result:

```text
E = (1/N) * Σ (R_i - expected(q_i))²
```

**Procedure:**

1. **Data:** 1 to 10 million positions from your own engine's self-play games (chapter 16 describes generating them), or from Patricia's datagen tool (`engines/src/Patricia-5.1/engine/datagen/`) if you're happy to learn from Patricia's play. Keep only **quiet** positions: not in check, and quiescence search returns the static eval (no pending captures). Skip the first ~8 plies (book) and positions after the game is decided.
2. **Fit K first,** with the current weights fixed: try K from 0.5 to 2.0 and keep the K with the lowest E. Then keep K fixed.
3. **Optimise the weights.** If your eval is *linear* in its weights (every term is weight × feature count, tapered), you can extract each position's feature counts once (a "trace") and do the whole optimisation in numpy, with gradient descent or Adam, in seconds per epoch. It's the same kind of problem as DaVinci's style model training, in `style/train.py`.
4. **Plug the new weights in and SPRT** against the old ones. A lower E doesn't guarantee more Elo, so the SPRT decides.

**Gradient for a linear, tapered eval:** with `q_i = Σ_j w_j · f_ij` (mg/eg blending folded into the features), `σ_i = expected(q_i)`, and `c = K · ln(10) / 400`:

```text
∂E/∂w_j = (2/N) * Σ_i (σ_i - R_i) * σ_i * (1 - σ_i) * c * f_ij
```

Use Adam with learning rate ~1 (in centipawn units) and a few hundred epochs over the full dataset. Watch E fall, and stop when it flattens.

**Typical gain:** tuning a hand-written HCE is often worth 100+ Elo, sometimes much more for a first-time eval.

## What to expect

A solid tuned HCE with the search of chapter 12 can reach around 2700 to 2900 on engine lists. Classical Stockfish did far more with HCE, but the Elo curve flattens. NNUE is where the next big jump comes from.

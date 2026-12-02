# NNUE: a neural network evaluation

**NNUE** ("Efficiently Updatable Neural Network", originally from computer shogi) is a small neural network that is cheap to evaluate, because its huge first layer is updated *incrementally* as pieces move. Every top engine uses one. Patricia's README describes its net as a **768x2 → 768 → 1 perspective** network trained on 2.4 billion positions. You'll build the same *shape*, smaller, trained on your own data.

## The architecture: (768 → N) × 2 → 1

**Inputs:** 768 binary features = 2 colours × 6 piece types × 64 squares. Feature `(colour, piece, square)` is 1 if that piece is on that square.

**Perspective:** the net evaluates the position twice, once from each side's point of view. From **White's perspective**, the index of a piece is

```text
index_white(c, pt, sq) = c * 384 + pt * 64 + sq
```

From **Black's perspective**, colours are swapped and the board is flipped vertically:

```text
index_black(c, pt, sq) = (c ^ 1) * 384 + pt * 64 + (sq ^ 56)
```

So the network always sees "my pieces" first, from "my side" of the board.

**Feature transformer (the first layer):** a weight matrix `W` of 768 × N (N = hidden size, for example 256 to start and 768+ later) and a bias `b` of N values. Each perspective's **accumulator** is

```text
acc[persp] = b + Σ_{active features f} W[f]
```

That's just a sum of rows. There are at most 32 active features: one per piece on the board.

**Output layer:** concatenate the side to move's accumulator and the other side's, apply an activation, and take a dot product with 2N output weights, plus a bias:

```text
out = Σ_k act(acc[stm][k]) * w_out[k] + Σ_k act(acc[!stm][k]) * w_out[N + k] + b_out
```

**Activations:** **CReLU** `clamp(x, 0, 1)` or **SCReLU** `clamp(x, 0, 1)²`. SCReLU is the common choice now, and usually a little stronger.

## Why it's fast: incremental updates

A quiet move changes two features (piece off `from`, piece on `to`), a capture three, castling four. So instead of re-summing 32 rows, update the accumulator:

```text
acc[persp] += W[index(piece, to)] - W[index(piece, from)]          (quiet move)
acc[persp] -= W[index(captured, capsq)]                            (capture: one more)
```

per perspective. That's 2N additions instead of 32N. Keep an **accumulator stack**, one per ply: copying N int16 values per ply is cheap, or you can recompute lazily. Let `make_move` push and `unmake` pop.

**Debug check:** after every move in debug builds, recompute the accumulators from scratch and compare. Same idea as the hash check in perft.

## Quantisation (integers, not floats)

Inference uses integers for speed:

- Feature-transformer weights and biases are quantised by **QA = 255** and stored as `int16`.
- Output weights are quantised by **QB = 64** (`int16`), and the output bias by **QA × QB**.
- **SCReLU in integers:** `v = clamp(acc, 0, QA)`, then `v * v` is at scale **QA²**. Multiplied by an output weight (scale QB), the products are at scale **QA² · QB**.

So, to get centipawns with an eval scale of **SCALE = 400** (the network is trained to predict `sigmoid(eval / 400)`-style targets):

```cpp
int64_t sum = 0;
for (int k = 0; k < N; k++) {
    int32_t a = std::clamp<int32_t>(acc_stm[k], 0, QA);
    int32_t o = std::clamp<int32_t>(acc_opp[k], 0, QA);
    sum += int64_t(a * a) * w_out[k] + int64_t(o * o) * w_out[N + k];   // scale QA*QA*QB
}
sum /= QA;                                               // scale QA*QB
sum += b_out;                                            // bias stored at scale QA*QB
int eval_cp = int(sum * SCALE / (QA * QB));              // centipawns
```

**Watch for overflow.** One worst-case term is 255² × 127 ≈ 8.3 × 10<sup>6</sup>, and there are 2N of them. With N = 768 the worst case is about 1.3 × 10<sup>10</sup>, far beyond `int32_t` (about 2.1 × 10<sup>9</sup>). Real sums are much smaller, since most activations aren't saturated and weights have mixed signs, but don't rely on that. Accumulate in `int64_t` as above, or in `int32_t` per perspective and combine in `int64_t` (see the NEON note below).

These constants must match how the trainer exported the net. bullet's `simple` example includes inference code (per its README). Read it, and copy down its constants and weight order, before going offline.

## NEON on Apple Silicon

The two hot loops are the accumulator update (int16 add/sub over N values) and the output dot product. Clang auto-vectorises simple loops quite well at `-O3`, so measure first. Hand-written NEON for the dot product:

```cpp
#include <arm_neon.h>
// acc and weights are int16_t arrays, N a multiple of 8, QA = 255
int32x4_t total = vdupq_n_s32(0);
const int16x8_t zero = vdupq_n_s16(0), qa = vdupq_n_s16(255);
for (int k = 0; k < N; k += 8) {
    int16x8_t v = vminq_s16(vmaxq_s16(vld1q_s16(acc + k), zero), qa);     // clamp to [0, QA]
    int16x8_t w = vld1q_s16(weights + k);
    int16x8_t vw = vmulq_s16(v, w);              // v * w fits in int16 because |w| <= 128 and v <= 255
    // SCReLU: (v*v)*w = v * (v*w): widen-multiply v by (v*w) into int32
    total = vmlal_s16(total, vget_low_s16(v), vget_low_s16(vw));
    total = vmlal_high_s16(total, v, vw);
}
int64_t sum = vaddvq_s32(total);   // one perspective; do the other the same way and add in int64
```

The `v * (v * w)` trick, multiplying in int16 first and widening only once, is the standard way to keep SCReLU fast. It's exact only if every output weight satisfies `|w| ≤ 128` (so `255 · |w|` fits in int16). Check how your trainer clips output weights before quantisation, and assert the bound when loading the net.

**Lane overflow:** each int32 lane collects 2 × N/8 products of at most about 8.3 × 10<sup>6</sup>. For N ≤ 768 that's at most about 1.6 × 10<sup>9</sup> per lane per perspective, which fits. So reduce each perspective with `vaddvq_s32` and add the two in int64. For N > 768, split the loop into chunks and reduce more often.

The accumulator update is plain `vaddq_s16`/`vsubq_s16` over 8 lanes at a time.

**Test NEON against scalar.** This NEON code was written for Apple Silicon and couldn't be compiled on the x86 machine this guide was built on, so treat it as a careful sketch. Keep the scalar version, and in debug builds compare both on thousands of random accumulators (with in-range weights) before trusting the fast path. The bench node count must also be unchanged when you switch between them.

Patricia's `simd.h` only has AVX2 and AVX-512 paths. On your Mac it runs a generic fallback (about 0.4× of its AVX2 speed on x86, as measured in DaVinci's design doc). **Your engine can beat Patricia on your hardware here.**

## Generating training data

Your network learns from positions labelled with a search score and/or a game result. Self-play data generation:

1. Start from the initial position, and play **8 to 9 random legal moves** (a different random opening each game). Skip openings that are already lopsided (|search score| > 1000 cp at the end).
2. Play the game out with a **fixed node limit** (for example 5,000 to 10,000 nodes per move): fast, and roughly constant quality.
3. Record each position with the engine's **search score (from White's point of view)** and, after the game ends, the **result**.
4. **Filter:** skip positions in check, positions where the best move is a capture or promotion ("noisy"), and positions with mate scores.
5. Adjudicate decided games early to save time. Each game yields 50 to 150 positions.

Write it in **bullet's text format**, one position per line:

```text
<FEN> | <score> | <result>
```

where `score` is **White-relative centipawns**, and `result` is White-relative `1.0`, `0.5` or `0.0`. bullet's `bullet-utils` can convert, shuffle and validate these files. Its docs recommend a binary "binpack" format for large datasets, and the text format is fine to start.

**How much data?** A first net trains usefully on ~20 to 100 million positions. Strong nets use billions. Data generation is embarrassingly parallel: run one process per core overnight. Your M-series Air at ~1 million nodes per second per core produces roughly a few million positions per hour per core at 5,000 nodes per move.

Patricia also has a data generator (`engine/datagen/`). Using its data is legal (MIT licence) and fast, but then your net learns *Patricia's* judgement. Using your own engine is the "fully yours" path.

## Training with bullet

bullet is a Rust library for training NNUE-style networks. Per its README, training runs on NVIDIA (`cuda`), AMD (`rocm`), and **Apple Silicon (`metal`)** GPUs, so your Mac can train. Its `examples/simple.rs` trains exactly a `(768 → N)x2 → 1` network and includes example inference code.

```bash
cargo run -r --example simple --features metal
```

Before going offline, read through `examples/simple.rs` and note these settings (they must match your inference code):

- hidden size `N`, activation (SCReLU), `QA`, `QB`, `SCALE`;
- the **wdl** blend, which mixes the search score and the game result in the target (0.0 = pure score, 1.0 = pure result; 0.0 to 0.4 is common);
- learning rate schedule, superbatches (epochs), batch size;
- the output file format (raw quantised weights in a fixed order), and how the example's inference code reads them.

**Iterate:** train net 1 on HCE self-play data, embed it, generate new data *with net 1*, train net 2 on that, and so on. Each generation gets stronger. SPRT each new net against the previous one (chapter 17).

## Embedding the net in the binary

Load-on-startup from a file works, but embedding avoids "file not found" in GUIs and lichess-bot, and keeps `uci`/`isready` fast (DaVinci allows 10 seconds).

- **incbin** (`incbin.h`, which Patricia uses): `INCBIN(net, "nets/net.bin");` gives you `gnetData` and `gnetSize` symbols.
- **`xxd -i nets/net.bin > net_data.h`** produces a C array. It's portable but slow to compile for big nets.

## A first-NNUE plan

1. Add a `datagen` command to your HCE engine. Generate ~50M positions overnight.
2. Train a **(768 → 256)x2 → 1** SCReLU net with bullet on Metal.
3. Write scalar inference first, and check that it matches the trainer's reported evaluation of a few FENs exactly.
4. Add incremental accumulators, with the debug check against full recomputation.
5. SPRT against the HCE version. A first net typically wins by a large margin, often 100 to 300 Elo.
6. Add NEON. Check the bench node count is unchanged (same evaluations), and measure the speedup.
7. Iterate on data (more, and generated by the new net) and size (512, 768, ...).

# Testing: SPRT, bench and tuning

## Why you can't eyeball strength

Between two versions of an engine 10 Elo apart, the stronger one scores about 51.4%. Distinguishing that from 50% with confidence takes **thousands of games**. Most improvements are 1 to 10 Elo. Without statistics you will keep bad changes and throw away good ones. This is how every strong engine is built.

## SPRT, the sequential probability ratio test

SPRT plays games until it can decide between two hypotheses:

- **H0:** the change is worth `elo0` (usually 0) or less;
- **H1:** the change is worth `elo1` (for example 5) or more.

After each game pair it updates a **log-likelihood ratio (LLR)**, and stops when the LLR crosses a bound:

- accept **H1** (keep the change) when LLR ≥ ln((1−β)/α) ≈ **+2.94**;
- accept **H0** (reject the change) when LLR ≤ ln(β/(1−α)) ≈ **−2.94**;

with error rates α = β = 0.05. Changes that are clearly good or bad stop quickly, and marginal ones take longer.

**Typical bounds:**

| Change | elo0, elo1 |
|---|---|
| New feature, early development | `0, 10` (fast; only catches big wins) |
| Normal improvement | `0, 5` |
| Simplification ("does removing this lose anything?") | `-5, 0`: accept H1 means "no measurable loss" |
| Mature engine | `0, 2` (slow; needs tens of thousands of games) |

## Running SPRT with fastchess

Build fastchess before going offline (front matter). From its man page, the core flags:

```bash
./fastchess \
  -engine cmd=./engine-new name=new \
  -engine cmd=./engine-base name=base \
  -each tc=8+0.08 option.Hash=16 option.Threads=1 \
  -openings file=UHO_Lichess_4852_v1.epd format=epd order=random \
  -games 2 -rounds 20000 \
  -sprt elo0=0 elo1=5 alpha=0.05 beta=0.05 \
  -concurrency 4 \
  -pgnout file=sprt.pgn
```

- **`-games 2`** (or `-repeat`) plays each opening twice with colours swapped. Always do this: it cancels out unbalanced openings.
- **`tc=8+0.08`**, 8 seconds plus 0.08 per move, is the classic fast development time control (STC). Confirm important changes at a longer one (LTC, for example `40+0.4`).
- **`-concurrency`**: your Air has 4 performance cores, so use 3 or 4, and close other heavy apps. Concurrency higher than your physical cores distorts results.
- Optional adjudication: `-resign movecount=3 score=600 -draw movenumber=34 movecount=8 score=20`.
- fastchess reports Elo, error bars, LLR, and the "pentanomial" game-pair statistics as it goes.

**UHO openings** ("unbalanced human openings") give one side a small advantage, which reduces draws and makes tests more sensitive. They're the modern standard. `8moves_v3.pgn` is a more balanced alternative.

## Testing against Patricia with DaVinci's tools

`tools/match.py` in the DaVinci repo works with any UCI engine, and you already have it offline:

```bash
python -m tools.match --a ./yourengine --b engines/patricia --name-a Mine --name-b Patricia \
    --games 200 --tc 10+0.1 --concurrency 3 --pgn vs_patricia.pgn
```

It reports Elo with a 95% interval, time losses, illegal moves and crashes. Use it to track progress against a fixed, much stronger yardstick, and fastchess SPRT for individual changes.

## The bench command

Add `bench` (as a UCI command and as a command-line argument, `./engine bench`). It searches a fixed list of ~50 varied positions to a fixed depth with a fresh hash, and prints the total node count and speed:

```text
Bench: 4523117 nodes 1832445 nps
```

The node count is a **fingerprint of search behaviour**:

- A *non-functional* change (refactor, speed-up, code move) must leave it identical. If it changes, you changed behaviour by accident.
- A *functional* change changes it. Write the new value in the commit message, like Stockfish (`Bench: 4523117`).
- Use `nps` to measure speed-ups: run bench 3 to 5 times and compare medians.

Patricia's `bench` works the same way. DaVinci's build script checks its fingerprint (`3187856` for 5.1).

## Tuning parameters: SPSA

Searches have dozens of numeric parameters: margins, reductions, history bonuses. **SPSA** (simultaneous perturbation stochastic approximation) tunes many at once:

1. Expose each parameter as a UCI `spin` option (only in tuning builds).
2. For each iteration, perturb *every* parameter randomly by ±c<sub>k</sub>, play a game pair between "plus" and "minus" versions, and move each parameter towards the side that scored better, by a step proportional to the result.
3. Run thousands of game pairs at STC.

OpenBench (a distributed testing framework many engines use) has a well-known SPSA implementation. A small Python script driving fastchess or `tools/match.py` also works for a single machine. Tune *after* adding features, not during.

## A testing routine that works

1. Make one change on a branch, and build it.
2. Run perft (if movegen was touched) and bench (record the node count).
3. SPRT against the current main at STC with `0, 5` (or `-5, 0` for simplifications).
4. If it passes and the change is large, confirm at LTC.
5. Merge, tag, and record the SPRT result and bench in the commit message.
6. Every 10 merges or so, run `tools/match.py` against Patricia to track absolute progress.

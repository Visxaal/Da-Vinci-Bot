# The big picture

## What you are building

A chess engine is a program that, given a position and some time, returns a move. Almost every strong engine is built from the same four parts:

1. **A board and move generator.** It represents positions and lists the legal moves. It has to be *exactly* correct and very fast.
2. **A search.** It looks ahead through the tree of possible moves. Modern engines use alpha-beta search with many refinements, and the search is where most of an engine's strength comes from.
3. **An evaluation.** It scores positions the search can't see past ("white is better by 0.4 pawns"). It starts hand-written and ends as a neural network (NNUE).
4. **A protocol layer (UCI).** It talks to GUIs, match runners, lichess-bot and DaVinci.

Your engine will run as the **base engine underneath DaVinci**, replacing Patricia. DaVinci treats the base engine as a black box speaking UCI. Chapter 8 lists exactly what DaVinci needs, and chapter 19 covers plugging in and testing.

## How strong can it get?

The honest picture, so you can set your expectations:

| Stage | Typical strength | What it has |
|---|---|---|
| minichess (Appendix E) | Club player, roughly 1500 to 1900 on engine lists | Alpha-beta, quiescence search, material plus a toy positional term |
| Milestone 3 | About 2000 to 2300 | Transposition table, good move ordering, a real hand-crafted evaluation |
| Milestone 4 | About 2600 to 2900 | Null move, LMR, futility pruning, a tuned evaluation |
| Milestone 6 | 3000+ | NNUE trained on your own self-play data |
| Patricia 5.1 | Mid-3000s | Years of tuning plus nets trained on billions of positions |

"Engine list Elo" (CCRL-style) is not human Elo. A 2500 engine on these lists already beats nearly all humans. The ranges are rough. What matters is that **each milestone is measurable**: chapter 17 shows how to measure every change, and chapter 19 how to measure against Patricia.

Reaching 3000+ is realistic for a careful hobbyist over months of work. Reaching Patricia's level takes years and enormous amounts of self-play data. That's fine. DaVinci is built so it can switch base engines at any time, and every milestone of your own engine is already far stronger than any human opponent on Lichess.

## Why C++ (and when to choose Rust instead)

**C++20 is recommended** for this project:

- Your Mac already compiles C++ (you built Patricia with Apple clang).
- Most engine source you'll read is C++: Stockfish, Patricia, Ethereal, Berserk, Weiss, Stormphrax.
- C++20 gives you `std::popcount` and `std::countr_zero` (`<bit>`) for bitboards. You also get `std::atomic`, `std::thread` and `constexpr` tables, all without libraries.
- With `-O3 -mcpu=apple-m1` and NEON intrinsics (chapter 16), it is as fast as anything.

**Rust** is an equally good choice if you'd rather learn it. You'd get memory safety, `cargo`, and great testing support. bullet, the NNUE trainer, is written in Rust. The algorithms in this guide carry over one to one. Bitboard helpers are `u64::count_ones()` and `u64::trailing_zeros()`, and threads are `std::thread` with `AtomicBool`. Viridithas and Carp are good Rust engines to read.

Decide once, at the start, and stick with it.

## The plan in one page

1. **Milestone 0: setup.** Project skeleton, Makefile, debug and release builds, tests (chapter 2).
2. **Milestone 1: move generation.** Board, attacks, magic bitboards, legal moves, Zobrist, perft passing the whole of Appendix A (chapters 3 to 7).
3. **Milestone 2: first playing engine.** UCI, alpha-beta, quiescence search, iterative deepening, material plus piece-square evaluation. It plays legal chess under DaVinci's tests (chapters 8 and 9).
4. **Milestone 3: a real search.** Transposition table, MVV-LVA, killers, history, SEE, PVS, aspiration windows (chapters 10 to 12).
5. **Milestone 4: pruning and time.** Null move, LMR, reverse futility pruning, late move pruning, futility pruning, check extensions, proper time management, MultiPV (chapters 12 to 14).
6. **Milestone 5: evaluation.** Tapered hand-crafted evaluation, Texel-tuned on your own self-play data (chapter 15).
7. **Milestone 6: NNUE.** Data generation, a bullet-trained net, incremental accumulator, NEON inference (chapter 16).
8. **Milestone 7: polish.** Lazy SMP, performance, more search refinements, and phase 3: style inside the search (chapters 18 and 19).

Every step is tested before moving on. Chapter 21 repeats this list with acceptance tests.

## The golden rules

1. **Perft first, always.** Nothing about search or evaluation can be trusted until the move generator is provably correct. Any later change to make/unmake or move generation reruns the full perft suite.
2. **Change one thing at a time, and measure it.** Strength comes from hundreds of small, individually tested improvements. Intuition is wrong about half the time, so SPRT decides (chapter 17).
3. **Keep a bench.** A fixed set of positions searched to a fixed depth gives a node count, the engine's "fingerprint". Any change that isn't meant to alter search behaviour must leave the bench node count identical. Patricia's `bench` is exactly this.
4. **Assert liberally in debug builds.** Incremental state (hash keys, piece lists, accumulators) can be checked against a from-scratch recomputation. minichess does this for the hash in every perft node.
5. **Never trust a feature until it beats the version without it.**

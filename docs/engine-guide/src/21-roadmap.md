# Roadmap with acceptance tests

Each milestone ends with tests that must pass before moving on. The Elo figures are rough guides on an engine-list scale, measured with `tools/match.py` against known opponents, including your own earlier versions and Patricia.

## Milestone 0: setup (chapter 2)

- Repo, Makefile with `release` and `debug` (sanitizer) targets, warning-free builds.
- **Accept when:** `make debug && make release` both build cleanly, and a trivial UCI loop answers `uci`/`isready`.

## Milestone 1: move generation (chapters 3 to 7)

- Bitboards, leaper tables, magic bitboards (tested against ray walking), Position, FEN parsing and printing, move encoding, generation, make (and unmake if you choose it), Zobrist hashing with a debug check, repetition stack.
- **Accept when:**
  - every row of Appendix A matches, in debug and release;
  - the hash check passes in every perft node;
  - magic lookup equals ray walking for 1,000 random cases;
  - perft speed is at least 10 M nodes/s at start-position depth 6, in release.

## Milestone 2: first playing engine (chapters 8 and 9)

- UCI with a search thread and stop flag, alpha-beta, quiescence search, iterative deepening, PV, mate scores, draw detection, check extension, material plus PST evaluation, `go movetime/wtime/depth/infinite`.
- **Accept when:**
  - it finds the mate-in-1 positions in chapter 9;
  - 100 games at 10+0.1 against minichess under `tools/match.py` with zero illegal moves, time losses or crashes, and a winning score;
  - it passes DaVinci's real-engine test (chapter 19).

## Milestone 3: a real search (chapters 10 to 12)

- TT with mate adjustment, TT move ordering, MVV-LVA, killers, history with gravity, SEE (tested against chapter 11's table), staged move picker, PVS, aspiration windows (with bound output), the `bench` command.
- **Accept when:**
  - each feature passes SPRT on its own;
  - bench is deterministic;
  - roughly +300 to +500 Elo over milestone 2.

## Milestone 4: pruning and time (chapters 12 to 14)

- Null move pruning, RFP, LMR, LMP, futility, SEE pruning, quiescence search SEE pruning, IIR, soft and hard time limits with stability scaling, MultiPV, searchmoves.
- **Accept when:**
  - each feature passes SPRT on its own;
  - 50 games at 1+0 with zero time losses;
  - the MultiPV tests in chapter 14 pass;
  - DaVinci in `multipv` and `verify` mode runs on it without fallbacks.

## Milestone 5: evaluation (chapter 15)

- Tapered HCE: material, PSTs, mobility, passed pawns, king safety, pawn structure with a pawn hash, bishop pair, rooks on open files. The eval symmetry test. A `datagen` command. Texel tuning.
- **Accept when:**
  - the symmetry test passes on 10,000 positions;
  - the tuned eval passes SPRT against the untuned one;
  - about 2600 to 2900 on an engine-list scale (rough).

## Milestone 6: NNUE (chapter 16)

- Self-play data, a bullet-trained (768 → 256)x2 → 1 SCReLU net, embedded in the binary, scalar inference matching the trainer, incremental accumulators with a debug check, then NEON.
- **Accept when:**
  - inference matches the trainer on test FENs;
  - the accumulator check passes during a full bench;
  - the net beats the HCE by SPRT;
  - each net generation beats the previous one.

## Milestone 7: polish and phase 3 (chapters 18 and 19)

- Lazy SMP, continuation history, singular extensions, TT buckets, prefetch, PGO, SPSA tuning, bigger nets.
- Phase 3 style ideas, each measured with `tools/style_test.py` *and* SPRT or `tools/match.py`.
- **Accept when:** you're happy, or it beats Patricia on your Mac. Then switch DaVinci's default `BaseEnginePath`.

## Order of importance, if time is short

If you only ever build part of this, these give the most strength per hour, in order:

1. A correct move generator (nothing works without it)
2. Alpha-beta + quiescence search + iterative deepening
3. Transposition table
4. Move ordering: TT move, MVV-LVA, killers, history
5. Null move pruning
6. Late move reductions
7. PVS + aspiration windows
8. A tuned evaluation, then NNUE
9. RFP, LMP, futility, SEE pruning
10. Lazy SMP

# Performance and multithreading

## Where the time goes

Profile (chapter 2) before optimising. In a typical alpha-beta engine:

- **Evaluation** is often the largest single cost (with NNUE, the accumulator updates and the output layer).
- **Transposition table probes** cost cache misses.
- **Move generation and make/unmake.**
- **Move ordering:** history lookups and sorting.

Speed is worth Elo, very roughly 50 to 100 Elo per doubling at short time controls, with diminishing returns. But a 5% speed-up from an ugly hack is rarely worth the bugs.

## Cheap, reliable speed-ups

- **Compile flags:** `-O3 -mcpu=apple-m1 -flto`, and later PGO (chapter 2).
- **No heap allocation in search.** Fixed arrays for move lists, PV tables and stacks.
- **Pass big structs by reference.** Copy-make copies one position per node. Make sure nothing else copies it by accident.
- **Staged move generation** (chapter 11): don't generate quiet moves at nodes that cut off on captures.
- **Lazy evaluation:** don't evaluate in-check nodes. Reuse the TT's stored static eval.
- **TT prefetch** (chapter 10).
- **Pawn hash** for pawn-structure terms (chapter 15).
- **Bulk-count perft** isn't search speed. Don't chase perft numbers.

## Lazy SMP: using all your cores

The simplest, strongest way to use multiple threads, used by nearly every top engine:

- Start `Threads` search threads on the **same root position**, all running the normal iterative-deepening search.
- They **share the transposition table**. Each thread benefits from what the others store, which naturally diversifies the work.
- Everything else is **per thread**: position copies, history tables, killers, PV, node counters, accumulator stacks.
- Slightly **desynchronise** them, for example by having helper threads skip some depths or start at different depths, so they don't all search identical trees.
- The **main thread** owns time management and output. When it stops, it sets the stop flag for all threads. The best move comes from the main thread, or from the thread with the deepest completed iteration and best score.

**The shared TT is accessed without locks.** A torn read (half old entry, half new) is possible, so validate any TT move before using it (chapter 10). Stockfish-style engines tolerate the rare race. Alternatively, store `key ^ data` and check it on read (the "lockless hashing" trick).

**Scaling:** going from 1 to 4 threads is typically worth roughly 100 to 200 Elo at short time controls. Test it with fastchess, giving each engine the same thread count.

**Node counts** become nondeterministic with more than one thread, so run bench single-threaded.

## Memory

- TT size is the **Hash** option. Allocate exactly once per change, and zero it on `ucinewgame`. On macOS, `calloc` of large blocks is lazily zeroed by the OS, so it's fast.
- Keep the TT entry at 16 bytes or less (or 10-byte entries in 32-byte buckets). Cache-line awareness pays off later.
- NNUE weights (768 × 768 int16 is about 1.2 MB) fit comfortably in the M-series' large caches.

## Apple Silicon specifics

- **Performance vs efficiency cores:** macOS schedules threads on the P-cores when busy, but with more threads than P-cores some land on slow E-cores. Lazy SMP tolerates this, but `Threads` = number of P-cores is the sweet spot. That's 4 on most Airs; check with `sysctl hw.perflevel0.physicalcpu`.
- **NEON** is 128 bits wide (8 int16 lanes). Clang auto-vectorises clean loops. Hand-write the NNUE hot loops (chapter 16).
- **Thermals:** the Air has no fan and throttles under sustained load. Long SPRT runs will be slower than short benchmarks suggest. That's fine, since both engines in a test throttle equally.

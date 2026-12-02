# Setting up on your Mac

## Project layout

Keep the engine in its own repository (or a folder next to DaVinci), for example `~/Vitruvius/` if you name it after the bot. A layout that scales from milestone 1 to NNUE:

```text
engine/
  Makefile
  src/
    main.cpp          UCI loop
    types.h           Square, Move, Color, piece types, constants
    bitboard.h/.cpp   bit tricks, attack tables, magics
    position.h/.cpp   Position, FEN, make/unmake, Zobrist
    movegen.h/.cpp    legal move generation
    search.h/.cpp     search, TT, move ordering, time management
    eval.h/.cpp       evaluation (HCE, later NNUE inference)
    tt.h/.cpp         transposition table
    bench.cpp         fixed-depth bench over a position list
    perft.cpp         perft and divide
  nets/               NNUE files (embedded at build time, chapter 16)
  tests/
    perft_suite.txt   positions and expected counts (Appendix A)
    run_perft.sh
  tools/
    datagen/          self-play data generation (chapter 16)
```

Small, focused files make each piece easy to test, and keep compile times short.

## A Makefile with debug and release builds

```makefile
CXX      ?= clang++
EXE      ?= engine
SRC      := $(wildcard src/*.cpp)
COMMON   := -std=c++20 -Wall -Wextra -Wshadow -pthread
RELEASE  := -O3 -DNDEBUG -mcpu=apple-m1 -flto
DEBUG    := -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer

release:
	$(CXX) $(COMMON) $(RELEASE) $(SRC) -o $(EXE)

debug:
	$(CXX) $(COMMON) $(DEBUG) $(SRC) -o $(EXE)-debug

clean:
	rm -f $(EXE) $(EXE)-debug
```

Notes:

- **`-mcpu=apple-m1`** targets Apple Silicon. It runs on every M-series chip (M1 to M4). Patricia's build script uses the same flag. Don't use `-march=native`: older Apple clang versions reject it on arm64.
- **`-flto`** (link-time optimisation) lets the compiler inline across files. It's usually worth a few percent of speed.
- **Sanitizers.** `-fsanitize=address` catches out-of-bounds and use-after-free bugs. `-fsanitize=undefined` catches signed overflow, bad shifts (shifting a 64-bit value by 64 is undefined!) and misaligned loads. Apple clang ships both. Run every perft and a few hundred self-play moves under the debug build after each big change.
- Keep `assert()`s active in debug builds and compiled out by `-DNDEBUG` in release.

## Debugging with lldb

```bash
lldb ./engine-debug
```

Inside lldb: `run`, then type UCI commands. Useful commands: `breakpoint set --name make_move`, `bt` (backtrace), `frame variable`, `p pos.key`, `continue`. When a sanitizer finds a problem it stops with a report that names the exact line.

To debug a perft mismatch, you'll mostly use **divide** (chapter 7), not the debugger.

## Profiling on macOS

- **`sample`** (built in): start the engine on a long search, then run `sample <pid> 10` for a 10-second profile of where time goes, written to a text file.
- **Instruments** (comes with Xcode): its Time Profiler template gives a graphical call tree. Without the full Xcode app, `xcrun xctrace record --template 'Time Profiler' --launch -- ./engine bench` records from the command line, if the CLT version includes `xctrace`.
- Build profiling binaries with `-O3 -g` (optimised, with symbols).

Typical hot spots: move generation, make/unmake, evaluation (or the NNUE accumulator), and transposition table probes, which suffer cache misses.

## Profile-guided optimisation (later)

Clang can optimise using a recorded profile of real runs:

```bash
clang++ ... -fprofile-instr-generate -o engine-pgo-gen
./engine-pgo-gen bench
xcrun llvm-profdata merge -o default.profdata default.profraw
clang++ ... -fprofile-instr-use=default.profdata -o engine
```

That's often a 5 to 10% speedup for free. Add it once things are stable.

## Version control habits

- **Commit after every passing test step.** Each SPRT-tested change is one commit, and the commit message records the SPRT result (chapter 17).
- **Tag releases** (`v0.1-movegen`, `v0.2-alphabeta`, ...) and keep their binaries. Your past versions are your best opponents for regression testing.
- **Add a `bench` command** early (chapter 17) and put its node count in every commit message, like Stockfish does: `Bench: 4,523,117`.

## Language-neutral advice that saves weeks

- **Write the slow, obviously-correct version first,** then optimise behind a test. minichess's copy-make with "make the move, then check whether the king is attacked" is slow, but you can't get it wrong.
- **Keep the "debug check" functions forever:** a from-scratch hash, a from-scratch evaluation, and a position consistency check (bitboards agree with the mailbox, piece counts make sense). Call them from `assert`s.
- **Use fixed-width types** everywhere state is stored: `uint64_t`, `int16_t`, `uint16_t`. A bitboard in an `int` is a classic silent bug.

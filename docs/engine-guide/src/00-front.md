# How to use this guide

This is the field manual for **phase 2 of DaVinci**: writing your own chess engine to replace Patricia as DaVinci's base engine. It is written to be used **offline**. Everything you need to go from an empty folder to a strong, tested engine that plugs into DaVinci is in here, or is on the download checklist below.

It is organised in the order you will build things:

1. **Foundations** (chapters 1 to 3): the plan, the toolchain on your Mac, and the rules of chess as a programmer must know them.
2. **Move generation** (chapters 4 to 7): bitboards, attack tables, magic bitboards, making moves, hashing, and perft, the test that proves your move generator is correct.
3. **Talking to the world** (chapter 8): the UCI protocol in full, and exactly what DaVinci expects from a base engine.
4. **Search** (chapters 9 to 14): alpha-beta and everything that makes it fast. Transposition tables, move ordering, pruning, time management and MultiPV.
5. **Evaluation** (chapters 15 and 16): a hand-crafted evaluation with Texel tuning, then NNUE, the neural evaluation all modern top engines use.
6. **Engineering** (chapters 17 to 20): testing with SPRT, performance and multithreading, plugging into DaVinci (including phase 3, style inside the search), and a catalogue of the bugs everyone writes.
7. **Roadmap** (chapter 21): the milestones, in order, each with an acceptance test.
8. **Appendices**: a perft reference table, a UCI cheat sheet, a glossary, a reading list, and the complete source of **minichess**, a ~700-line reference engine written for this guide.

## About minichess (Appendix E)

minichess is a small but complete UCI engine: bitboards, magic bitboards, legal move generation, Zobrist hashing, perft, alpha-beta with quiescence search and iterative deepening. It was compiled and tested while this guide was written:

- **Perft-correct** on all seven positions in Appendix A, to depths of up to 193 million nodes. Every number in that table was checked against Patricia, and the shallow depths also against python-chess.
- **Sanitizer-clean.** Built with `-fsanitize=address,undefined`, and in debug builds every move's incremental hash is checked against a from-scratch hash.
- **Legal under a referee.** It played complete games through python-chess (which rejects illegal moves) with no illegal moves and no time losses. It also finds short mates and wins hanging material.

How to use it is up to you. You can read it as a worked example, check your own code against it when you're stuck, or ignore it and build everything from the chapters. It is **deliberately weak**: no transposition table, no pruning, a toy evaluation. Those are exactly the parts the chapters teach you to build.

## What to download before going offline

Work through this list while you still have internet. Everything else in the guide works without a network.

| Item | Why | How |
|---|---|---|
| Xcode Command Line Tools | `clang++`, `make`, `lldb`, sanitizers | `xcode-select --install` (you already have them, since Patricia built) |
| This repo, up to date | DaVinci, Patricia, tests, `tools/match.py`, this guide | `git pull` on the `claude` branch |
| Patricia source and binary | Your sparring partner and reference for perft and bench | Already in `engines/src/Patricia-5.1` and `engines/patricia` |
| fastchess | SPRT testing (chapter 17) | `git clone https://github.com/Disservin/fastchess.git`, then `cd fastchess`, then `make -j CXX=clang++` |
| Opening books | Balanced test openings for SPRT | From `github.com/official-stockfish/books`: `8moves_v3.pgn.zip` and `UHO_Lichess_4852_v1.epd.zip` (unzip both) |
| Rust toolchain + bullet | NNUE training (chapter 16) | Install from rustup.rs, then `git clone https://github.com/jw1912/bullet.git` and run `cargo build -r --example simple --features metal` once, so the crates are cached |
| python-chess | A second, independent move generator for perft debugging | Already in your `.venv` |
| Chess Programming Wiki pages | Deeper reading | Save the pages listed in Appendix D (File, then Save as PDF) |
| Engine source to read | Seeing how others did it | Clone a few from Appendix D |

Rust crates are downloaded on the first build. Build bullet's example once while online, and the cached crates will let you build offline later.

## Conventions

- **Squares** are numbered 0 to 63 with **a1 = 0, b1 = 1, ..., h1 = 7, a2 = 8, ..., h8 = 63**, so `square = rank * 8 + file`. This is the "little-endian rank-file" mapping used by Patricia, Stockfish and minichess.
- **Scores** are in centipawns (cp) from the side to move's point of view unless said otherwise. 100 cp is roughly one pawn.
- **Code** is C++20. Chapter 1 explains why C++ rather than Rust, and how to switch if you change your mind.
- **"Elo" numbers** for individual techniques are rough, typical ranges from the engine-development community. They vary a lot between engines and depend on what you already have. Only your own SPRT tests (chapter 17) tell you what a change is worth *in your engine*.

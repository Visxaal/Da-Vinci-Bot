# Appendix B: UCI cheat sheet

**GUI → engine**

```text
uci
isready
setoption name Hash value 64
setoption name MultiPV value 5
ucinewgame
position startpos
position startpos moves e2e4 e7e5 g1f3
position fen r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3 moves f1b5
go movetime 1000
go wtime 60000 btime 60000 winc 1000 binc 1000
go wtime 300000 btime 300000 movestogo 40
go depth 12
go nodes 100000
go infinite
go searchmoves e2e4 d2d4 movetime 500
stop
ponderhit
quit
```

**Engine → GUI**

```text
id name Vitruvius 0.1
id author Caleb
option name Hash type spin default 16 min 1 max 65536
option name Threads type spin default 1 min 1 max 256
option name MultiPV type spin default 1 min 1 max 256
uciok
readyok
info depth 12 seldepth 18 multipv 1 score cp 34 nodes 812345 nps 1650000 time 492 hashfull 41 pv e2e4 e7e5 g1f3
info depth 13 multipv 1 score cp 31 lowerbound nodes 1102233 time 640 pv d2d4
info depth 20 multipv 1 score mate 3 nodes 52000 time 20 pv d1h5 g7g6 h5e5 g8e7 e5h8
info string any free text
bestmove e2e4
bestmove e2e4 ponder e7e5
bestmove 0000
```

**DaVinci reads:** every `info` line with `score` and `pv`, without `lowerbound`, `upperbound` or `string`. It keeps the latest line per `multipv` (default 1), and uses the pv's first move as the candidate (chapter 8).

# Appendix C: Glossary

| Term | Meaning |
|---|---|
| Alpha, beta | Lower and upper bounds of the search window; scores outside it don't matter to the parent. |
| Aspiration window | A narrow root window around the previous iteration's score. |
| Beta cutoff | A move scored ≥ beta, so the node's remaining moves needn't be searched. |
| Bench | Fixed-depth search over fixed positions; its node count fingerprints search behaviour. |
| Bitboard | 64-bit integer, one bit per square. |
| Bound (TT) | Whether a stored score is exact, a lower bound or an upper bound. |
| Copy-make | Applying a move to a copy of the position, so there's no unmake. |
| Divide | Perft per root move, used to locate move-generation bugs. |
| Fail high / fail low | Score ≥ beta / ≤ alpha. |
| FEN | Text notation for a position (chapter 3). |
| History heuristic | Scores quiet moves by past cutoffs, for move ordering. |
| Iterative deepening | Searching depth 1, 2, 3, ... until time runs out. |
| Killer move | A quiet move that caused a cutoff at the same ply in a sibling node. |
| Lazy SMP | Multithreading by running independent searches that share a TT. |
| LMR | Late move reductions: searching late moves at reduced depth. |
| Magic bitboards | Perfect-hash lookup of slider attacks: multiply, shift, index. |
| MultiPV | Reporting the best K root moves, each with an exact score. |
| MVV-LVA | Capture ordering: most valuable victim, least valuable attacker. |
| Negamax | Minimax written with score negation, so scores are always from the side to move's view. |
| NMP | Null move pruning: give the opponent a free move, and if still ≥ beta, cut off. |
| NNUE | Efficiently updatable neural network evaluation (chapter 16). |
| Node | A position visited by the search. |
| Perft | Count of leaf nodes of the legal move tree to a fixed depth. |
| Ply | One half-move (one side's move). |
| PV | Principal variation: the line the engine expects. |
| PVS | Principal variation search: null-window search after the first move. |
| Quiescence search | Searching captures at the horizon until the position is quiet. |
| QA, QB | NNUE quantisation factors (255 and 64 in chapter 16). |
| RFP | Reverse futility pruning: static eval far above beta at low depth, so cut off. |
| SCReLU | Squared clipped ReLU activation, clamp(x, 0, 1)². |
| SEE | Static exchange evaluation of a capture sequence on one square. |
| SPRT | Sequential probability ratio test for deciding whether a change gains Elo. |
| SPSA | Simultaneous perturbation stochastic approximation, for tuning many parameters. |
| STC / LTC | Short / long time control for testing (for example 8+0.08 / 40+0.4). |
| Tapered eval | Blending middlegame and endgame scores by game phase. |
| Texel tuning | Fitting eval weights so a sigmoid of the eval predicts game results. |
| TT | Transposition table: a hash table of search results. |
| Zobrist hashing | Position key as the XOR of random numbers for each feature. |
| Zugzwang | A position where having to move is a disadvantage; null move pruning fails there. |

# Appendix D: Reading and saving list

## Save these Chess Programming Wiki pages (before going offline)

The Chess Programming Wiki at `https://www.chessprogramming.org/` is the field's encyclopaedia. Pages are at `/Page_Title` with spaces as underscores. Save these as PDFs (File → Save as PDF in your browser), which covers everything in this guide in more depth:

- **Board and move generation:** Bitboards, General Setwise Operations, Magic Bitboards, Looking for Magics, Pawn Pushes (Bitboards), Pawn Attacks (Bitboards), Castling, En passant, Encoding Moves, Zobrist Hashing, Perft, Perft Results, Forsyth-Edwards Notation
- **Search:** Alpha-Beta, Negamax, Principal Variation Search, Iterative Deepening, Aspiration Windows, Quiescence Search, Transposition Table, Move Ordering, Killer Heuristic, History Heuristic, Static Exchange Evaluation, Null Move Pruning, Late Move Reductions, Futility Pruning, Reverse Futility Pruning, Internal Iterative Reductions, Check Extensions, Singular Extensions, Mate Distance Pruning, Repetitions, Time Management, Lazy SMP
- **Evaluation:** Evaluation, Tapered Eval, Piece-Square Tables, Mobility, King Safety, Pawn Structure, Passed Pawn, Texel's Tuning Method, NNUE
- **Testing and protocol:** UCI, Match Statistics, Sequential Probability Ratio Test, SPSA, Engine Testing

## The UCI specification

The original UCI document (by Stefan Meyer-Kahlen, often distributed as `engine-interface.txt`) is short and worth saving. It's linked from the wiki's UCI page, and Appendix B summarises it.

## Engines worth reading

Clone a few while online. Read them for ideas, and check each `LICENSE` before reusing code. Patricia is MIT-licensed (you already have its source in `engines/src/Patricia-5.1`). Stockfish and many others are GPL-3, which you can read freely, but copying their code makes your engine GPL-3 too.

| Engine | Language | Why read it |
|---|---|---|
| Patricia | C++ | The engine you're replacing; compact, aggressive, has datagen and incbin-embedded nets |
| Stockfish | C++ | The strongest engine; the reference for search ideas, but large and highly tuned |
| Ethereal | C | Famously clean code; a classic for learning search and evaluation |
| Berserk, Weiss, Stormphrax | C / C++ | Strong, readable modern engines with NNUE |
| Viridithas, Carp | Rust | If you choose Rust |
| Sunfish | Python | A whole engine in ~100 lines of Python; good for the big picture |

## Tools

- **fastchess** (`github.com/Disservin/fastchess`): SPRT matches (chapter 17). Its `man.md` documents every flag; save it.
- **bullet** (`github.com/jw1912/bullet`): NNUE training, with a Metal backend for Apple Silicon (chapter 16). Save its `docs/` folder and `examples/simple.rs`.
- **Opening books** (`github.com/official-stockfish/books`): `8moves_v3.pgn.zip`, `UHO_Lichess_4852_v1.epd.zip`.
- **python-chess:** in your `.venv`; the second, independent move generator for perft debugging.
- **DaVinci's tools:** `tools/match.py` (matches with clocks), `tools/style_test.py` (style match rate), and `tools/build_patricia.sh`.

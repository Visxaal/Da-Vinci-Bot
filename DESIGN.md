# DaVinci Bot: a chess engine that plays like a stronger version of me

## 1. Goal

Build a UCI chess engine that plays at close to full engine strength but picks its moves the way I would. The idea is "my style with the blunders removed." A strong base engine supplies the candidate moves. A style model trained on my own games picks which of those candidates to play.

It has to run two ways:

1. Offline on my MacBook Air (Apple Silicon, arm64), loaded into any chess GUI as a normal UCI engine.
2. As a Lichess bot account through `lichess-bot`, so people (including me) can play it online.

## 2. Decisions already made

| Decision | Choice |
|---|---|
| Base engine | Patricia 5.x (Adam Kulju) for phase 1. It is aggressive, very strong, and supports `MultiPV`. Patricia is an original engine, not a Stockfish derivative. Its net is trained on data from the author's engine Willow. My own engine replaces it in phase 2 (section 2.1). |
| Strength target | As strong as possible. Style only chooses between moves the engine considers nearly equal. |
| Style source | My rated blitz and rapid games from Chess.com `TheMetAndModern` (since Sept 2017) and Lichess `vou6`, exported as one PGN file. About 1,600 games. Bullet is left out to start (section 4). `MetAndModern` is not used. |
| Style model | Linear "conditional logit" over legal moves using hand-built features (section 5). It is small, fast, easy to inspect, and has no GPU dependency. |
| Language | Python 3 for everything except the base engine. Use `python-chess` for board logic and UCI. |
| Platforms | macOS arm64 first. Keep paths configurable so Linux also works. |
| Who writes the code | I write all product code. Claude writes the tests first for each milestone, explains concepts and reviews my code (section 2.2). |

## 2.1 Phases

I want the engine to end up being my own, but I want the style idea proven first. So the work is staged:

1. **Phase 1 (this document): style layer on a borrowed engine.** Patricia does the search. I build the data pipeline, features, style model and wrapper. This tests the part nobody else has built and gives a strong, playable bot early.
2. **Phase 2: my own engine.** Written in C++ or Rust (decide at the start of phase 2). It speaks UCI with `MultiPV`, so it drops into `BaseEnginePath` with no other changes. Patricia becomes the benchmark opponent, and progress is measured in Elo against it.
3. **Phase 3 (optional): style inside the search.** Use the style model inside my own engine, for example for move ordering, so style shapes what the engine looks at and not only which top move it picks.

Phase 2 and 3 are out of scope for this document. The one constraint they put on phase 1: **the wrapper must stay engine-agnostic.** Nothing in `davinci.py` may depend on Patricia beyond standard UCI and `MultiPV`. Patricia-specific options (like `Skill_Level`) are only sent if the engine advertises them.

### Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| Write my own engine first, then add style | Fully mine from day one, but much weaker than Patricia for a long time (a Python engine by several hundred Elo), and the style experiment waits on it | Rejected |
| Borrowed engine permanently | Strongest and simplest, but the engine is never mine | Rejected |
| **Staged: borrowed engine now, my own engine later in the same slot** | Style idea is tested first on a strong base. Going my own way stays possible and Patricia becomes the yardstick | **Picked** |

For who writes the code, the options were: I write everything with Claude explaining and reviewing (A), Claude writes the plumbing and I write the core (B), or Claude writes the tests first (C). **I picked A plus C.**

## 2.2 How we work

- **I write all product code**: everything under `data/`, `style/`, `davinci.py` and `tools/`.
- **Claude writes the tests first** for each milestone, as `pytest` files under `tests/`, plus any fixtures they need (small sample PGN files, test FENs). A milestone is done when its tests pass and its acceptance check (section 11) is met.
- **Claude explains and reviews.** Each milestone starts with a short explanation of the concepts and the python-chess / numpy pieces it needs. Claude reviews my code when I ask, but does not write product code for me.
- **It has been a long time since I coded.** So milestones are broken into small steps, each with its own tests, and the first steps double as a Python refresher. Pace matters more than speed.
- **Tests never use my real games or the network.** The PGN loader is tested against small sample files in `tests/fixtures/`.
- **Mac-only steps are mine.** Claude works in a Linux cloud machine. It can build Patricia on Linux to check things, but the macOS build, GUI testing and running the Lichess bot happen on my Mac.

### Testability rules that shape the code

These exist so tests can be written before the code:

- Feature extraction is a pure function: `features(board, move) -> list[int]` (sorted active indices), in `style/features.py`.
- Move selection is a pure function with no engine or I/O: given candidates (move, score) from the engine, the margin and the style weights, return the chosen move and a reason string. Section 6 steps 4 to 7 live here.
- Time budgeting is a pure function of the `go` parameters.
- The UCI wrapper is tested end to end against a small fake UCI engine in `tests/` that returns fixed `MultiPV` lines, so wrapper tests never need Patricia.

## 3. Architecture

```
GUI or lichess-bot
      |
      |  UCI
      v
davinci.py  (UCI engine wrapper, Python)
      |
      |-- style model (weights.json, loaded once)
      |
      |  UCI, MultiPV = K
      v
Patricia binary (subprocess)
```

For each move the wrapper:

1. Asks Patricia for the top K moves (MultiPV) within a time budget.
2. Drops every candidate that is meaningfully worse than the best one.
3. Scores the survivors with the style model.
4. Plays the survivor I would be most likely to play.

## 4. Data pipeline (`data/load_pgn.py`)

### Source

One PGN file I exported myself, saved as `data/raw/games.pgn` (gitignored, since it is personal data). There is no API downloader in v1. To add new games I export again and rerun the loader.

The export (checked on 2026-12-01) has 4,258 games: 4,083 from Chess.com `TheMetAndModern` and 175 from Lichess `vou6`. Every game has these headers: `Event`, `Site`, `White`, `Black`, `Result`, `UTCDate`, `UTCTime`, `Termination`, `GameLink`. Lichess games also have `Variant`. The exact time control is only in a comment before the moves, for example `{ Time Control: 3 min + 0 sec | ... }`.

`Event` carries both rating status and speed, for example `"Rated Blitz Game"` or `"Unrated Bullet Game"`. Rated games in the export: 2,443 bullet, 817 rapid, 784 blitz, 2 daily.

### Rules

- Keep a game only if `Event` is `"Rated Blitz Game"` or `"Rated Rapid Game"`. This drops unrated games, daily games and bullet.
- Skip any game with a `SetUp` or `FEN` header. These are 6 odds or custom-position games.
- Skip any game with a `Variant` header other than `"Standard"`.
- My color is the side whose `White` or `Black` equals `TheMetAndModern` or `vou6`, case-insensitive. Skip a game where neither side matches.
- Write a single normalized file `data/games.jsonl` with one record per game: `{src, time_class, my_color, result (W/D/L), termination, date, link, san_moves[]}`. `src` is `chesscom` or `lichess` from `Site`. `time_class` is `blitz` or `rapid` from `Event`. `date` is `UTCDate` + `UTCTime`. `link` is `GameLink`, which is handy for looking a game up later.
- Print counts by site, time class and result when done.
- The loader takes a flag to include bullet, for the experiment in section 12. It is off by default.

## 5. Style model

### Training examples

- Replay every game. At each position where it is my turn and there are at least 2 legal moves, make one example: the full list of legal moves, each turned into a feature vector, plus the index of the move I actually played.
- Split train and test by game, not by position (for example, every 10th game goes to test). Otherwise positions from the same game leak across the split.
- Roughly 50k to 60k of my positions exist in blitz and rapid (estimate: about 35 of my moves per game). Using all of them is fine on a laptop.

### Features

All features are binary indices into one sparse vector of size 815. Everything is from the mover's point of view: for Black, flip ranks so rank 1 is always "my back rank." Square index = `rank * 8 + file` after flipping. Piece order: P=0, N=1, B=2, R=3, Q=4, K=5. Values: P=1, N=3, B=3, R=5, Q=9, K=0.

| Index | Feature |
|---|---|
| 0 to 383 | `piece * 64 + from_square` |
| 384 to 767 | `384 + piece * 64 + to_square` |
| 768 to 773 | Captured piece: 768 none, 769 + piece type otherwise (en passant counts as pawn) |
| 774 | Move gives check |
| 775 / 776 | Castles kingside / queenside |
| 777 / 778 | Promotes to queen / underpromotes |
| 779 | After the move, the destination square is attacked by the opponent |
| 780 | 779 and the destination is not defended by me |
| 781 | 779 and value(moved piece, or promoted piece) > value(captured) + 1. This is a "sacrifice or offer" flag |
| 782 to 786 | Change in Chebyshev distance to the enemy king: <= -2, -1, 0, +1, >= +2 |
| 787 to 804 | `787 + phase * 6 + piece`. Phase 0 = fullmove <= 10, phase 2 = total non-pawn material on board <= 26, otherwise phase 1 |
| 805 to 809 | Change in my relative rank: >= +2, +1, 0, -1, <= -2 |
| 810 | Pawn move onto a file within 1 of the enemy king's file (pawn storm) |
| 812 | The moving piece was attacked before the move (escape) |
| 813 | Capture of a piece the opponent does not defend (free material) |
| 814 | Destination is within Chebyshev distance 2 of the enemy king |

Implementation notes:

- For castling, use the king's real destination (g1/c1, g8/c8) for the "attacked after move" checks. In `python-chess`, a castling move's `to_square` may be the rook square depending on how the move was built.
- "Attacked" and "defended" checks are direct attackers only. Ignore pins and x-rays. That keeps the feature definition simple and stable.
- Put the feature code in one module (`style/features.py`) shared by training and the engine. Training/serving skew here will silently ruin the model.

### Model and training

- Score of a move = sum of the weights of its active features.
- P(move | position) = softmax of scores over all legal moves in that position.
- Loss = negative log-likelihood of the move I played, plus L2 regularization (start with 1e-4).
- Optimizer: Adam, lr 0.05 to start, 10 to 20 epochs, early stopping on test loss. Plain numpy is enough. If it is too slow, use PyTorch with `EmbeddingBag`.
- Save as `style/weights.json` (815 floats plus a version string).

### What "good" looks like

Report these on the held-out games:

- Top-1 accuracy (the model's top move equals my move). Random guessing is about 3%. Aim for 25% or more.
- Top-3 accuracy.
- Mean log-likelihood per position.
- Accuracy by phase (opening, middlegame, endgame).
- A printout of the 20 largest positive and 20 largest negative non-square weights, so I can sanity check the style. Checks, pieces moving toward the king and pawn storms should come out positive.

## 6. Engine wrapper (`davinci.py`)

### UCI behavior

- Implement `uci`, `isready`, `ucinewgame`, `position`, `go`, `stop`, `quit`, `setoption`.
- On `uci`, print `id name DaVinci` and `id author Caleb`, then the options below.
- Forward `info` lines from Patricia so GUIs show depth and score.
- Always answer `go` with a legal `bestmove`, even on errors. Fall back to Patricia's top move.

### Options

| Option | Type | Default | Meaning |
|---|---|---|---|
| `BaseEnginePath` | string | `./engines/patricia` | Path to the Patricia binary |
| `ModelPath` | string | `./style/weights.json` | Style weights |
| `Candidates` | spin 1..8 | 5 | MultiPV count sent to Patricia |
| `StyleMargin` | spin 0..100 | 15 | Max win-probability loss allowed, in tenths of a percent (15 = 1.5%) |
| `StyleOff` | check | false | Play Patricia's top move. Used for A/B testing |
| `Hash`, `Threads` | spin | passthrough | Forwarded to Patricia |

Keep Patricia's own `Skill_Level` at 21 (full strength). Below 21, Patricia switches to a "human" mode, which would fight the style layer.

### Move selection per `go`

1. If only one legal move exists, play it immediately.
2. Work out a time budget from `wtime/btime/winc/binc/movetime/movestogo`. Start simple: `budget = remaining / 30 + 0.8 * increment`, clamped to at least 50 ms. Leave a safety overhead, since this is two processes and Python.
3. Run Patricia with `MultiPV = Candidates` for the budget. Collect each line's first move and score.
4. Convert each score to win probability: `wp(cp) = 100 / (1 + exp(-0.00368208 * cp))`. Treat mate for me as 100 and mate against me as 0.
5. If the best line is a forced mate for me, play it with no style override.
6. Keep candidates where `wp(best) - wp(candidate) <= StyleMargin / 10`. Never keep a candidate that walks into a forced mate when the best line does not.
7. Score the survivors with the style model and play the highest. Break ties by Patricia's order.
8. Log (stderr or `info string`) which move Patricia preferred, which move was played, and why. That is needed for debugging and for the "where does it differ from Patricia" report.

Known trade-off: MultiPV splits search effort, so Patricia searches less deeply per line than with MultiPV 1. Measure the cost (section 7). If it is too high, try `Candidates = 3`, or run MultiPV 1 for the first 60% of the budget and MultiPV K only for the rest.

## 7. Building Patricia on Apple Silicon

- Clone `https://github.com/Adam-Kulju/Patricia`. The engine lives in `engine/` with a `Makefile`, and the NNUE nets are in the repo.
- The default target uses `-march=native`, which Apple clang on arm64 may reject. The Makefile also has an `aarch64` target, but it adds `-static-libgcc` and `-static-libstdc++`, which macOS does not support. Build with something like `make CXXFLAGS="-O3 -mcpu=apple-m1 -std=c++20 -ffast-math -pthread"`, and adjust until it compiles.
- The NNUE code has a SIMD header (`src/simd.h`). Confirm it uses NEON on arm64 and does not fall back to slow scalar code. Compare nodes per second against the speed reported by `bench`.
- Smoke test: `printf "uci\nisready\nposition startpos\ngo movetime 1000\nquit\n" | ./patricia`.

### Findings (2026-12-01, checked on Linux)

- **Use `tools/build_patricia.sh`.** It clones release tag `5.1` into `engines/src/` (gitignored), builds with `-O3 -mcpu=apple-m1 -std=c++20 -ffast-math -pthread` on Apple Silicon, installs `engines/patricia`, then runs bench, a smoke test and a MultiPV test.
- **Bench fingerprint.** `./patricia bench` on 5.1 must report `3187856` nodes. The AVX2 and generic builds both give exactly this, so any correct build on any machine should too.
- **No NEON.** `src/simd.h` and `src/nnue.h` only have AVX2 and AVX-512 paths. Everything else, including Apple Silicon, uses a generic C++ fallback that the compiler may partly auto-vectorize. On x86 the fallback ran at about 0.42x the AVX2 speed (634k vs 1,548k nps on main). A NEON port of those two headers is a possible later project.
- **UCI quirks for the wrapper (milestone 5).** Patricia exits immediately on `quit`, even mid-search. Under MultiPV it also prints partial `upperbound`/`lowerbound` lines, which must be ignored. Within a short time budget the deepest iteration may not have finished every line, so keep the latest complete score for each `multipv` index.
- Patricia identifies as `Patricia 5.1` and exposes `Hash`, `Threads`, `SyzygyPath`, `MultiPV` (1 to 255), `Skill_Level` (default 21), `Move_Overhead` (default 50) and `UCI_Chess960`.

## 8. Lichess bot

**Set up in `lichess/`** (see `lichess/README.md`): `config.davinci.yml` (VitruvianBot) and `config.little.yml` (suggested SfumatoBot), and `run-bot.sh`, which reads the token from `~/.config/davinci-bot/<bot>.token` or `LICHESS_BOT_TOKEN`, runs lichess-bot under `caffeinate`, and passes `-u` through for the one-time upgrade. lichess-bot is cloned into the gitignored `lichess-bot/` folder. Both configs were checked with lichess-bot's own config loader, and both launchers with a timed move through python-chess.

- Bot account name: `VitruvianBot`, after Leonardo's Vitruvian Man (`DaVinciBot` is taken). Fallbacks: `SfumatoBot` (Leonardo's soft-blending technique), `ChiaroscuroBot`. All three had no Lichess account on 2026-12-01. Lichess usernames allow letters, numbers, `_` and `-`, no spaces. The engine still identifies itself as `DaVinci` over UCI.
- I create a new Lichess account for the bot myself. It must have no games played. Then I upgrade it to a bot account with a personal API token that has the `bot:play` scope. I do the token and upgrade steps myself and keep the token out of the repo.
- Use `https://github.com/lichess-bot-devs/lichess-bot`. In `config.yml`, set the engine to `davinci.py` (or a small shell launcher), `protocol: uci`, and pass the options above under `uci_options`.
- Start by accepting only casual blitz and rapid challenges. Add rated play later.
- The Mac has to stay awake while the bot is online (`caffeinate -i`).

## 9. Repo layout

```
davinci/
  README.md
  DESIGN.md              (this file)
  data/
    load_pgn.py
    raw/                 (my exported PGN, gitignored)
    games.jsonl          (gitignored)
  style/
    features.py
    build_dataset.py
    train.py
    weights.json
  davinci.py             (UCI wrapper)
  engines/
    patricia             (built binary, gitignored)
  tools/
    match.sh             (fastchess or cutechess A/B matches)
    eas.py               (EAS scoring, section 10)
    explain.py           (replay a game and show where DaVinci differs from Patricia)
  tests/
  lichess-bot/           (git submodule or separate clone)
```

## 10. Evaluation and acceptance criteria

1. **Feature parity test.** Unit tests on fixed FENs with hand-checked feature lists, including castling, en passant, promotion, a pinned defender, and a move that gives check.
2. **Style test.** On held-out positions from my games, the wrapper's chosen move should match my actual move more often than plain Patricia's top move does. Target: at least 5 percentage points better. Run the wrapper at a short fixed time, for example 100 ms.
3. **Strength test.** 200+ games, DaVinci vs plain Patricia (`StyleOff=true`), same time control (for example 10+0.1), balanced openings, using `fastchess` or `cutechess-cli`. Target: lose no more than about 50 Elo. Report the Elo difference with error bars.
4. **Aggression test.** Score both engines' games with Stefan Pohl's EAS rules (scoring explanation: `https://www.sp-cc.de/files/eas_scoring_explanation.txt`). DaVinci should be at least as aggressive as plain Patricia. A sacrifice counts when the side is down at least 1 pawn of material for 8+ plies.
5. **Robustness.** 50 bullet games (1+0) with no illegal moves, no time losses and no crashes.

## 11. Milestones

1. Load and normalize the exported PGN. Print game counts by site, time class and result.
2. Features plus unit tests.
3. Build the dataset and train. Print accuracy metrics and top weights.
4. Build Patricia on the Mac and pass the smoke test.
5. UCI wrapper with `StyleOff`, so it starts as a pure passthrough. Load it in a GUI and play a game.
6. Turn on style selection. Run the style and strength tests.
7. Tune `StyleMargin` and `Candidates` from the test results.
8. Lichess bot.

## 12. Later ideas (not in v1)

- **Bullet experiment (first thing after v1).** Train once with bullet games and once without. Keep bullet only if it improves top-1 accuracy on held-out blitz and rapid positions. Bullet is 60% of my rated games, but those moves are often rushed or premoved.
- Fetch games through the Chess.com and Lichess APIs so new games arrive without a manual export.
- Train only on my moves that a quick engine check rates as not mistakes, so the model learns "good me" instead of "average me."
- Weight recent games more, since my style has changed over time.
- Opening book built from my own repertoire (my most common lines) for the first 6 to 10 moves.
- Swap the linear model for a small neural net, or fine-tune a Maia network on my games, if the linear model plateaus.
- An "explain" mode that annotates a game with "Patricia wanted X, you would play Y."

## 13. Clarifications (Claude's calls, check these)

Gaps found while reviewing this document. Each was settled as below so tests can be written. Override any of them.

1. **Feature 811 is unused.** The table jumps from 810 to 812. Index 811 stays reserved and is always 0, so the vector size stays 815 and later indices don't shift.
2. **Phase order (787 to 804).** Phase 0 wins if fullmove <= 10. Otherwise phase 2 if non-pawn material for both sides combined (N=3, B=3, R=5, Q=9) is <= 26. Otherwise phase 1. The piece is the moving piece.
3. **"Before" vs "after" for attack features.** 779 and 780 are measured on the board after the move. 812 (escape) and 813 (free material) are measured on the board before the move.
4. **Username matching** is exact (case-insensitive), not a substring match, so an opponent whose name contains `vou6` is not mistaken for me.
5. **Test fixtures are small hand-made PGN files** copying the headers of my real export. My real games never go into the repo.
6. **Project skeleton.** Claude sets up the non-product files: `.gitignore`, `requirements.txt` (python-chess, numpy, pytest), `pytest` config and the empty `tests/` layout. Python 3.11 or newer in a virtual environment.
7. **`weights.json` carries a feature-version string** as well as the model version. The engine refuses to load weights whose feature version doesn't match `style/features.py`, which guards against the training/serving skew warned about in section 5.
8. **Validation split for early stopping.** Games are split by game number: `n % 10 == 9` is test, `n % 10 == 8` is validation, the rest is train. Early stopping watches the validation games, so the test games stay untouched until the final report.
9. **Full-batch training.** With about 45k training positions, each Adam step uses the whole training set (about 0.15 s per step). So "epochs" became steps: up to 500 steps, stopping after 20 without validation improvement. The first real run stopped at step 383 after 67 s.

10. **Wrapper layout.** `davinci.py` is a thin entry point. The code lives in `wrapper/`: `uci_parse.py` (go, position, setoption and info parsing), `timeman.py` (the time budget), `base_engine.py` (the Patricia subprocess) and `engine.py` (the UCI server). Chess GUIs load the `davinci` launcher, which runs `davinci.py` with `.venv/bin/python`.
11. **`MoveOverhead` option** (spin 0 to 5000, default 100 ms) is the safety overhead from section 6 step 2. Time budget: `min(remaining / min(movestogo, 30) + 0.8 * increment, remaining / 2) - MoveOverhead`, with a floor of 50 ms, or 10 ms once under 2 s on the clock. Patricia is then sent `go movetime <budget>`. `go infinite`, `go depth` and `go nodes` are passed through.
12. **Failure handling.** If Patricia's `bestmove` is missing or illegal, DaVinci plays its best legal MultiPV line, and failing that any legal move. A search that overruns its budget by 1 s gets `stop`. If there's still no answer 1 s later, Patricia is killed and restarted on the next search. The same happens if it crashes or can't be started.

13. **Verify search mode replaces MultiPV for DaVinci.** MultiPV 5 costs Patricia 3 to 4 plies at 300 ms (depth 12-13 instead of 15-17). Verify mode gives Patricia's single-line search 70% of the budget, then checks the style model's top `StyleChecks` (default 2) moves, other than Patricia's, with short searches of the position after each. The check reuses Patricia's hash. Patricia has no `searchmoves`, so this is how one move gets scored. The candidates are Patricia's line 1 plus the checked moves, then the same margin rule. `SearchMode` = `verify` (DaVinci) or `multipv` (Little DaVinci).
14. **Patricia's Move_Overhead is set to 10 ms.** Patricia subtracts its own overhead (default 50) from every `movetime`, which turned a 50 ms search into 2 ms and doubled up with DaVinci's own `MoveOverhead`.
15. **Strength tests use `tools/match.py`, not fastchess or cutechess.** It's a python-chess referee with wall-clock clocks, 50 balanced openings each played with both colors, and adjudication from line-1 scores only (python-chess merges MultiPV info lines). Experiments run from a frozen copy of the code (`git archive`), because each game launches `./davinci` afresh.
16. **Move speed.** `MaxMoveTime` (ms, default 0 = no cap) caps the thinking time per move, and `OpeningMoveTime` (default 0) caps it during the first `OpeningMoves` (default 10) moves. The Lichess configs use 15000, 2000 and 10. A book move's check gets at most 500 ms (`BOOK_MOVE_MS`), so opening moves come out in about half a second. Measured at 3+2: book moves 0.3 to 0.5 s (was 5.8 s), middlegame moves 1.5 s.

## 14. Results log

**2026-12-01, model m1, feature version f1.** 1,601 rated blitz and rapid games. Train 1,281 games (44,671 positions), validation 160 (5,472), test 160 (5,668).

| Held-out test games | Top-1 | Top-3 |
|---|---|---|
| All positions | 31.8% (random 6.0%) | 59.5% (random 17.0%) |
| Opening | 28.9% | 62.9% |
| Middlegame | 30.6% | 55.6% |
| Endgame | 36.5% | 62.1% |

Mean log-likelihood -2.295. Train accuracy (31.9%) is the same as test, so the model isn't overfitting. The 25% top-1 target is met.

Expected positives all came out positive: gives check +1.48, enemy king distance -2 or closer +0.34, near enemy king +0.15, pawn storm +0.13. The strongest preferences are castling, captures (compared to "no capture" at -1.51), free material and escaping attacks. The strongest dislikes are leaving a piece undefended on an attacked square (-1.92) and sacrifices or offers (-1.44). Weights inside a mutually exclusive group (capture type, king-distance bucket, phase and piece, rank change) only mean something relative to each other.

## 15. Little DaVinci

A second engine identity (`little-davinci` launcher, `id name Little DaVinci`) that plays like me, mistakes included, at about my rating (2100). Same code, different defaults:

| Option | DaVinci | Little DaVinci |
|---|---|---|
| `SearchMode` | verify | multipv |
| `Candidates` | 5 | 8 |
| `StyleMargin` | 5 (0.5%, section 17) | 100 (10%) |
| `StyleTemperature` | 0: always the style favourite | 100: sample by the style model's probabilities |
| `BookMargin` | 50 (5%) | 100 (10%) |

With a temperature T > 0, each surviving candidate is played with probability proportional to exp(style score / T). At T = 1 that is the model's own P(move), restricted to the survivors. The safety rules still hold: a forced mate is always played, and a move into a forced mate is never chosen when the best line isn't one. Calibration to 2100 is a later step (for example real games on Lichess, or matches against engines of known human-like strength).

## 16. Opening book from my games

`style/book.py` builds `style/book.json`: for my first 10 moves (20 plies), every position I reached at least 3 times, with my moves there and how often I played each. Positions are keyed by EPD, so transpositions merge. The held-out test games are left out, so the style test isn't scored on games the book learned from. The current book has 374 positions from 1,441 games.

When style is on and a clock is running, the engine first looks up my book move: the most common for DaVinci, sampled by frequency for Little DaVinci. Patricia searches for 70% of the budget. If it already plays the book move, that's played. Otherwise the book move gets one check search, and it's played if it's within `BookMargin` of Patricia's best (same mate rules). If not, the normal style choice runs. Options: `OwnBook` (default on), `BookPath`, `BookMargin`. With `StyleOff` the book is never used, so A/B tests stay clean.

## 17. Results log: milestones 6 and 7 (2026-12-01, cloud machine, 4 cores)

**Style test** (section 10.2), 2,000 positions from the held-out games, 100 ms per move. Patricia's single best move matches my move 38.3% of the time; the style model alone, 31.4%.

| DaVinci margin | MultiPV 5 mode | Verify mode |
|---|---|---|
| 0% | 38.8% (+0.5) | 39.7% (+1.3) |
| 0.5% | 40.1% (+1.8) | 40.1% (+1.7) |
| 1% | 40.9% (+2.6) | 40.4% (+2.0) |
| 1.5% | 40.9% (+2.6 ± 1.9) | 41.0% (+2.6 ± 1.6) |
| 2.5% | 40.8% (+2.5) | 40.8% (+2.4) |

Below the +5 point target. The gains are largest in openings and endgames.

**Strength test** (section 10.3), 10+0.1 against DaVinci with `StyleOff` (plain Patricia behind the same wrapper):

| DaVinci setup | Games | Score | Elo (95%) |
|---|---|---|---|
| MultiPV 5, margin 1.5% | 80 (stopped) | +0 =8 -72 | -512 (-703 to -418) |
| MultiPV 5, all-zero weights (always line 1) | 100 | +12 =63 -25 | -45 (-87 to -5) |
| Verify, margin 1.5% | 100 | +4 =45 -51 | -177 (-231 to -130) |

Most of the cost is the style choice, not the search. At an even position 1.5% of win probability is about 16 cp, and Patricia punishes small concessions that a human would never notice. No time losses, illegal moves or crashes in any of these 380 games.

**Margin and book, clean runs from a frozen snapshot** (100 games each, 10+0.1, vs StyleOff):

| DaVinci setup | Score | Elo (95%) |
|---|---|---|
| Verify, margin 0.5%, book off | +3 =68 -29 | -92 (-130 to -57) |
| Verify, margin 0.5%, book on | +6 =67 -27 | -74 (-113 to -37) |

**Style test with the book** (verify mode, 2,000 held-out positions; Patricia 38.6%): margin 0% 41.2% (+2.6), 0.5% 41.6% (+3.0 ± 1.4), 1% 41.9% (+3.2), 1.5% 41.9% (+3.4). In the 154 positions where a book move passed its check, it matched my move 57.8% of the time (Patricia 33.1%). Openings went from 32.4% to 41.9%.

**Decision:** DaVinci's default `StyleMargin` is now 5 (0.5%). Going from 0.5% to 1.5% doubles the strength cost (about -75 to -177 Elo) for 0.4 points of style. Status against section 10's targets: style +3.0 points (target +5), strength about -75 Elo in self-play (target -50). Next levers: train the style model on choices between near-equal engine moves rather than all legal moves, use more threads or time (the cost shrinks with depth), and expand the book.

## 18. Strength against bots (2026-12-03)

PradoBot started on Lichess at a 3000 blitz rating (Lichess's starting value for this bot account), so matchmaking paired it with top engine bots: 3 wins, 2 draws, 5 losses, settling at 2463 (provisional). Four changes followed, each keeping the style:

1. **Opponent-aware settings.** lichess-bot passes `UCI_Opponent`. Against computers DaVinci uses `BotStyleMargin` 0, `BotBookMargin` 2%, no `MaxMoveTime`/`OpeningMoveTime` caps, about 1/20 of the clock per move (`BotMovesLeft`), `BotThreads`, and the full budget for book checks. Little DaVinci keeps its 10% margins against everyone.
2. **Syzygy tablebases** (3-4-5 pieces, `tools/get_syzygy.sh`), passed through as `SyzygyPath`.
3. **NEON port of Patricia** (`tools/patches/patricia-neon.patch`, applied by `build_patricia.sh`). Cross-compiled for aarch64 and run under qemu, it gives the official bench fingerprint 3187856.
4. **Stockfish 19 as the base engine** (`tools/build_stockfish.sh`, fingerprint 2497913, also checked on aarch64 under qemu). PradoBot's configs now use `BaseEnginePath: ./engines/stockfish`. Little DaVinci stays on Patricia.

**Measurements** (x86 cloud machine with AVX2, where Patricia has its fast path; 10+0.1, 1 thread, frozen snapshot):

| Match | Score | Elo (95%) |
|---|---|---|
| DaVinci on Patricia, bot margins (0% style, 2% book) vs plain Patricia | +9 =70 -21 | -42 (-79 to -5); human settings were -74 |
| DaVinci on Stockfish vs DaVinci on Patricia, both with bot margins | +63 =36 -1 | **+252 (+201 to +315)** |

**Style is unchanged by the switch** (style test, 2,000 held-out positions, 100 ms, verify mode, book margin 2%):

| Base engine | Its own top move matches me | DaVinci at 0% margin | DaVinci at 0.5% |
|---|---|---|---|
| Patricia | 38.2% | 40.6% (+2.4 ± 1.2) | 40.9% (+2.6) |
| Stockfish | 37.9% | 40.4% (+2.5 ± 1.3) | 40.6% (+2.6) |

Book moves that passed their 2% check matched my real move 56 to 57% of the time on both. The trade-off is that Patricia was originally chosen for its aggression, and Stockfish is a more balanced player. The style layer, opening book and every setting are unchanged, and `BaseEnginePath` switches back in one line.

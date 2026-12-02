# The UCI protocol, and what DaVinci needs

UCI (Universal Chess Interface) is a line-based text protocol over standard input and output. The GUI or DaVinci writes commands to your engine's stdin, and your engine writes responses to stdout. **Flush after every line** (`std::endl`, or `std::cout << std::flush`). Unflushed output is the number-one "my engine hangs in the GUI" bug.

## Commands the engine receives

| Command | Meaning and required response |
|---|---|
| `uci` | Identify yourself: `id name X`, `id author Y`, then one `option ...` line per option, then `uciok`. |
| `debug on` / `debug off` | Optional; you can ignore it. |
| `isready` | Reply `readyok` once all previous commands are processed (nets loaded, hash allocated). **Must be answered even during a search.** |
| `setoption name <id> [value <x>]` | Change an option. Names may contain spaces, and values too (paths). Match names case-insensitively. Only sent when not searching. |
| `ucinewgame` | The next position is from a new game. Clear the hash, histories, killers. Not always sent, so don't depend on it. |
| `position startpos [moves m1 m2 ...]` | Set up the start position and play the moves. |
| `position fen <6 fields> [moves ...]` | Set up from FEN and play the moves. |
| `go [params]` | Start searching. Parameters below. Reply eventually with `bestmove`. |
| `stop` | Stop searching *now*, and send `bestmove` (exactly once). |
| `ponderhit` | The predicted move was played; switch from pondering to a normal search. Only if you support `Ponder`. |
| `quit` | Exit as soon as possible. |

**`go` parameters:**

| Parameter | Meaning |
|---|---|
| `wtime <ms>` / `btime <ms>` | Time left on each clock. |
| `winc <ms>` / `binc <ms>` | Increment per move. |
| `movestogo <n>` | Moves until the next time control (classical controls only). |
| `movetime <ms>` | Search exactly this long. **DaVinci always uses this** (below). |
| `depth <n>` / `nodes <n>` / `mate <n>` | Fixed-depth, fixed-nodes, or mate search. |
| `infinite` | Search until `stop` (GUI analysis mode). |
| `searchmoves m1 m2 ...` | Restrict the root to these moves. |
| `ponder` | Search in ponder mode (on the opponent's time). |

## What the engine sends

| Output | Meaning |
|---|---|
| `id name ...` / `id author ...` | After `uci`. |
| `uciok`, `readyok` | Handshakes. |
| `bestmove <move> [ponder <move>]` | Search result. Exactly one per `go`, and always a **legal** move. With no legal moves, send `bestmove 0000`. |
| `info ...` | Progress, one line per update (fields below). |
| `option name <id> type <t> ...` | Option declarations, after `uci`. |

**`info` fields:** `depth`, `seldepth`, `multipv <k>`, `score cp <x>` or `score mate <n>` (n in *moves*, not plies; negative if you're getting mated), optionally `lowerbound` / `upperbound`, `nodes`, `nps`, `time` (ms), `hashfull` (per mille), `tbhits`, `pv <moves...>`, `currmove`, `currmovenumber`, `string <free text>`.

Mate scores: if your internal score is `MATE - ply_to_mate`, the UCI mate value is `(MATE - score + 1) / 2` when winning, and `-(MATE + score) / 2` when losing (Appendix E does this).

## Options

```text
option name Hash type spin default 16 min 1 max 65536
option name Threads type spin default 1 min 1 max 256
option name MultiPV type spin default 1 min 1 max 256
option name Move Overhead type spin default 10 min 0 max 5000
option name Ponder type check default false
option name UCI_Chess960 type check default false
```

Types: `check` (true/false), `spin` (integer with min and max), `combo` (`default X var A var B`), `string`, and `button` (no value). Conventional names worth using exactly: **Hash** (MB), **Threads**, **MultiPV**, **Ponder**, **UCI_Chess960**, **UCI_ShowWDL**, **UCI_LimitStrength** with **UCI_Elo**.

## The threading model

`go` must return control to the input loop at once, so the engine can still read `stop`, `isready` and `quit`. The standard structure:

- The **main thread** reads stdin line by line and handles commands.
- `go` starts a **search thread**. The search polls an `std::atomic<bool> stop` flag (and the clock) every few thousand nodes.
- `stop` sets the flag. The search unwinds, and **the search thread** prints `bestmove`.
- Before handling `position`, `setoption`, `ucinewgame` or a new `go`, the main thread **waits for the previous search to finish** (join).
- `quit` sets the flag, joins, and exits.

Appendix E's `main()` is exactly this, in about 60 lines.

## The DaVinci contract

DaVinci (`wrapper/base_engine.py` and `wrapper/engine.py` in your repo) talks to its base engine like this. **Your engine must satisfy every point to replace Patricia.**

**Startup**
- DaVinci sends `uci` and waits up to **10 seconds** for `uciok`, then `isready` and up to 10 seconds for `readyok`. Load your NNUE in well under that. Embed it in the binary (chapter 16).
- It records the names of the options you advertise, and only ever sets options **you advertise**: `Hash`, `Threads`, `MultiPV`, `Skill_Level` (Patricia's; skip it) and `Move_Overhead` (with an underscore: Patricia's spelling).

**Every move**
- DaVinci forwards the GUI's `position ...` command **verbatim**, then sends **`go movetime N`**. It does its own time management, so `N` is already the budget.
  - **Honour `movetime` precisely.** Patricia subtracts its `Move_Overhead` (default 50 ms) from movetime, which made 50 ms searches into 2 ms ones until DaVinci set it to 10. Search for `N` minus a few milliseconds, no more and no less.
  - If DaVinci gets no `bestmove` within **N + 1 s**, it sends `stop`. If there's still nothing **1 s** later, it kills your engine and restarts it for the next move.
- **Verify mode (DaVinci's default)** runs your engine three times per move: a main search with `MultiPV 1` (70% of the budget), then `position <same> moves <candidate>` with `go movetime` for each of two style candidates, with no `ucinewgame` in between. **A transposition table that survives between searches makes those follow-up searches much better**, so never clear the TT on `position` or `go`.
- **Little DaVinci** sets `MultiPV 8` and does one search. If you don't advertise `MultiPV`, it silently gets only one line.

**What it reads**
- Every `info` line that has both `score` and `pv`. It keeps the **latest** line per `multipv` index (a missing `multipv` means 1), takes the **first move of the pv** as the candidate and the score as its value.
- It **ignores** lines containing `lowerbound`, `upperbound` or `string`. So when an aspiration window fails (chapter 12), either don't print that line or mark it with `lowerbound`/`upperbound`. Never print an unmarked fail-high or fail-low score: DaVinci would believe it.
- Scores must be from the **side to move's** point of view, in centipawns, or `mate <n>`.
- Your `bestmove` is played in passthrough mode. If it's missing or illegal, DaVinci falls back to your best legal MultiPV line.

**Also**
- `isready` may arrive while you search; answer it immediately.
- `quit` may arrive mid-search; exit within a second.
- `stop` must make `bestmove` arrive quickly, even mid-iteration: return the best move from the last completed iteration, or the best so far in the current one if it's already better.

## Testing your UCI layer

1. **By hand:** run the engine and type `uci`, `isready`, `position startpos moves e2e4`, `go movetime 1000`.
2. **With DaVinci's tests:** `tests/test_davinci_uci.py` has `test_real_patricia_default_path`. Copy it, point `BaseEnginePath` at your engine, and run it.
3. **In a GUI:** add it to En Croissant and play it.
4. **Under a referee:** `python -m tools.match --a ./yourengine --b engines/patricia --games 20 --tc 10+0.1`. Any illegal move, crash or time loss is reported (chapter 17).

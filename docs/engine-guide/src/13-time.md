# Time management

## Under DaVinci: just honour `movetime`

DaVinci always sends `go movetime N`, with `N` already computed from the clock (`wrapper/timeman.py`) and capped by `MaxMoveTime` and `OpeningMoveTime`. So for DaVinci your engine needs only one thing: **stop very close to `N` ms**. Not much earlier, which wastes strength, and never later. Leave yourself a few milliseconds for output: `hard_limit = N - 5`.

Check the clock every 1,024 or 2,048 nodes, and also between iterations. If the next iteration has no chance of finishing, starting it is wasted time. That only applies under a full clock, though: with `movetime`, use all of it.

## When you're used directly (GUIs, fastchess, Lichess without DaVinci)

You get `wtime/btime/winc/binc` and must budget yourself. Use two limits:

- **Soft limit:** after an iteration completes, don't start another if this much time has passed.
- **Hard limit:** abort mid-search if this much time has passed.

A good, simple scheme:

```cpp
int64_t left = us == WHITE ? wtime : btime, inc = us == WHITE ? winc : binc;
int mtg = movestogo ? std::min(movestogo, 50) : 25;     // assume ~25 moves left
int64_t base = left / mtg + inc * 3 / 4;
int64_t soft = std::min(base, left / 2) - overhead;
int64_t hard = std::min(base * 3, left / 2) - overhead;
```

`overhead` is a `Move Overhead` option, about 10 to 50 ms, for process and network lag.

## Making the soft limit smarter

Once the basics work, scale the soft limit by how settled the search is:

- **Best-move stability:** if the best move hasn't changed for several iterations, stop early (multiply soft by 0.6 to 0.8). If it just changed, allow more time.
- **Node fraction:** if the best move used, say, 90% of the root's nodes, it's clearly best, so stop early. If only 30%, alternatives are close, so think longer. Many top engines use this.
- **Score drops:** if the score fell sharply from the previous iteration, allow more time to find a defence.

Each scaling is a small, testable change. SPRT them at short time controls (chapter 17).

## Other modes

- `go depth N`: stop after iteration N.
- `go nodes N`: stop when the node count passes N. Useful for deterministic tests and data generation.
- `go infinite`: search until `stop`, and never send `bestmove` before it.
- `go ponder` (optional): search on the opponent's time, and switch to a timed search on `ponderhit`. Not needed for DaVinci: it doesn't ponder.

## Never lose on time

- Poll the clock often enough. At around 1 million nodes per second, every 2,048 nodes is every ~2 ms.
- On `stop` or a timeout, unwind immediately. No expensive work after the flag is set.
- **Always** print `bestmove`, even from depth 1, and even if the search was cut short in the first iteration. Fall back to the first legal move, like minichess.
- Test bullet: 50 games at 1+0 under `tools/match.py` with zero time losses (DaVinci's design section 10.5).

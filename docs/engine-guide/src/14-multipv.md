# MultiPV and searchmoves

DaVinci's two modes use the base engine differently. Little DaVinci's `multipv` mode needs **MultiPV**: the top K moves with exact scores. DaVinci's `verify` mode would be cheaper and more accurate with **searchmoves**. Patricia has no searchmoves, which is why verify mode searches "the position after the candidate move" instead. Your engine can do both properly.

## MultiPV

With `MultiPV = K`, the engine reports the best K root moves, each with its own exact score and PV, at every depth. The standard implementation, in the root search of each iteration:

```cpp
std::vector<Move> excluded;
for (int pv_index = 0; pv_index < K && pv_index < num_legal_root_moves; pv_index++) {
    // search the root, skipping every move in `excluded`
    int score = aspiration_search(root, depth, prev_score[pv_index], excluded);
    if (stopped) break;
    Move best = pv[0][0];
    record_line(pv_index + 1, score, pv[0]);     // multipv index is 1-based
    excluded.push_back(best);
}
// sort the lines by score, then print one info line per multipv index
```

Details that matter:

- **Each line gets its own aspiration window,** based on that line's previous score.
- **Report exact scores only.** A fail-high or fail-low on a line must not be printed as if final. Print it with `lowerbound`/`upperbound`, or not at all. DaVinci compares lines' scores directly, so a bound mislabelled as exact makes it choose badly.
- **Sort** the lines by score before printing (line 1 = best). Ties: keep search order.
- **The `multipv` field** is 1-based: `info depth 14 multipv 3 score cp 12 ... pv g1f3 ...`.
- **The cost:** K lines cost roughly K times the root work, minus TT reuse. Patricia lost 3 to 4 plies at MultiPV 5 in 300 ms. This is a fact of MultiPV, not a bug, but good TT reuse between lines softens it.
- `bestmove` is line 1's move.
- If there are fewer legal moves than K, report what exists.

## searchmoves

`go searchmoves e2e4 d2d4 movetime 500` restricts the root to those moves. Implement it by filtering the root move list once, before the iteration loop. It's a small addition with a big payoff for DaVinci. Its verify mode could then:

- search the main line with MultiPV 1, and
- check each style candidate with `searchmoves <candidate>` from the **same root**, with the same perspective and a TT already warm from the main search.

That's cleaner than "search the position after the move and negate the score", which loses a ply of perspective and mixes depths. Once your engine supports it, ask for a DaVinci change: if the base engine advertises searchmoves support (for example via an option), use it.

## A MultiPV test

1. In the start position, `setoption name MultiPV value 5` then `go depth 10`. You should get 5 distinct first moves, in descending score order, at every completed depth.
2. In a position with exactly 3 legal moves and MultiPV 5, you get 3 lines.
3. In a position with a forced mate, line 1 shows `score mate N`, and the other lines show their own (worse) scores.
4. Run DaVinci's real-engine test with `SearchMode multipv` against your engine, and check that its decision line (`info string ... survivors ...`) shows several candidates.

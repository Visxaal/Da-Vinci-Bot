# Pruning, reductions and extensions

Alpha-beta only prunes what's *provably* irrelevant. Strong engines go further. They **prune** moves that are very unlikely to matter, **reduce** the depth of moves that probably don't matter, and **extend** forcing lines. Each technique is a bet. Together, done well, they're worth well over a thousand Elo, and they're why modern engines reach depth 30+ in seconds.

**Implement these one at a time, in roughly this order, and SPRT-test each one** (chapter 17). The parameter values given are typical *starting points* from the engine-development community. Your best values will differ, and SPSA tuning (chapter 17) finds them.

## 1. Principal Variation Search (PVS)

After the first move at a node (presumed best, thanks to good ordering), search the rest with a **null window** `[alpha, alpha + 1]`. That only asks "is this move better than alpha?", which is much cheaper. If one is, re-search it with the full window:

```cpp
int score;
if (moves_searched == 0) {
    score = -search(next, depth - 1, -beta, -alpha, ply + 1);
} else {
    score = -search(next, depth - 1, -alpha - 1, -alpha, ply + 1);     // null window
    if (score > alpha && score < beta)                                  // only possible in PV nodes
        score = -search(next, depth - 1, -beta, -alpha, ply + 1);       // re-search
}
```

`pv_node = beta - alpha > 1`. Most pruning below is applied only in **non-PV** nodes.

## 2. Aspiration windows

At the root, from depth ~4 onwards, search with a narrow window around the previous iteration's score instead of `[-INF, INF]`:

```cpp
int delta = 20, alpha = prev - delta, beta = prev + delta;
while (true) {
    score = search(root, depth, alpha, beta, 0);
    if (stopped) break;
    if (score <= alpha)      { beta = (alpha + beta) / 2; alpha = std::max(score - delta, -INF); }
    else if (score >= beta)  { beta = std::min(score + delta, INF); }
    else break;
    delta += delta / 2;      // widen
}
```

While a window fails, the score is only a bound. **Print it with `lowerbound`/`upperbound`, or not at all.** DaVinci ignores bound lines, but would trust an unmarked one (chapter 8).

## 3. Null move pruning (NMP)

Let the side to move "pass", and search the opponent's reply with reduced depth. If we're *still* above beta after giving away a whole move, the position is so good that a real move will be too:

```cpp
if (!pv_node && !in_check && static_eval >= beta && depth >= 3
    && has_non_pawn_material(p, p.side) && !previous_move_was_null) {
    int R = 3 + depth / 3;                                   // typical: R = 3 + depth/3
    Position next = make_null_move(p);                       // flip side, clear ep, update key
    int score = -search(next, depth - 1 - R, -beta, -beta + 1, ply + 1);
    if (score >= beta) return score >= MATE_BOUND ? beta : score;   // don't trust null-move mates
}
```

The **non-pawn-material** condition avoids **zugzwang** positions (mostly pawn endgames), where passing would be an advantage. It's one of the largest single gains, often 50 to 100+ Elo.

## 4. Reverse futility pruning (RFP, "static null move")

At shallow depths in non-PV nodes, if the static evaluation is far above beta, assume a cutoff:

```cpp
if (!pv_node && !in_check && depth <= 8 && static_eval - 80 * depth >= beta)
    return static_eval;
```

It's cheap and strong. Use an "improving" flag (eval better than two plies ago) to adjust the margin later.

## 5. Late move reductions (LMR)

Moves late in a well-ordered list are rarely best. Search them with **reduced depth**, and re-search at full depth only if they surprise:

```cpp
// precompute: lmr[d][m] = 0.75 + log(d) * log(m) / 2.25   (typical starting constants)
int r = 0;
if (depth >= 3 && moves_searched >= 3 && is_quiet(m) && !in_check) {
    r = lmr[depth][moves_searched];
    if (!pv_node) r++;                  // reduce more in non-PV nodes
    if (gives_check(next)) r--;          // reduce checks less
    r -= history_of(m) / 8192;           // reduce good-history moves less
    r = std::clamp(r, 0, depth - 2);
}
score = -search(next, depth - 1 - r, -alpha - 1, -alpha, ply + 1);          // reduced, null window
if (score > alpha && r > 0)  score = -search(next, depth - 1, -alpha - 1, -alpha, ply + 1);  // full depth
if (score > alpha && score < beta) score = -search(next, depth - 1, -beta, -alpha, ply + 1);  // full window
```

LMR is, with NMP, among the biggest gains in modern engines, often 100+ Elo once tuned.

## 6. Late move pruning (LMP)

At low depth in non-PV nodes, after enough quiet moves have been tried, skip the remaining quiets entirely:

```cpp
if (!pv_node && !in_check && depth <= 6 && quiets_searched >= 3 + depth * depth)
    skip_quiets = true;
```

## 7. Futility pruning

At low depth, if the static eval plus a generous margin can't reach alpha, quiet moves can't either:

```cpp
if (!pv_node && !in_check && depth <= 6 && is_quiet(m) && best > -MATE_BOUND
    && static_eval + 100 + 100 * depth <= alpha)
    continue;   // skip this quiet move
```

## 8. SEE pruning

At low depth, skip moves whose static exchange is clearly losing: quiets with `see < -50 * depth`, captures with `see < -100 * depth` (typical thresholds). In quiescence search, skip all captures with SEE < 0. That's a large, safe speedup.

## 9. Quiescence search delta pruning

In quiescence search, if `stand_pat + value(captured piece) + 200 < alpha`, the capture can't raise alpha, so skip it (unless it's a promotion).

## 10. Extensions

- **Check extension** (chapter 9): extend when in check. Basic and valuable.
- **Singular extensions** (advanced, milestone 7): if the TT move is much better than all alternatives (shown by a reduced-depth search *excluding* it, failing low against `tt_score - margin`), extend it by one ply. It's worth a lot in top engines, but tricky. Do it last.

## 11. Internal iterative reductions (IIR)

If a node has **no TT move** at decent depth (`depth >= 4`), reduce its depth by 1. Without a TT move, ordering is poor and the node is likely unimportant. That's a simple, reliable gain.

## Putting it together: the node, top to bottom

```text
search(node, depth, alpha, beta, ply):
  if depth <= 0: return qsearch
  draw checks (repetition, 50-move), mate distance pruning
  TT probe: tt_move, tt cutoff in non-PV nodes
  in_check?  static_eval = in_check ? none : (tt eval or evaluate())
  if !pv && !in_check:
      reverse futility pruning
      null move pruning
  internal iterative reduction (no tt_move, depth >= 4)
  for each move from the staged picker:
      skip illegal (or generate legal)
      late move pruning / futility / SEE pruning (quiet moves, non-PV, best not mated)
      make move; push key to repetition history
      extensions (check, singular)
      PVS + LMR search
      unmake / pop key
      update best, alpha, PV; on beta cutoff: update killers, history, countermove; break
  no legal moves -> mate or stalemate score
  TT store
  return best
```

## Pruning safety rules

- **Never prune in check** (except via proven-safe extensions).
- **Never prune when the best score so far is a mated score,** or you may skip the only defence. Use `best > -MATE_BOUND` as the guard.
- **Never apply NMP, RFP or futility when beta is a mate score.**
- **At the root, never prune or reduce the first move.** Most engines don't prune at the root at all.

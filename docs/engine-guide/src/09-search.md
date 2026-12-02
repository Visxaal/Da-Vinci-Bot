# Search fundamentals

## Negamax

Chess is zero-sum, so a score for White is the negation of the score for Black. **Negamax** writes minimax with a single function, where scores are always from the side to move's view:

```cpp
int negamax(Position& p, int depth) {
    if (depth == 0) return evaluate(p);            // from the side to move's view
    int best = -INF;
    for (Move m : legal_moves(p)) {
        Position next = make(p, m);
        best = std::max(best, -negamax(next, depth - 1));
    }
    return best;   // (plus mate/stalemate handling, below)
}
```

That visits every node: about 35<sup>d</sup> leaves. Hopeless beyond depth 5 or so.

## Alpha-beta

Track a window `[alpha, beta]`. **alpha** is the score the side to move is already guaranteed elsewhere, and **beta** is the most the opponent will allow. If a move scores `>= beta`, the opponent would never let this position happen, so stop searching it. That's a **beta cutoff**.

```cpp
int alphabeta(Position& p, int depth, int alpha, int beta, int ply) {
    if (depth == 0) return qsearch(p, alpha, beta, ply);
    int best = -INF, legal = 0;
    for (Move m : ordered_moves(p)) {
        Position next;
        if (!make_move(p, m, next)) continue;
        legal++;
        int score = -alphabeta(next, depth - 1, -beta, -alpha, ply + 1);
        if (score > best) {
            best = score;
            if (score > alpha) {
                alpha = score;               // new best line: update the PV here
                if (alpha >= beta) break;    // beta cutoff (fail high)
            }
        }
    }
    if (legal == 0) return in_check(p) ? -MATE + ply : 0;   // mated, or stalemate
    return best;
}
```

With **perfect move ordering**, alpha-beta visits about 35<sup>d/2</sup> leaves, roughly doubling the depth you reach in the same time. In practice, how close you get to that ideal is decided by **move ordering** (chapter 11). That's why ordering matters so much.

**Fail-soft vs fail-hard:** the code above returns `best`, which may lie outside `[alpha, beta]` (fail-soft). Fail-hard clamps the result to the window. Fail-soft gives more information to the transposition table and aspiration windows. Use fail-soft.

**The three node types**, which pruning decisions depend on:

- **PV node:** the window is open (`beta - alpha > 1`), and the score is expected to be inside it.
- **Cut node:** expected to fail high. Usually the first move gives a cutoff.
- **All node:** expected to fail low. Every move must be searched.

After PVS (chapter 12), almost every node is searched with a *null window* `[alpha, alpha + 1]`, and only the principal variation gets the full window.

## Mate scores

Use `MATE = 31000` (or similar) and return `-MATE + ply` when the side to move is mated at distance `ply` from the root. Then a mate found sooner scores higher, so the engine prefers the fastest mate and delays being mated as long as possible. Anything with `|score| > MATE - MAX_PLY` is a mate score. Scores like that need adjusting when stored in the transposition table (chapter 10).

**Mate distance pruning** (cheap, safe, small gain): at ply `ply`, the best possible result is mating next move, `MATE - ply - 1`. So `alpha = max(alpha, -MATE + ply)`, `beta = min(beta, MATE - ply - 1)`, and if `alpha >= beta`, return `alpha`.

## Draws inside search

At the top of every non-root node:

```cpp
if (ply > 0 && (p.halfmove >= 100 || is_repetition(p) || insufficient_material(p)))
    return 0;   // (some engines return a tiny random value around 0 to avoid "draw blindness")
```

The 50-move check should come *after* detecting mate if you want to be exact (a mate on the 100th half-move wins). Most engines accept the rare inaccuracy.

## Quiescence search

At depth 0, a static evaluation in the middle of a capture sequence is nonsense: you're "up a queen" just before it gets recaptured. **Quiescence search** keeps searching **captures** (and queen promotions) until the position is quiet:

```cpp
int qsearch(Position& p, int alpha, int beta, int ply) {
    int stand_pat = evaluate(p);           // the side to move may decline to capture
    if (stand_pat >= beta) return stand_pat;
    alpha = std::max(alpha, stand_pat);
    int best = stand_pat;
    for (Move m : captures_ordered_by_mvv_lva(p)) {
        // later: skip captures with SEE < 0, and delta pruning (chapter 12)
        Position next;
        if (!make_move(p, m, next)) continue;
        int score = -qsearch(next, -beta, -alpha, ply + 1);
        if (score > best) {
            best = score;
            if (score > alpha) { alpha = score; if (alpha >= beta) break; }
        }
    }
    return best;
}
```

**Checks in quiescence search:** when the side to move is in check, "standing pat" is illegal: it might be mate. Better engines handle this by generating *all* evasions when in check in quiescence search (no stand pat), returning a mate score if none are legal. Start simple (as above), then add check evasions and test them.

## Iterative deepening

Search depth 1, then 2, then 3, and so on, until time runs out. It sounds wasteful, but it's faster than searching straight to depth *d*, because each iteration's best move, and the transposition table it fills, make the next iteration's ordering near-perfect. It also gives you an answer at any moment:

```cpp
Move best = first_legal_move;
for (int depth = 1; depth <= max_depth; depth++) {
    int score = alphabeta(root, depth, -INF, INF, 0);   // later: aspiration windows
    if (stopped) break;          // discard the unfinished iteration...
    best = pv[0][0];             // ...but keep completed ones
    print_info(depth, score);
    if (soft_time_exceeded()) break;   // chapter 13
}
print("bestmove", best);
```

**Using a partial iteration:** if the search is stopped mid-iteration, the root moves searched so far *are* valid. If one of them already scored above the previous iteration's best, it's safe and better to play it. Many engines do this. The simple version, which only uses completed iterations, is fine to start with.

## The principal variation (PV)

The PV is the line the engine expects: best move, best reply, and so on. Collect it with a **triangular PV table**. When a move raises alpha at ply `p`, the PV at `p` becomes that move followed by the PV at `p + 1`:

```cpp
pv[ply][0] = move;
for (int k = 0; k < pv_len[ply + 1]; k++) pv[ply][k + 1] = pv[ply + 1][k];
pv_len[ply] = pv_len[ply + 1] + 1;
```

Set `pv_len[ply] = 0` on entering every node. The root's PV is printed in `info ... pv`, and DaVinci reads its first move.

## Check extension

When the side to move is in check, search one ply deeper (`depth++` on entering the node). Checks are forcing, and cutting them off at the horizon misses mates. It's simple, and one of the most valuable extensions. Make sure qsearch handles checks sanely too, or you get "horizon" mates.

## Node counting and time polling

Count nodes (one per `make_move`, or per node entered). Every 1,024 or 2,048 nodes, check the clock and the stop flag, because reading the clock on every node is slow. When stopping, every level must return immediately. The returned scores are garbage at that point, so the root must never use the score or move of an interrupted search unless it's handled specially, as above.

## A quick sanity checklist for a new search

1. It finds mate in 1 and mate in 2 instantly (Appendix E's test positions: `r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4` is Qxf7#).
2. It captures a hanging queen, and doesn't capture a defended pawn with its queen.
3. The same position at the same fixed depth gives the same node count every time: the search is deterministic.
4. White-to-move and its colour-mirrored position give the same score.
5. It never plays an illegal move and never flags, under `tools/match.py`.

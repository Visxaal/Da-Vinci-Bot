# Move ordering and static exchange evaluation

Alpha-beta's efficiency depends almost entirely on searching the best move first. In a well-ordered engine, more than 90% of beta cutoffs happen on the **first** move searched. Measure this: count `first_move_cutoffs / total_cutoffs` and print it during development.

## The standard order

1. **TT move** (chapter 10).
2. **Good captures and queen promotions**, best first: MVV-LVA, or capture history plus SEE.
3. **Killer moves:** quiet moves that caused a cutoff at the same ply in a sibling node.
4. **Countermove:** the quiet move that last refuted the opponent's previous move.
5. **Other quiet moves**, by **history** score.
6. **Bad captures** (SEE < 0), last.

## MVV-LVA

*Most Valuable Victim, Least Valuable Attacker:* order captures by victim value first, then by cheapest attacker. PxQ before QxQ before QxP.

```cpp
int mvv_lva(const Position& p, Move m) {
    int victim   = is_ep(m) ? PAWN : p.board[move_to(m)] % 6;
    int attacker = p.board[move_from(m)] % 6;
    return victim * 10 - attacker;
}
```

## Killer moves

Keep two killers per ply. When a **quiet** move causes a beta cutoff, store it as killer 1, and shift the old killer 1 to slot 2 (unless it's the same move). Siblings at the same ply often have the same refutation, like a fork or a mate threat. Clear killers for ply + 1 or ply + 2 when entering a node, or at each new search.

## The history heuristic

A table `history[color][from][to]` (the "butterfly" table) scores quiet moves by how often they caused cutoffs anywhere in the tree. Use a bonus that grows with depth, and **gravity**, so values stay bounded and old information fades:

```cpp
void update_history(int& h, int bonus) {          // bonus may be negative (a "malus")
    h += bonus - h * std::abs(bonus) / MAX_HISTORY;   // stays within [-MAX_HISTORY, MAX_HISTORY]
}
int bonus = std::min(16 * depth * depth, 1200);    // typical starting point; tune later
```

When a quiet move causes a cutoff, give it `+bonus`, and give **every quiet move searched before it** at this node `-bonus` (the malus: they were tried first and failed). History grows into a family of related tables, each worth testing:

- **Capture history** `[piece][to][captured]`: orders captures beyond MVV-LVA.
- **Continuation history** `[prev piece][prev to][piece][to]`: how good a move is *after a specific opponent move*. It's a big gain in modern engines, so add it at milestone 4 or later.
- **Countermove** `[prev piece][prev to] -> move`.

## The staged move picker

Don't generate and sort everything up front. A **move picker** yields moves stage by stage, and many nodes cut off on the TT move or the first capture:

```cpp
enum Stage { TT_MOVE, GEN_CAPTURES, GOOD_CAPTURES, KILLERS, GEN_QUIETS, QUIETS, BAD_CAPTURES, DONE };
```

Within a stage, use **selection sort lazily**: scan the remaining moves for the highest score and swap it to the front, *one at a time*. If a cutoff comes early, you never sort the rest. Skip the TT move and killers when they reappear in the generated lists.

## Static exchange evaluation (SEE)

SEE estimates the material result of a capture sequence on one square, assuming both sides always recapture with their **least valuable** attacker, and either side may stop when continuing would lose. It's used to:

- order captures: SEE ≥ 0 are good captures, < 0 are bad captures, searched last;
- prune bad captures in quiescence search, and bad quiet moves at low depths (chapter 12).

The **swap algorithm**, with x-rays (pieces revealed behind an attacker when it moves):

```cpp
const int SEE_VALUE[6] = {100, 300, 300, 500, 900, 20000};

int see(const Position& p, Move m) {
    int from = move_from(m), to = move_to(m);
    int gain[32], d = 0;
    U64 occ = p.occ[WHITE] | p.occ[BLACK];
    U64 bishops = p.pieces[0][BISHOP] | p.pieces[1][BISHOP] | p.pieces[0][QUEEN] | p.pieces[1][QUEEN];
    U64 rooks   = p.pieces[0][ROOK]   | p.pieces[1][ROOK]   | p.pieces[0][QUEEN] | p.pieces[1][QUEEN];
    U64 attackers = attackers_to(p, to, occ);
    int side = p.side;
    int victim = move_flag(m) == EP_CAPTURE ? PAWN : (p.board[to] == NO_PIECE ? -1 : p.board[to] % 6);
    gain[0] = victim < 0 ? 0 : SEE_VALUE[victim];
    int piece = p.board[from] % 6;
    U64 from_bb = 1ULL << from;
    while (true) {
        d++;
        gain[d] = SEE_VALUE[piece] - gain[d - 1];         // if this piece is captured next
        if (std::max(-gain[d - 1], gain[d]) < 0) break;   // neither side wants to continue
        attackers &= ~from_bb;
        occ &= ~from_bb;
        attackers |= (bishop_attacks(to, occ) & bishops) | (rook_attacks(to, occ) & rooks);  // x-rays
        attackers &= occ;
        side ^= 1;
        U64 ours = attackers & p.occ[side];
        if (!ours) break;
        for (piece = PAWN; piece <= KING; piece++) {      // least valuable attacker
            U64 bb = ours & p.pieces[side][piece];
            if (bb) { from_bb = bb & -bb; break; }
        }
    }
    while (--d) gain[d - 1] = -std::max(-gain[d - 1], gain[d]);
    return gain[0];
}
```

This exact function was compiled against minichess and tested on the positions below. Promotions are ignored, which is fine for ordering. A **threshold** version, `see_ge(move, threshold)`, which answers "is SEE ≥ threshold?" with early exits, is faster for pruning. Write it once the plain version is tested.

**Test cases** (all verified against the code above):

| Position | Move | SEE |
|---|---|---|
| `4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1` (undefended pawn) | Rxd5 | +100 |
| `4k3/8/2p5/3p4/8/8/8/3RK3 w - - 0 1` (pawn defended by pawn) | Rxd5 | -400 |
| `4k3/8/2p5/3p4/4P3/8/8/4K3 w - - 0 1` | exd5 | 0 |
| `4k3/3r4/8/3p4/8/8/3R4/3RK3 w - - 0 1` (rooks doubled, x-ray) | Rxd5 | +100 |
| `4k3/8/8/3n4/8/4P3/8/3QK3 w - - 0 1` | Qxd5 | +300 |
| `4k3/8/2p5/3n4/8/4P3/8/3QK3 w - - 0 1` | Qxd5 | -600 |

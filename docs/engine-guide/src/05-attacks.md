# Attack generation and magic bitboards

## Leapers: precomputed tables

Knights, kings and pawns attack a fixed set of squares regardless of other pieces, so compute `knight_attacks[64]`, `king_attacks[64]` and `pawn_attacks[2][64]` once at startup with masked shifts. The knight needs two-file masks for the two-square sideways jumps:

```cpp
U64 b = 1ULL << sq;
U64 not_a = ~FILE_A, not_h = ~FILE_H;
U64 not_ab = ~(FILE_A | (FILE_A << 1)), not_gh = ~(FILE_H | (FILE_H >> 1));
knight_attacks[sq] = ((b << 17) & not_a)  | ((b << 15) & not_h)
                   | ((b << 10) & not_ab) | ((b <<  6) & not_gh)
                   | ((b >> 17) & not_h)  | ((b >> 15) & not_a)
                   | ((b >> 10) & not_gh) | ((b >>  6) & not_ab);
```

**Test:** a knight on a1 attacks exactly b3 and c2 (2 squares), a knight on d4 attacks 8, and a king on e1 attacks 5. Write these as unit tests.

## Sliders: the problem

A rook's attacks depend on which squares along its lines are occupied. There are three standard approaches:

1. **Ray walking:** loop outwards in each direction until hitting a piece. It's simple, and fine for initialisation, but too slow to use in search.
2. **Classical rays with bit scans:** precompute the 8 rays per square, find the first blocker with `lsb`/`msb`, and cut the ray there. Decent speed with no big tables.
3. **Magic bitboards:** one multiply, one shift, one table lookup. This is the standard in strong engines and what this chapter teaches.

(On x86 there's also **PEXT** bitboards via the BMI2 instruction. Apple Silicon has no PEXT, so use magics.)

## Magic bitboards, step by step

**1. The relevant-occupancy mask.** For a rook on d4, only pieces on the squares *between* d4 and the edges can block it. A piece on the edge square itself never matters: the ray stops there anyway. So the mask is the rook's rays *minus the edge squares*. For d4 that's d2, d3, d5, d6, d7, b4, c4, e4, f4, g4: 10 squares. A rook in a corner has 12 relevant squares (the most), and a bishop has between 5 and 9.

**2. Every blocker configuration.** A mask with *n* bits has 2<sup>n</sup> subsets, and each subset is a possible arrangement of blockers. The **Carry-Rippler trick** enumerates them all:

```cpp
U64 sub = 0;
do {
    // ... use sub
    sub = (sub - mask) & mask;
} while (sub);
```

**3. The magic hash.** We want a perfect hash from "blockers on the mask" to "attack set". The trick is to find a 64-bit number `magic` such that

```text
index = ((occupancy & mask) * magic) >> (64 - n)
```

maps every subset to a slot in a table of size 2<sup>n</sup>, and any two subsets that land in the same slot have the *same* attack set. Collisions between subsets with identical attacks are harmless ("constructive" collisions).

**4. Finding magics** is a random search: try sparse random numbers (the AND of three random numbers, so few bits are set) until one works. It takes milliseconds per square, so you can even do it at startup, like minichess:

```cpp
void find_magic(int sq, Magic& m, const int dirs[4][2]) {
    m.mask  = slider_mask(sq, dirs);
    int n   = popcount(m.mask);
    m.shift = 64 - n;
    // enumerate subsets and their true attacks (ray walking)
    std::vector<U64> occs(1 << n), atts(1 << n);
    U64 sub = 0;
    for (int i = 0; i < (1 << n); i++) {
        occs[i] = sub;
        atts[i] = slider_attacks_slow(sq, sub, dirs);
        sub = (sub - m.mask) & m.mask;
    }
    while (true) {
        U64 magic = rng() & rng() & rng();
        if (popcount((m.mask * magic) & 0xFF00000000000000ULL) < 6) continue;  // quick reject
        std::vector<U64> table(1 << n, 0);
        std::vector<bool> used(1 << n, false);
        bool ok = true;
        for (int i = 0; i < (1 << n) && ok; i++) {
            int idx = int((occs[i] * magic) >> m.shift);
            if (!used[idx]) { used[idx] = true; table[idx] = atts[i]; }
            else if (table[idx] != atts[i]) ok = false;   // destructive collision
        }
        if (ok) { m.magic = magic; m.table = table; return; }
    }
}
```

(Appendix E's version reuses buffers with an "epoch" counter instead of reallocating, but it's the same algorithm.)

**5. Lookup in search:**

```cpp
U64 rook_attacks(int sq, U64 occ) {
    const Magic& m = rook_magics[sq];
    return m.table[((occ & m.mask) * m.magic) >> m.shift];
}
U64 queen_attacks(int sq, U64 occ) { return rook_attacks(sq, occ) | bishop_attacks(sq, occ); }
```

**Table sizes** with these "plain" magics: summed over all squares, rooks need **102,400** entries (800 KB) and bishops **5,248** (41 KB). That's fine on a Mac. Later you can hard-code known magics instead of searching, or use "fancy" magics with one shared table, but neither matters for strength.

**Test it:** for 1,000 random occupancies on random squares, magic lookup must equal ray walking. Keep that test in your suite.

## Attacks *to* a square

Two functions sit at the heart of legality, SEE (chapter 11) and king safety:

```cpp
bool attacked(const Position& p, int sq, int by) {     // is sq attacked by colour `by`?
    U64 occ = p.occ[WHITE] | p.occ[BLACK];
    return (pawn_attacks[by ^ 1][sq] & p.pieces[by][PAWN])
        || (knight_attacks[sq]       & p.pieces[by][KNIGHT])
        || (king_attacks[sq]         & p.pieces[by][KING])
        || (bishop_attacks(sq, occ)  & (p.pieces[by][BISHOP] | p.pieces[by][QUEEN]))
        || (rook_attacks(sq, occ)    & (p.pieces[by][ROOK]   | p.pieces[by][QUEEN]));
}

U64 attackers_to(const Position& p, int sq, U64 occ) {  // all attackers, both colours
    return (pawn_attacks[BLACK][sq] & p.pieces[WHITE][PAWN])
         | (pawn_attacks[WHITE][sq] & p.pieces[BLACK][PAWN])
         | (knight_attacks[sq] & (p.pieces[WHITE][KNIGHT] | p.pieces[BLACK][KNIGHT]))
         | (king_attacks[sq]   & (p.pieces[WHITE][KING]   | p.pieces[BLACK][KING]))
         | (bishop_attacks(sq, occ) & (bishops_and_queens_of_both_colours))
         | (rook_attacks(sq, occ)   & (rooks_and_queens_of_both_colours));
}
```

`attackers_to` takes `occ` as a parameter on purpose: SEE removes pieces from `occ` one at a time to reveal **x-ray** attackers behind them.

## Checkers and pins (for a faster legal generator)

When you later move to fully legal generation (chapter 6), you'll compute these once per node:

- **Checkers:** `attackers_to(king_sq) & enemy pieces`.
- **Pinned pieces:** for each enemy slider that *would* attack your king on an empty board (`rook_attacks(king, 0)`, `bishop_attacks(king, 0)`), look at the squares strictly between the slider and the king (a precomputed `between[64][64]` table). If exactly one piece is there and it's yours, it's pinned, and it may only move along `line[king][slider]`.

`between[a][b]` (squares strictly between a and b, or 0 if not aligned) and `line[a][b]` (the full line through a and b) are worth precomputing for both pins and blocking checks.

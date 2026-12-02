# Board representation and bit tricks

## Bitboards

A **bitboard** is a 64-bit integer where bit *n* stands for square *n*. With a1 = 0 and h8 = 63, the starting position's white pawns are:

```text
0x000000000000FF00   (bits 8..15 = a2..h2)
```

An engine keeps **twelve** bitboards (one per piece type and colour), usually also two colour occupancy boards. Many questions become one or two instructions:

| Question | Bitboard expression |
|---|---|
| All occupied squares | `occ[WHITE] \| occ[BLACK]` |
| Empty squares | `~all` |
| Is square s occupied? | `all & (1ULL << s)` |
| White pawns on the 7th rank | `pieces[WHITE][PAWN] & RANK_7` |
| Squares a knight on s attacks that aren't ours | `knight_attacks[s] & ~occ[us]` |
| Number of black pawns | `popcount(pieces[BLACK][PAWN])` |

Most engines also keep a **mailbox**, `board[64]`, which answers "what's on this square?" in one lookup. It's needed for captures and evaluation. The bitboards and the mailbox must always agree, so check that in debug builds.

## Constants you'll use constantly

```cpp
using U64 = uint64_t;
constexpr U64 FILE_A = 0x0101010101010101ULL;
constexpr U64 FILE_H = FILE_A << 7;
constexpr U64 RANK_1 = 0xFFULL;
constexpr U64 RANK_8 = RANK_1 << 56;
constexpr U64 file_bb(int f) { return FILE_A << f; }
constexpr U64 rank_bb(int r) { return RANK_1 << (8 * r); }
```

## The essential operations

```cpp
#include <bit>
inline int popcount(U64 b) { return std::popcount(b); }       // number of set bits
inline int lsb(U64 b)      { return std::countr_zero(b); }    // index of lowest set bit (b != 0!)
inline int msb(U64 b)      { return 63 - std::countl_zero(b); }
inline int pop_lsb(U64& b) { int s = lsb(b); b &= b - 1; return s; }  // take lowest bit off
```

`b & (b - 1)` clears the lowest set bit, and `b & -b` isolates it. On Apple Silicon, `std::popcount` compiles to a short NEON sequence and `countr_zero` to `rbit` + `clz`. Both are fast.

**Iterating over pieces** is the idiom you'll write a hundred times:

```cpp
U64 knights = pos.pieces[us][KNIGHT];
while (knights) {
    int from = pop_lsb(knights);
    // ... generate moves for the knight on `from`
}
```

**Never call `lsb(0)`.** `countr_zero(0)` returns 64, and indexing a table with 64 is an out-of-bounds read. The sanitizer build catches it.

## Shifting and wrap-around

Moving every bit "one square north" is `b << 8`, and south is `b >> 8`. East and west need masks, because shifting by 1 wraps from the h-file into the next rank's a-file:

```cpp
U64 north(U64 b) { return b << 8; }
U64 south(U64 b) { return b >> 8; }
U64 east(U64 b)  { return (b << 1) & ~FILE_A; }   // whatever wrapped onto the A-file is bogus
U64 west(U64 b)  { return (b >> 1) & ~FILE_H; }
```

The same idea builds the pawn attack tables:

```cpp
pawn_attacks[WHITE][sq] = ((b << 7) & ~FILE_H) | ((b << 9) & ~FILE_A);
pawn_attacks[BLACK][sq] = ((b >> 7) & ~FILE_A) | ((b >> 9) & ~FILE_H);
```

Shifting a `U64` by 64 or more is **undefined behaviour** in C++, not zero. Guard computed shifts.

**A useful symmetry:** "is square s attacked by a pawn of colour c?" is the same as "would a pawn of colour !c on s attack a c-pawn?". So: `pawn_attacks[!c][s] & pieces[c][PAWN]`. The same trick works for every piece type, and it's how `attacked()` in minichess works.

## Flipping the board

Mirroring a square vertically (a1 to a8) is `sq ^ 56`, and for a whole bitboard `std::byteswap(b)` (C++23) or `__builtin_bswap64(b)`. You'll use this for evaluation symmetry tests (chapter 15) and for NNUE's "black's perspective" (chapter 16).

## The Position struct

The minimum state that defines a chess position:

```cpp
struct Position {
    U64 pieces[2][6];    // [color][piece type]
    U64 occ[2];          // all white / all black pieces
    int board[64];       // piece code or NO_PIECE
    int side;            // side to move
    int castling;        // 4 bits: WK WQ BK BQ
    int ep;              // en passant square, or -1
    int halfmove;        // fifty-move counter
    int fullmove;
    U64 key;             // Zobrist hash (chapter 6)
};
```

Later you'll add incremental state: material counts, the game phase, pawn hash keys, and NNUE accumulators (chapter 16).

## Copy-make or make/unmake?

There are two ways to apply moves in search:

- **Copy-make:** `next = pos; apply(next, move);`. There's no undo: you just drop `next`. It's simple and almost impossible to get wrong. The struct above is about 200 bytes, so copying costs little. minichess does this.
- **Make/unmake:** apply the move in place and store what's needed to undo it (captured piece, old castling rights, old en passant square, old halfmove clock, old key) on a stack. It's faster with large incremental state, like NNUE accumulators.

Patricia uses copy-make for the position and a separate accumulator stack. **Start with copy-make.** Switch later only if profiling says so: correctness first.

## Move encoding

Pack a move into 16 bits: 6 bits from-square, 6 bits to-square, 4 bits of flags. The common flag scheme (used by minichess, and on the Chess Programming Wiki):

| Flag | Meaning |
|---|---|
| 0 | quiet move |
| 1 | double pawn push |
| 2 / 3 | kingside / queenside castle |
| 4 | capture |
| 5 | en passant capture |
| 8 to 11 | promotion to N, B, R, Q |
| 12 to 15 | capture + promotion to N, B, R, Q |

With this layout, `flag & 4` means "is a capture" and `flag & 8` means "is a promotion". A 16-bit move fits easily in transposition table entries and move lists. Move 0 (a1a1) can double as "no move".

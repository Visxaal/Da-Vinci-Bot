# Move generation, making moves, and hashing

## Pseudo-legal generation, then filtering

The simplest correct design, and the one minichess uses:

1. Generate **pseudo-legal** moves: every move that follows the piece rules, ignoring whether it leaves your king in check. For castling, check the extra conditions during generation: empty squares, and the king's squares not attacked.
2. In search, **make** each move and reject it if your own king is attacked afterwards.

This needs no pin logic, handles the en passant rank discovery automatically, and is easy to verify. The cost is making and testing moves that turn out illegal, which is a few percent of nodes. Many strong engines keep exactly this design.

**The faster alternative**, a fully legal generator, computes checkers and pins first:

- **Double check:** only king moves.
- **Single check:** king moves, captures of the checker, and blocks on `between[king][checker]`.
- **Pinned pieces** move only along their pin line.
- **King moves** are tested against attacks computed *with the king removed* from the occupancy, or a king stepping back along a checking rook's line would look safe.
- **En passant** still needs the explicit make-and-test (or a special rank check).

It's faster, but it's where subtle bugs live. Do it later behind a perft regression test, or never: search improvements are worth far more Elo.

## Generating moves per piece

```cpp
void generate_moves(const Position& p, MoveList& list) {
    int us = p.side, them = us ^ 1;
    U64 own = p.occ[us], enemy = p.occ[them], occ = own | enemy;

    // Pawns: single and double pushes, captures, promotions, en passant
    // (see Appendix E for the full loop; or do it set-wise with shifted bitboards)

    // Pieces: attacks & ~own, flag captures
    for (int pt = KNIGHT; pt <= KING; pt++) {
        U64 bb = p.pieces[us][pt];
        while (bb) {
            int from = pop_lsb(bb);
            U64 targets = attacks_of(pt, from, occ) & ~own;
            while (targets) {
                int to = pop_lsb(targets);
                list.add(make_move(from, to, (enemy >> to) & 1 ? CAPTURE : QUIET));
            }
        }
    }
    // Castling: rights, empty squares between, king squares not attacked
}
```

**Set-wise pawn generation** is faster and elegant. Compute all single pushes at once with `north(pawns) & empty`, double pushes from those that landed on rank 3 with `north(single & RANK_3) & empty`, and captures with `north_east(pawns) & enemy`. Then iterate the *targets* and recover the from-square by subtracting the shift. Promotions are the targets on the last rank.

Later, generate in **stages** (chapter 11): first the transposition-table move, then captures, then quiet moves only if no cutoff happened. That saves generating and sorting quiet moves at nodes that are cut off early.

## Making a move (copy-make)

The order of operations matters. This is minichess's `make_move`, in prose:

1. Copy the position.
2. Remove the old en passant square from the hash, and clear it.
3. Remove the old castling rights from the hash.
4. If it's a capture, remove the captured piece. For en passant, it's on `to - 8` (White) or `to + 8` (Black).
5. Move the piece. For a promotion, put the promoted piece on `to` instead of the pawn.
6. If castling, move the rook too: kingside h-file to f-file, queenside a-file to d-file.
7. Update castling rights: `rights &= castle_mask[from] & castle_mask[to]`. Add the new rights to the hash.
8. Halfmove clock: reset to 0 on a pawn move or capture, else add 1. Fullmove: add 1 after Black moves.
9. Flip the side to move, and the side key in the hash.
10. For a double push, set the en passant square **only if an enemy pawn can actually capture there**, and add its file to the hash.
11. Legality: return false if the mover's king is now attacked.

**Make/unmake version:** keep a stack of `{captured piece, castling, ep, halfmove, key}` records, apply the same steps in place, and undo them in reverse. Write it to pass the same perft tests, and assert in debug builds that after unmake the position is bit-for-bit identical to before.

## Zobrist hashing

The transposition table and repetition detection need a 64-bit key that identifies a position. Zobrist hashing assigns a random 64-bit number to each feature, and the key is the XOR of the features present:

- `piece[12][64]`: a piece of a given kind on a given square.
- `castle[16]`: one per castling-rights combination (or 4, one per right, XORed together).
- `ep_file[8]`: the file of a usable en passant square.
- `side`: XORed in when Black is to move.

Because XOR is its own inverse, updating is incremental. A quiet knight move is `key ^= piece[N][from] ^ piece[N][to] ^ side`.

**Rules that avoid real bugs:**

- **Only hash the en passant square when a capture is possible.** Otherwise the same position after 1.e4 and after a transposition without the double push hashes differently, and repetitions and TT hits are missed. minichess's `set_ep_if_capturable` does this.
- Use a **fixed-seed** generator (xorshift or splitmix64), so runs are reproducible and bugs can be replayed.
- **Verify incrementally updated keys** against a from-scratch computation in debug builds. Appendix E does this in every perft node.
- 64-bit keys collide rarely, but they do collide: about once in many billions of TT probes. Always check that the TT move is pseudo-legal before playing it (chapter 10).

## Repetition detection

Keep a stack of the keys from the start of the game (from the `position ... moves` list) through the current search path. A position repeats if its key appears earlier with the same side to move: compare every second entry, and only as far back as the halfmove clock allows. Irreversible moves can't be undone, so nothing before them can repeat:

```cpp
bool is_repetition(const Position& p) {
    int n = (int)history.size();            // history.back() == p.key
    for (int i = n - 3; i >= 0 && i >= n - 1 - p.halfmove; i -= 2)
        if (history[i] == p.key) return true;
    return false;
}
```

Include the game history from the UCI `position` command, not just the search path. Otherwise the engine walks into threefold repetitions in won positions, or misses a perpetual check.

## Move lists

A fixed array of 256 moves is enough: the maximum number of legal moves in any position is 218. Store a score alongside each move for ordering (chapter 11). Avoid `std::vector` in the hot path: no heap allocation inside search.

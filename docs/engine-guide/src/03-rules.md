# The rules, as a programmer needs them

You know how to play chess. A move generator needs the rules *exactly*, including the corners that rarely come up over the board. Every item here has caught real engines out.

## Moves of each piece

- **Knight:** up to 8 L-shaped jumps, ignoring anything in between.
- **Bishop, rook, queen:** slide along diagonals, files and ranks, or both, until blocked. A blocker that's an enemy piece can be captured. One of your own can't.
- **King:** one square in any direction, plus castling.
- **Pawn:**
  - Moves one square forward onto an *empty* square, or two from its starting rank (rank 2 for White, rank 7 for Black) if *both* squares are empty.
  - Captures one square diagonally forward. It can never capture straight ahead.
  - Promotes on reaching the last rank, to a queen, rook, bishop or knight. All four are separate moves, and underpromotions matter (a knight promotion can give check, avoid stalemate, or fork).
  - **En passant:** see below.

## Legality: the king may never be left in check

A move is legal only if, after it, **your own king is not attacked**. That rule covers:

- moving a **pinned** piece off the pin line;
- the king stepping onto an attacked square (including squares "behind" itself along a slider's line: a king in check from a rook can't retreat along the rook's file);
- failing to answer a check (when in check you must capture the checker, block, or move the king; in double check only a king move helps);
- **en passant discovered checks** (below).

"Pseudo-legal" means a move that follows the piece's movement rules but may leave your king in check. Most engines generate pseudo-legal moves and filter them (chapter 6).

## Castling, all conditions

Castling is a king move of two squares towards a rook, with the rook jumping to the square the king crossed. It's legal only if **all** of these hold:

1. The king and that rook **have never moved** in this game. Engines track this as four *castling rights* (White kingside and queenside, Black kingside and queenside).
2. **Every square between** the king and the rook is empty. For White queenside, that's b1, c1 *and* d1: b1 must be empty even though the king never touches it.
3. The king is **not in check**.
4. The king doesn't **pass through** an attacked square (f1, or d1 for queenside).
5. The king doesn't **land on** an attacked square (g1 or c1). The rook's squares may be attacked, and b1 may be attacked.

Rights are lost:

- **Both** rights for that side when the king moves (including castling).
- **One right** when that rook moves.
- **One right when that rook is captured on its home square.** This is the most common castling bug. If a black bishop takes the rook on h1, White loses kingside castling. Otherwise a new rook arriving on h1 later could "castle".

A table of 64 masks updates the rights cheaply. After any move: `rights &= mask[from] & mask[to]`, where `mask[e1] = clear both White rights`, `mask[h1] = clear White kingside`, and so on, and every other square keeps all rights (Appendix E, `castle_mask`).

**UCI notation for castling** is the king's move: `e1g1`, `e1c1`, `e8g8`, `e8c8`. In Chess960 the convention is king-takes-rook (`e1h1`), so don't support 960 until you need it.

## En passant, all conditions

If a pawn advances two squares and lands beside an enemy pawn, that enemy pawn may capture it "in passing" **on the very next move only**, moving to the square the first pawn skipped. The captured pawn is removed from a *different* square than the one the capturing pawn lands on, which is unique in chess.

Traps:

- **The en passant square expires** after one move, whether or not the capture is played.
- **The discovered check along the rank.** In `8/8/8/K2pP2r/8/8/8/7k w - d6`, exd6 is *illegal*. Removing *both* pawns from the fifth rank opens the rook's line onto the white king. Pin detection that only looks at the capturing piece misses this, which is why "make the move and test whether the king is attacked" is the safest legality check.
- The en passant capture can also be the **only way out of check** (capturing the checking pawn), or it can **block** a check by landing on the d6 square.
- **FEN conventions differ.** Some programs write the en passant square after *every* double push, others only if a capture is actually possible. Your hashing must treat both the same (chapter 6).

## Promotion

A pawn reaching the last rank *must* promote. Generate all four pieces. Order queen first, since it's almost always best and good ordering speeds up search. A promotion that also captures is a capture *and* a promotion: give it both flags.

UCI writes the promotion piece in lowercase as a fifth character: `e7e8q`, `b2a1n`.

## Game end

- **Checkmate:** no legal moves and in check. The side to move loses.
- **Stalemate:** no legal moves and *not* in check. Draw.
- **Fifty-move rule:** 100 half-moves (50 per side) without a pawn move or capture. Technically it's a draw by claim, and engines treat it as a draw. If the 100th half-move *delivers checkmate*, mate wins. So check for mate before applying the 50-move draw at that exact node.
- **Threefold repetition:** the same position (same side to move, same castling rights, same en passant possibility) three times. In search, engines usually score the **first** repetition within the search tree as a draw. It's simpler and avoids wasting time. Only count positions since the last irreversible move: pawn move, capture, or loss of castling rights. The halfmove clock tells you how far back to look.
- **Insufficient material:** K v K, K+B v K, K+N v K, and K+B v K+B with same-coloured bishops. Draw. Engines often just evaluate these as 0, or let search find it.

## FEN (Forsyth-Edwards Notation)

Six space-separated fields, for example the starting position:

```text
rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1
```

1. **Piece placement**, rank 8 first, down to rank 1, with ranks separated by `/`. Uppercase is White, lowercase is Black. A digit means that many empty squares.
2. **Side to move:** `w` or `b`.
3. **Castling rights:** any of `KQkq`, or `-` for none.
4. **En passant target square:** for example `e3`, or `-`.
5. **Halfmove clock**, for the fifty-move rule.
6. **Fullmove number:** starts at 1 and increases after Black's move.

Be lenient when parsing. Some GUIs omit the last two fields, so default them to 0 and 1. Be strict in what you produce.

## UCI move notation summary

| Move | UCI |
|---|---|
| Normal move or capture | `g1f3`, `e4d5` |
| Castling | `e1g1`, `e1c1`, `e8g8`, `e8c8` |
| Promotion | `e7e8q`, `a2a1n` |
| En passant | `e5d6` (just from-to; the captured pawn is implied) |
| Null move (only in GUIs, never send it) | `0000` |

UCI never uses SAN (`Nf3`, `O-O`). You'll only need SAN for reading PGN files, and python-chess can convert for you there.

# Perft: proving the move generator correct

## What perft is

`perft(depth)` counts the leaf nodes of the legal move tree to a fixed depth:

```cpp
U64 perft(const Position& p, int depth) {
    MoveList list;
    generate_moves(p, list);
    U64 nodes = 0;
    Position next;
    for (int i = 0; i < list.count; i++) {
        if (!make_move(p, list.moves[i], next)) continue;   // illegal: skip
        nodes += depth == 1 ? 1 : perft(next, depth - 1);
    }
    return nodes;
}
```

The counts for standard positions are known exactly (Appendix A). If yours match to depth 5 or 6 on all of them, your move generator is correct with near certainty. The test positions are chosen to exercise castling through attacked squares, en passant pins, promotions with captures, and checks from every piece.

## Divide: finding the bug

When a count is wrong, **divide** prints the count *per root move*:

```text
$ ./minichess perft "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1" 2
a2a3: 44
a2a4: 44
b2b3: 42
g2g3: 42
...
Nodes searched: 2039
```

Compare with a trusted reference. Find the root move whose count differs, make it, and run divide one depth shallower from the resulting position. Repeat until you find a position where a single move is missing or extra. That's your bug, usually a few lines to fix.

**Your offline references:**

1. **Patricia**: `printf "position fen <FEN>\nperft 4\n" | engines/patricia` prints per-move counts and the total.
2. **minichess** (Appendix E): `./minichess perft "<FEN>" <depth>`.
3. **python-chess**, a completely independent implementation, in your `.venv`:

```python
import chess

def perft(b, d):
    if d == 0:
        return 1
    n = 0
    for m in b.legal_moves:
        b.push(m); n += perft(b, d - 1); b.pop()
    return n

def divide(fen, d):
    b = chess.Board(fen)
    for m in b.legal_moves:
        b.push(m); print(m.uci(), perft(b, d - 1)); b.pop()

divide("<FEN>", 3)
```

python-chess is slow (thousands of nodes per second), but it's fine for depths 1 to 3, which is all divide needs once you've narrowed things down.

## An automated perft suite

Put Appendix A in a text file:

```text
r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1;3;97862
```

Add a `perft-suite` command that runs every line and reports pass or fail. Run it:

- after any change to move generation, make/unmake, hashing or the board;
- in both debug (sanitizers on, hash checks on) and release builds;
- with the deep counts before you start the search work, and the quick depths (up to about 1 million nodes) on every build.

## Speed

minichess, with copy-make and make-then-test legality, does about **33 million perft nodes per second** on one core of the cloud machine this guide was tested on (start position, depth 6: 119,060,324 nodes in 3.6 s). A legal generator with **bulk counting** (at depth 1, return the move count without making the moves) is usually 3 to 10 times faster. Perft speed is a fun benchmark, but it's not strength: search speed depends far more on evaluation and memory access. Don't over-optimise movegen.

## Common perft bugs, by symptom

| Symptom | Usual cause |
|---|---|
| Start position fine, Kiwipete wrong at depth 2+ | Castling through or out of check, or a missing castle |
| Position 3 wrong | En passant pins (the rank discovery), or ep allowed after it expired |
| Position 4 and its mirror differ | A colour asymmetry: hard-coded white offsets, wrong pawn direction, wrong ep capture square |
| Position 5 wrong at depth 1 or 2 | Promotion bugs: missing underpromotions, capture-promotions not flagged as captures |
| Totals right but hash checks fail | Forgot to XOR out the old ep or castling key, or added ep when no capture was possible |
| Counts drift only at depth 5+ | Castling rights not removed when a rook is captured on its home square |

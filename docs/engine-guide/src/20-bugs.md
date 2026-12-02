# The bugs everyone writes

A checklist to go through when something is off. Every item has bitten real engines, many of them strong ones.

## Board and move generation

- Castling rights not removed when a **rook is captured** on a1, h1, a8 or h8.
- Castling allowed **through** check or **out of** check, or with a piece on b1/b8 (queenside).
- En passant allowed one move too late, or not hashed consistently (chapter 6).
- En passant leaving the king exposed along the **rank** (chapter 3).
- Promotion captures flagged as quiet, or underpromotions missing.
- `lsb(0)`, or shifting a 64-bit value by 64 (undefined behaviour).
- Bitboards stored in `int` or `unsigned` instead of `uint64_t`, or `1 << sq` instead of `1ULL << sq`. This compiles and silently breaks squares 32 to 63.
- **Colour asymmetry:** code that works for White but not Black. The mirrored perft position (Appendix A, positions 4 and 4m) and the eval symmetry test catch it.

## Search

- **Mate scores in the TT** not adjusted by ply (chapter 10).
- Returning a garbage score after `stop`, and the root using it.
- **PV reported from a TT cutoff**, which leaves the PV truncated or stale.
- Null move made while **in check**, or twice in a row, or in pawn-only endgames (zugzwang).
- Repetition detection that ignores the **game history** before the root, so the engine plays into threefold in a winning position.
- Repetition detection that compares positions with **different sides to move** (compare every second entry only).
- Pruning in **PV nodes** or when **in check** by accident.
- Pruning all moves when the best score so far is a mated score.
- `alpha`/`beta` swapped or not negated in a recursive call. A typo-level bug that makes the engine merely "weak", not obviously broken.
- Integer overflow from `-INF` when `INF` is `INT_MAX`: negating `INT_MIN` is undefined. Use `INF = 32000`.

## Evaluation

- Score from **White's** point of view where the search expects the **side to move's**, or the other way round. The engine plays the worst moves for itself, which is obvious once you see it.
- Piece-square tables indexed with `sq` for both colours instead of `sq ^ 56` for Black.
- NNUE accumulator not updated for **castling's rook move**, **en passant's** captured pawn, or **promotions** (the pawn leaves, a queen arrives).
- NNUE perspective index forgetting to flip the colour, or the square.

## UCI and protocol

- Output not flushed, so the GUI waits forever.
- `bestmove` sent twice (once on timeout, again on `stop`), or never sent after `go infinite` + `stop`.
- Reading `position ... moves` but not resetting the history stack.
- Parsing `setoption` names with spaces wrongly (`Move Overhead`, `Clear Hash`).
- Handling `isready` only after the search finishes, so DaVinci or the GUI times out.
- Printing aspiration-window fail-high or fail-low scores as exact (DaVinci trusts them).

## Testing

- Comparing versions with too few games ("it won 7 out of 10!").
- Testing with different hash sizes, thread counts or time controls for the two engines.
- Running more concurrent games than physical cores.
- Not using paired openings (`-games 2`), so the openings dominate the result.

## How to debug "it plays badly but never crashes"

1. **Bench determinism:** same node count on every run? If not, uninitialised memory. Run the sanitizer build.
2. **Symmetry:** eval(position) == eval(mirrored position)? Search score too, at a fixed depth?
3. **Mate tests:** does it find mate in 1, 2 and 3 instantly, and announce the right `mate N`?
4. **Tactics:** give it simple tactics (hanging pieces, forks). If it misses them at depth 8, ordering or pruning is broken.
5. **Disable features one at a time** (null move, LMR, futility, TT cutoffs) and see which one changes the bad behaviour.
6. **Compare with Patricia's analysis** of the same position.

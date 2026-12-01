# DaVinci Bot Milestones 1–2: PGN Loader and Move Features — Implementation Plan

> **For agentic workers:** This plan is executed by a human. Caleb writes all product code. Claude writes the tests and fixtures before each task, explains concepts, and reviews on request. Claude does not write product code. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn my exported PGN into a clean `data/games.jsonl`, and build `style/features.py`, the move-feature function shared by training and the engine.

**Architecture:** Two small modules of pure functions. `data/load_pgn.py` filters and normalizes games, with a command-line entry point. `style/features.py` maps `(board, move)` to a sorted list of active feature indices, built from four group functions plus a combining function.

**Tech Stack:** Python 3.11+, `chess` (python-chess) 1.11+, `pytest`. numpy is not needed until milestone 3.

**Status (2026-12-01):** Milestones 1 and 2 are done on branch `claude`. At Caleb's request, Claude wrote the product code for these two milestones. 110 tests pass. Real export: 1,601 games kept, 55,811 positions. Speed check: `features()` handles about 42,600 moves/s (1,623,315 moves in 38 s on the cloud machine), so milestone 3 doesn't need to cache features to disk. Still to do on the Mac: Task 0 steps 2 and 3, and rerunning the Task 3 acceptance check.

**Spec:** `DESIGN.md` (sections 2.2, 4, 5 "Features", 10.1, 13)

## Global Constraints

- Python 3.11 or newer, in a virtual environment (`.venv/`, gitignored).
- Tests never use the network or my real games. Fixtures live in `tests/fixtures/`.
- `data/raw/` and `data/games.jsonl` are gitignored.
- My usernames are `TheMetAndModern` and `vou6`, compared exactly and case-insensitively.
- Keep only `Event` values `"Rated Blitz Game"` and `"Rated Rapid Game"`, unless bullet is switched on.
- The feature vector size is exactly 815 (`NUM_FEATURES = 815`). Index 811 is never set.
- All features are from the mover's point of view. For Black, flip ranks (square index = `rank * 8 + file` after flipping).
- Piece order P=0, N=1, B=2, R=3, Q=4, K=5. Values P=1, N=3, B=3, R=5, Q=9, K=0.
- "Attacked" and "defended" mean direct attackers only (python-chess `is_attacked_by`, which ignores pins).
- `features()` must not change the board passed in.

## Review Focus

Inputs and failures the design implies but doesn't spell out. Each one has a test in the task named in brackets.

1. A game whose PGN has an illegal or garbled move: skip just that game with reason `parse_error` and keep loading the rest. [Task 3: `test_load_skips_broken_game`]
2. Username edge cases. `THEMETANDMODERN` in any case is me, but an opponent called `vou66` is not. [Task 2: `test_my_color_case_insensitive`, `test_substring_name_not_me`]
3. An unfinished game with result `*`: skip it with reason `no_result`. [Task 2: `test_skip_unfinished`]
4. Castling written as king-takes-rook (`e1h1`), which python-chess also accepts as castling: it must give exactly the same features as `e1g1`. [Task 4: `test_castle_rook_square_form_same_as_king_form`]
5. `features()` pushes and pops moves internally, and a missed `pop` would silently corrupt training. The board's FEN must be unchanged after the call. [Task 7: `test_features_do_not_mutate_board`]

## Workflow

- Claude commits tests and fixtures to branch `claude/wonderful-fermat-uz9a6l`. Caleb pulls that branch on his Mac (`git pull origin claude/wonderful-fermat-uz9a6l`), writes code on it, and pushes. For a review, push and tell Claude.
- Run tests from the repo root: `pytest -v`. `pytest.ini` puts the repo root on the import path, so `from data.load_pgn import ...` works.
- Each task has its own test file, so earlier tasks stay green while you work on later ones. The "failing" run before implementing fails with `ImportError`. That's expected.
- python-chess logs a warning like `illegal san: 'Ke3' ...` while reading the deliberately broken fixture game. That's expected too.

## File Structure

| File | Owner | Responsibility |
|---|---|---|
| `.gitignore`, `requirements.txt`, `pytest.ini`, `data/__init__.py`, `style/__init__.py` | Claude (Task 0) | Project skeleton |
| `data/load_pgn.py` | Caleb | Event parsing, per-game normalization, file loading, CLI |
| `style/features.py` | Caleb | Feature constants, helpers, four group functions, `features()` |
| `tests/fixtures/sample_games.pgn` | Claude | About 12 hand-made games covering every keep and skip rule |
| `tests/test_parse_event.py`, `tests/test_normalize_game.py`, `tests/test_load_games.py` (Milestone 1), `tests/test_features.py` (Milestone 2) | Claude | Tests |

---

## Milestone 1: PGN loader

**Concepts to refresh (Claude explains at the start):** reading games in a loop with `chess.pgn.read_game(f)` until it returns `None`; `game.headers`; `game.errors`, a list that python-chess fills instead of raising when a move is bad; `game.mainline_moves()`; and getting SAN with `board.san(move)` *before* `board.push(move)`. Open the file with `encoding="utf-8-sig"` so a byte-order mark doesn't break the first header. JSONL means one `json.dumps(record)` per line.

### Task 0: Skeleton (Claude)

**Files:** Create `.gitignore` (`.venv/`, `__pycache__/`, `data/raw/`, `data/games.jsonl`, `engines/patricia`), `requirements.txt` (`chess>=1.11`, `numpy`, `pytest`), `pytest.ini` (`[pytest]` / `pythonpath = .` / `testpaths = tests`), empty `data/__init__.py` and `style/__init__.py`. Add a "Setup" section to `README.md`.

- [ ] **Step 1:** Claude commits the skeleton.
- [ ] **Step 2 (Caleb, on the Mac):** Set up the environment.

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
pytest -v
```

Expected: `no tests ran`, with exit code 5. That counts as success here.

- [ ] **Step 3 (Caleb):** Copy the export to `data/raw/games.pgn` and check `git status` doesn't list it.

### Task 1: Event parsing

**Files:** Create `data/load_pgn.py`. Tests: `tests/test_parse_event.py`.

**Interfaces:** Produces `parse_event(event: str) -> tuple[bool, str] | None`. It returns `(rated, time_class)` with `time_class` in `{"bullet", "blitz", "rapid", "daily"}`, or `None` for anything else.

- [ ] **Step 1 (Claude): Tests.**

```python
assert parse_event("Rated Blitz Game") == (True, "blitz")
assert parse_event("Unrated Bullet Game") == (False, "bullet")
assert parse_event("Rated Daily Game") == (True, "daily")
assert parse_event("rated rapid game") == (True, "rapid")   # case-insensitive
assert parse_event("Live Chess") is None
assert parse_event("") is None
```

- [ ] **Step 2:** `pytest tests/test_parse_event.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3 (Caleb):** Implement `parse_event`.
- [ ] **Step 4:** Run again. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: parse Event header`.

### Task 2: Normalize one game

**Files:** Modify `data/load_pgn.py`. Tests: `tests/test_normalize_game.py`. Claude builds each test game in code with `chess.pgn.read_game(io.StringIO(...))`.

**Interfaces:**
- `MY_NAMES = {"themetandmodern", "vou6"}`
- `class SkipGame(Exception)`: its `str()` is the reason. The reasons are exactly `parse_error`, `not_rated`, `bad_event`, `excluded_time_class`, `custom_start`, `variant`, `not_me`, `no_result`.
- `normalize_game(game: chess.pgn.Game, my_names: set[str] = MY_NAMES, include_bullet: bool = False) -> dict`. It raises `SkipGame` and checks in this order: `parse_error` (if `game.errors`), event (`bad_event` if `parse_event` gives `None`, `not_rated`, then `excluded_time_class` for daily always and bullet unless `include_bullet`), `custom_start` (if `FEN` or `SetUp` header), `variant` (if `Variant` header present and not `Standard`), `not_me`, `no_result`.
- Returned record:

```python
{"src": "chesscom" | "lichess",       # from Site: "Chess.com" / "Lichess"
 "time_class": "blitz" | "rapid" | "bullet",
 "my_color": "white" | "black",
 "result": "W" | "D" | "L",           # from my point of view
 "termination": str,                  # Termination header, verbatim
 "date": "YYYY-MM-DDTHH:MM:SSZ",      # from UTCDate "2026.12.01" + UTCTime "18:17:42"
 "link": str,                         # GameLink header
 "san_moves": [str, ...]}
```

- [ ] **Step 1 (Claude): Tests.**
  - `test_rated_blitz_white_win`: Chess.com, `TheMetAndModern` as White, `1-0`, moves `e4 e5 Nf3`. The record equals the full expected dict, with `result == "W"`, `san_moves == ["e4", "e5", "Nf3"]`, `date == "2017-09-14T08:22:10Z"`.
  - `test_lichess_black_loss`: `vou6` as Black, `1-0`. Expect `src == "lichess"`, `my_color == "black"`, `result == "L"`.
  - `test_draw`: `1/2-1/2` gives `"D"`.
  - `test_my_color_case_insensitive`: White `THEMETANDMODERN` gives `my_color == "white"`.
  - `test_substring_name_not_me`: White `vou66`, Black `someone` raises `SkipGame("not_me")`.
  - `test_skip_reasons`: one parametrized test for each reason except `parse_error`: `Unrated Blitz Game`, `Live Chess`, `Rated Bullet Game`, `Rated Daily Game`, a `FEN` header, `Variant "Chess960"`, neither name, and `Result "*"`. Each must raise `SkipGame` with `str(e)` equal to the expected reason.
  - `test_skip_unfinished`: `Result "*"` raises `no_result`.
  - `test_include_bullet`: `Rated Bullet Game` with `include_bullet=True` returns a record with `time_class == "bullet"`.
  - `test_zero_move_game_kept`: a game with no moves returns a record with `san_moves == []`.
- [ ] **Step 2:** `pytest tests/test_normalize_game.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3 (Caleb):** Implement `SkipGame`, `MY_NAMES`, `normalize_game`.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: normalize a single game`.

### Task 3: Load a file and the command line

**Files:** Modify `data/load_pgn.py`. Create `tests/fixtures/sample_games.pgn` (Claude). Tests: `tests/test_load_games.py`.

**Interfaces:**
- `load_games(path: str | Path, include_bullet: bool = False) -> tuple[list[dict], collections.Counter]`. It returns kept records in file order and a counter of skip reasons.
- `main(argv: list[str] | None = None) -> int`. Usage: `python -m data.load_pgn IN.pgn --out OUT.jsonl [--include-bullet]`. It writes JSONL, prints kept counts grouped by `(src, time_class, result)` and the skip counts, and returns 0.

- [ ] **Step 1 (Claude): Fixture and tests.** The fixture has 13 games: 5 that are kept (2 Chess.com blitz, 1 Chess.com rapid, 1 Lichess blitz, 1 Lichess rapid, with a mix of W/D/L) and one for each of the 8 skip reasons, in mixed order. The `parse_error` game contains the illegal move `1. e4 e5 2. Ke3`.
  - `test_load_counts`: 5 records, and `skips` has exactly the 8 reasons, each with count 1.
  - `test_load_skips_broken_game`: the game after the broken one in the file is still loaded.
  - `test_load_preserves_order`: the records' `link` values come out in file order.
  - `test_main_writes_jsonl(tmp_path)`: running `main([fixture, "--out", tmp_path/"g.jsonl"])` returns 0, the file has 5 lines, and each line parses with `json.loads` into a dict with exactly the 8 record keys.
- [ ] **Step 2:** `pytest tests/test_load_games.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3 (Caleb):** Implement `load_games` and `main` with `argparse`, plus an `if __name__ == "__main__": raise SystemExit(main())` guard.
- [ ] **Step 4:** Run the full suite. Expected: PASS.
- [ ] **Step 5 (Caleb): Acceptance on the real export.**

```bash
python -m data.load_pgn data/raw/games.pgn --out data/games.jsonl
```

Expected (computed by Claude from the export on 2026-12-01): **1,601 games kept** and 2,657 skipped, all with reason `not_rated` or `excluded_time_class`.

| Site | Time class | W | D | L |
|---|---|---|---|---|
| Chess.com | blitz | 369 | 41 | 327 |
| Chess.com | rapid | 385 | 46 | 343 |
| Lichess | blitz | 25 | 3 | 19 |
| Lichess | rapid | 20 | 6 | 17 |

Those games hold 55,811 of my positions that have 2 or more legal moves, which is the training-set size for milestone 3.

- [ ] **Step 6:** Commit: `feat: load PGN file to games.jsonl`.

---

## Milestone 2: Move features

**Concepts to refresh (Claude explains at the start):** python-chess squares are ints 0–63 with a1=0 and h8=63. `chess.square_rank` and `chess.square_file` work on those ints. `chess.square_mirror(sq)` flips the rank, which is exactly the Black flip. `chess.square_distance` is Chebyshev distance. `piece.piece_type` runs 1–6, so the piece index is `piece_type - 1`. `board.is_attacked_by(color, sq)`. "After the move" checks use `board.push(move)` / `board.pop()` inside `try/finally`. `board.is_castling`, `board.is_kingside_castling`, `board.is_en_passant`, `board.gives_check`.

All tests use FENs chosen by Claude. Expected index lists are checked by hand and with python-chess queries, never derived from Caleb's code. Tests compare sorted lists, so order inside a group function doesn't matter.

**Interfaces shared by Tasks 4–7, in `style/features.py`:**
- Constants: `NUM_FEATURES = 815`, `FEATURE_VERSION = "f1"`, `PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}`.
- `rel_square(square: int, color: chess.Color) -> int`: the square itself for White, `chess.square_mirror(square)` for Black.
- `dest_square(board: chess.Board, move: chess.Move) -> int`: the king's real destination for castling (g1/c1/g8/c8), otherwise `move.to_square`.
- Each group function has the signature `(board: chess.Board, move: chess.Move) -> list[int]`. The board is the position *before* the move and is never left modified.

### Task 4: Move identity (indices 0–778)

**Interfaces:** Produces `rel_square`, `dest_square`, and `move_identity(board, move)`:
- `piece * 64 + rel(from)` and `384 + piece * 64 + rel(dest)`. `piece` is the *moving* piece, so a pawn even when it promotes.
- Captured piece: `768` if no capture, else `769 + captured_piece_index`. En passant counts as a pawn (769).
- 774 if it gives check, 775 for kingside castling, 776 for queenside castling, 777 for promotion to a queen, 778 for any other promotion.

- [ ] **Step 1 (Claude): Tests.**
  - `test_rel_square`: `rel_square(chess.E2, WHITE) == 12` and `rel_square(chess.E7, BLACK) == 12`.
  - `test_white_pawn_push`: from the start position, `e2e4` gives `[0*64+12, 384+0*64+28, 768]`, i.e. `[12, 412, 768]`.
  - `test_black_mirrors_white`: after `1. e4`, Black's `e7e5` gives the same `[12, 412, 768]`.
  - `test_knight_capture`: a FEN where a white knight takes a black bishop: from, to, `769+2`.
  - `test_en_passant_counts_as_pawn`: contains 769, and the to-index uses the real `to_square`.
  - `test_kingside_castle_white` and `test_queenside_castle_black`: the from-index is king e1 (`5*64+4 = 324`), the to-index uses g1 / c-file after the flip, and 775 / 776 are set.
  - `test_castle_rook_square_form_same_as_king_form`: `move_identity(b, Move.from_uci("e1h1")) == move_identity(b, Move.from_uci("e1g1"))`.
  - `test_promotion_queen_with_capture` and `test_underpromotion_knight`: the moving piece is a pawn (both indices use piece 0), with 777 or 778, plus the capture index.
  - `test_gives_check`: contains 774. A quiet move from the same FEN does not.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3 (Caleb):** Implement the constants, helpers and `move_identity`.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: move identity features`.

### Task 5: Safety features (779–781, 812, 813)

**Interfaces:** Produces `safety(board, move)`:
- 779 if `dest_square` is attacked by the opponent *after* the move.
- 780 if 779 and `dest_square` is not attacked by me after the move.
- 781 if 779 and `value(moved piece, or promoted piece) > value(captured) + 1`. `value(captured)` is 0 for a non-capture. A king is never flagged, since its value is 0.
- 812 if the moving piece's `from_square` is attacked by the opponent *before* the move.
- 813 if it is a capture and the captured piece's square is not attacked by the opponent *before* the move. For en passant that square is the captured pawn's square, not `to_square`.

- [ ] **Step 1 (Claude): Tests.**
  - `test_safe_quiet_move`: `[]`.
  - `test_hanging_queen_move`: a queen moves to a square attacked by a pawn and not defended. Expect `[779, 780, 781]`.
  - `test_defended_offer`: a knight moves to a square attacked by a pawn but defended by my pawn. Expect `[779, 781]` (3 > 0 + 1).
  - `test_even_trade_not_sacrifice`: a knight takes a defended knight. Contains 779. 781 is absent (3 > 3 + 1 is false) and 813 is absent (the knight was defended).
  - `test_pinned_defender_still_counts`: a defender pinned to its king still "defends" (pins are ignored), so 780 is absent.
  - `test_escape`: a knight attacked by a pawn moves away. Contains 812.
  - `test_free_capture`: capture of an undefended rook. Contains 813.
  - `test_en_passant_free_material_uses_captured_square`: the en passant captured pawn is undefended while `to_square` is covered. Contains 813.
  - `test_castling_uses_king_destination`: kingside castling where g1 is safe but h1 is attacked: no 779.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3 (Caleb):** Implement `safety`.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: safety features`.

### Task 6: King proximity and space (782–786, 805–810, 814)

**Interfaces:** Produces `king_and_space(board, move)`:
- Let `d0 = square_distance(from_square, enemy_king)` and `d1 = square_distance(dest_square, enemy_king)`, with `delta = d1 - d0`. Then `delta <= -2` gives 782, `-1` gives 783, `0` gives 784, `+1` gives 785, and `>= +2` gives 786.
- Let `r = rank(rel(dest)) - rank(rel(from))`. Then `r >= 2` gives 805, `1` gives 806, `0` gives 807, `-1` gives 808, and `r <= -2` gives 809. **The ordering is the reverse of the king-distance group.**
- 810 if the moving piece is a pawn and `abs(file(dest) - file(enemy_king)) <= 1`.
- 814 if `d1 <= 2`.

- [ ] **Step 1 (Claude): Tests.**
  - `test_king_distance_buckets`: one parametrized case for each of the 5 buckets.
  - `test_rank_change_buckets`: one parametrized case for each of the 5 buckets, including a Black move, to prove the flip (a Black pawn e7e5 counts as +2, giving 805).
  - `test_pawn_storm`: g-pawn push with the enemy king on g8 gives 810. An a-pawn push does not.
  - `test_near_enemy_king`: a queen lands at distance 2 from the enemy king, giving 814. At distance 3 it is absent.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3 (Caleb):** Implement `king_and_space`.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit: `feat: king proximity and space features`.

### Task 7: Phase feature and `features()`

**Interfaces:**
- `game_phase(board: chess.Board) -> int`: 0 if `board.fullmove_number <= 10`. Otherwise 2 if the non-pawn material of both sides combined (N=3, B=3, R=5, Q=9) is `<= 26`. Otherwise 1.
- `phase_feature(board, move) -> list[int]`: `[787 + game_phase(board) * 6 + moving_piece_index]`.
- `features(board: chess.Board, move: chess.Move) -> list[int]`: the sorted, de-duplicated union of the four group functions. Every index is in `0..814` and never 811.

- [ ] **Step 1 (Claude): Tests.**
  - `test_phase_boundaries`: fullmove 10 gives 0; fullmove 11 with full material (62) gives 1; fullmove 11 with exactly 26 gives 2; fullmove 11 with 27 gives 1; fullmove 5 with 0 material gives 0 (opening wins).
  - `test_phase_feature_index`: a king move in an endgame gives `787 + 12 + 5 = 804`.
  - `test_features_parity`: the design's section 10.1 cases (castling, en passant, promotion, pinned defender, check), each with a hand-checked full feature list.
  - `test_features_sorted_in_range_no_811`: for every legal move in 5 varied FENs, the result is sorted, unique, inside `0..814`, and does not contain 811.
  - `test_features_do_not_mutate_board`: the FEN and `len(board.move_stack)` are unchanged after calling `features` on every legal move.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3 (Caleb):** Implement `game_phase`, `phase_feature`, `features`.
- [ ] **Step 4:** Run the full suite. Expected: PASS.
- [ ] **Step 5 (Caleb): Speed check.** Time `features()` over every legal move at every one of my positions in `data/games.jsonl` (a throwaway script is fine). There are about 55,811 positions, at roughly 35 moves each. Under 5 minutes is fine for now. Report the number. It tells us whether milestone 3 needs to cache features to disk.
- [ ] **Step 6:** Commit: `feat: phase feature and features()`.

---

## Later plans

Each gets its own plan when the previous milestone is done.

- **M3** Dataset and training: `style/build_dataset.py`, `style/train.py`, metrics, and `weights.json` with `FEATURE_VERSION`.
- **M4** Build Patricia on the Mac and pass the smoke test (Caleb).
- **M5** UCI wrapper as a passthrough with `StyleOff`, tested against a fake UCI engine.
- **M6** Move selection, the style test and the strength test.
- **M7** Tuning.
- **M8** Lichess bot.

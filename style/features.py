"""Move features for the style model, shared by training and the engine.

features(board, move) returns the sorted list of active indices into a binary
vector of size NUM_FEATURES. See DESIGN.md section 5 for the table, and
section 13 for the clarifications (811 unused, phase order, before/after).

Everything is from the mover's point of view: for Black, ranks are flipped so
rank 1 is always "my back rank".
"""

import chess

NUM_FEATURES = 815
# Bump this whenever any feature definition changes, so old weights are rejected.
FEATURE_VERSION = "f1"

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

# Index bases (DESIGN.md section 5).
FROM_BASE = 0
TO_BASE = 384
NO_CAPTURE = 768
CAPTURE_BASE = 769
GIVES_CHECK = 774
CASTLE_KINGSIDE = 775
CASTLE_QUEENSIDE = 776
PROMOTE_QUEEN = 777
UNDERPROMOTE = 778
DEST_ATTACKED = 779
DEST_HANGING = 780
SACRIFICE = 781
KING_DIST_BASE = 782  # 782..786 for delta <= -2, -1, 0, +1, >= +2
PHASE_BASE = 787  # 787 + phase * 6 + piece
RANK_CHANGE_BASE = 805  # 805..809 for change >= +2, +1, 0, -1, <= -2
PAWN_STORM = 810
ESCAPE = 812
FREE_MATERIAL = 813
NEAR_ENEMY_KING = 814

ENDGAME_MATERIAL = 26
OPENING_LAST_MOVE = 10


def piece_index(piece_type: chess.PieceType) -> int:
    """P=0, N=1, B=2, R=3, Q=4, K=5."""
    return piece_type - 1


def rel_square(square: chess.Square, color: chess.Color) -> int:
    """Square from the mover's point of view: unchanged for White, rank-flipped for Black."""
    return square if color == chess.WHITE else chess.square_mirror(square)


def dest_square(board: chess.Board, move: chess.Move) -> int:
    """Where the moving piece ends up. For castling that's the king's real square (g/c file),
    even when the move is written king-takes-rook (e1h1)."""
    if board.is_castling(move):
        rank = chess.square_rank(move.from_square)
        file = 6 if board.is_kingside_castling(move) else 2
        return chess.square(file, rank)
    return move.to_square


def _moving_piece(board: chess.Board, move: chess.Move) -> chess.PieceType:
    return board.piece_type_at(move.from_square)


def _captured(board: chess.Board, move: chess.Move) -> tuple[chess.PieceType, chess.Square] | None:
    """(piece type, square) of the captured piece, or None. Handles en passant."""
    if board.is_castling(move):
        return None  # king-takes-own-rook notation is not a capture
    if board.is_en_passant(move):
        captured_square = move.to_square - 8 if board.turn == chess.WHITE else move.to_square + 8
        return chess.PAWN, captured_square
    captured_type = board.piece_type_at(move.to_square)
    if captured_type is None:
        return None
    return captured_type, move.to_square


def _enemy_king(board: chess.Board) -> chess.Square:
    return board.king(not board.turn)


def move_identity(board: chess.Board, move: chess.Move) -> list[int]:
    """Indices 0-778: from/to square per piece, captured piece, check, castling, promotion."""
    me = board.turn
    piece = piece_index(_moving_piece(board, move))
    out = [
        FROM_BASE + piece * 64 + rel_square(move.from_square, me),
        TO_BASE + piece * 64 + rel_square(dest_square(board, move), me),
    ]

    captured = _captured(board, move)
    out.append(NO_CAPTURE if captured is None else CAPTURE_BASE + piece_index(captured[0]))

    if board.gives_check(move):
        out.append(GIVES_CHECK)
    if board.is_castling(move):
        out.append(CASTLE_KINGSIDE if board.is_kingside_castling(move) else CASTLE_QUEENSIDE)
    if move.promotion is not None:
        out.append(PROMOTE_QUEEN if move.promotion == chess.QUEEN else UNDERPROMOTE)
    return out


def safety(board: chess.Board, move: chess.Move) -> list[int]:
    """779-781 (after the move) and 812-813 (before the move). Direct attackers only, pins ignored."""
    me, them = board.turn, not board.turn
    dest = dest_square(board, move)
    captured = _captured(board, move)
    out = []

    # Before the move.
    if board.is_attacked_by(them, move.from_square):
        out.append(ESCAPE)
    if captured is not None and not board.is_attacked_by(them, captured[1]):
        out.append(FREE_MATERIAL)

    # After the move.
    moved_value = PIECE_VALUES[move.promotion or _moving_piece(board, move)]
    captured_value = 0 if captured is None else PIECE_VALUES[captured[0]]
    board.push(move)
    try:
        attacked = board.is_attacked_by(them, dest)
        defended = board.is_attacked_by(me, dest)
    finally:
        board.pop()

    if attacked:
        out.append(DEST_ATTACKED)
        if not defended:
            out.append(DEST_HANGING)
        if moved_value > captured_value + 1:
            out.append(SACRIFICE)
    return out


def _bucket(value: int) -> int:
    """Clamp to -2..+2 and shift to 0..4."""
    return max(-2, min(2, value)) + 2


def king_and_space(board: chess.Board, move: chess.Move) -> list[int]:
    """782-786 king-distance change, 805-809 rank change, 810 pawn storm, 814 near enemy king."""
    me = board.turn
    dest = dest_square(board, move)
    enemy_king = _enemy_king(board)
    out = []

    if enemy_king is not None:
        before = chess.square_distance(move.from_square, enemy_king)
        after = chess.square_distance(dest, enemy_king)
        out.append(KING_DIST_BASE + _bucket(after - before))  # <= -2 first
        if after <= 2:
            out.append(NEAR_ENEMY_KING)
        if _moving_piece(board, move) == chess.PAWN and abs(chess.square_file(dest) - chess.square_file(enemy_king)) <= 1:
            out.append(PAWN_STORM)

    rank_change = chess.square_rank(rel_square(dest, me)) - chess.square_rank(rel_square(move.from_square, me))
    out.append(RANK_CHANGE_BASE + 4 - _bucket(rank_change))  # >= +2 first: the reverse order
    return out


def game_phase(board: chess.Board) -> int:
    """0 = opening (fullmove <= 10), 2 = endgame (non-pawn material <= 26), else 1 = middlegame."""
    if board.fullmove_number <= OPENING_LAST_MOVE:
        return 0
    material = sum(
        PIECE_VALUES[piece_type] * len(board.pieces(piece_type, color))
        for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        for color in chess.COLORS
    )
    return 2 if material <= ENDGAME_MATERIAL else 1


def phase_feature(board: chess.Board, move: chess.Move) -> list[int]:
    """787-804: phase crossed with the moving piece."""
    return [PHASE_BASE + game_phase(board) * 6 + piece_index(_moving_piece(board, move))]


def features(board: chess.Board, move: chess.Move) -> list[int]:
    """All active feature indices for playing `move` on `board`, sorted. The board is not changed."""
    active = set()
    for group in (move_identity, safety, king_and_space, phase_feature):
        active.update(group(board, move))
    return sorted(active)


_PIECE_LETTERS = "PNBRQK"
_PHASE_NAMES = ("opening", "middlegame", "endgame")
_FIXED_NAMES = {
    NO_CAPTURE: "no capture",
    GIVES_CHECK: "gives check",
    CASTLE_KINGSIDE: "castles kingside",
    CASTLE_QUEENSIDE: "castles queenside",
    PROMOTE_QUEEN: "promotes to queen",
    UNDERPROMOTE: "underpromotes",
    DEST_ATTACKED: "lands on attacked square",
    DEST_HANGING: "lands on undefended attacked square",
    SACRIFICE: "sacrifice or offer",
    PAWN_STORM: "pawn storm",
    811: "unused",
    ESCAPE: "escapes attack",
    FREE_MATERIAL: "takes free material",
    NEAR_ENEMY_KING: "lands near enemy king",
}
_KING_DIST_NAMES = ("-2 or more closer", "-1 closer", "unchanged", "+1 further", "+2 or more further")
_RANK_CHANGE_NAMES = ("+2 or more", "+1", "unchanged", "-1", "-2 or more")


def feature_name(index: int) -> str:
    """Human-readable name of a feature index, for printing weights. Squares are from the mover's view."""
    if index in _FIXED_NAMES:
        return _FIXED_NAMES[index]
    if FROM_BASE <= index < TO_BASE:
        piece, square = divmod(index - FROM_BASE, 64)
        return f"{_PIECE_LETTERS[piece]} from {chess.square_name(square)}"
    if TO_BASE <= index < NO_CAPTURE:
        piece, square = divmod(index - TO_BASE, 64)
        return f"{_PIECE_LETTERS[piece]} to {chess.square_name(square)}"
    if CAPTURE_BASE <= index < GIVES_CHECK:
        return f"captures {_PIECE_LETTERS[index - CAPTURE_BASE]}"
    if KING_DIST_BASE <= index < PHASE_BASE:
        return f"enemy king distance {_KING_DIST_NAMES[index - KING_DIST_BASE]}"
    if PHASE_BASE <= index < RANK_CHANGE_BASE:
        phase, piece = divmod(index - PHASE_BASE, 6)
        return f"{_PHASE_NAMES[phase]} {_PIECE_LETTERS[piece]} move"
    if RANK_CHANGE_BASE <= index < PAWN_STORM:
        return f"rank {_RANK_CHANGE_NAMES[index - RANK_CHANGE_BASE]}"
    raise ValueError(f"feature index out of range: {index}")

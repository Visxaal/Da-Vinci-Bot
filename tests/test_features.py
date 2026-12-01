"""Milestone 2: style/features.py (plan Tasks 4-7).

Every expected index list below was worked out by hand from DESIGN.md section 5.
Square numbers: a1=0, b1=1, ..., h1=7, a2=8, ..., h8=63 (rank * 8 + file).
Piece indices: P=0, N=1, B=2, R=3, Q=4, K=5.
"""

import chess
import pytest

from style.features import (
    FEATURE_VERSION,
    NUM_FEATURES,
    PIECE_VALUES,
    dest_square,
    feature_name,
    features,
    game_phase,
    king_and_space,
    move_identity,
    phase_feature,
    rel_square,
    safety,
)

START = chess.STARTING_FEN
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
CASTLE_FEN = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
EP_FEN = "4kb2/8/8/3pP3/8/8/8/4K3 w - d6 0 2"
PROMO_FEN = "1n2k3/P7/8/8/8/8/8/4K3 w - - 0 1"
PINNED_FEN = "4k3/8/8/b7/3p2N1/8/3B4/4K3 w - - 0 1"
CHECK_FEN = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"


def run(fn, fen, uci):
    return sorted(fn(chess.Board(fen), chess.Move.from_uci(uci)))


# ---------------------------------------------------------------------------
# Constants and helpers
# ---------------------------------------------------------------------------

def test_constants():
    assert NUM_FEATURES == 815
    assert isinstance(FEATURE_VERSION, str) and FEATURE_VERSION
    assert PIECE_VALUES == {
        chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
        chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0,
    }


def test_rel_square():
    assert rel_square(chess.E2, chess.WHITE) == 12
    assert rel_square(chess.E7, chess.BLACK) == 12
    assert rel_square(chess.A1, chess.BLACK) == chess.A8
    assert rel_square(chess.H8, chess.WHITE) == chess.H8


def test_dest_square():
    board = chess.Board(CASTLE_FEN)
    assert dest_square(board, chess.Move.from_uci("e1g1")) == chess.G1
    assert dest_square(board, chess.Move.from_uci("e1h1")) == chess.G1
    assert dest_square(board, chess.Move.from_uci("e1c1")) == chess.C1
    assert dest_square(board, chess.Move.from_uci("e1a1")) == chess.C1
    assert dest_square(board, chess.Move.from_uci("a1a5")) == chess.A5
    black = chess.Board(CASTLE_FEN.replace(" w ", " b "))
    assert dest_square(black, chess.Move.from_uci("e8h8")) == chess.G8


# ---------------------------------------------------------------------------
# Task 4: move_identity (0-778)
# ---------------------------------------------------------------------------

def test_white_pawn_push():
    assert run(move_identity, START, "e2e4") == [12, 412, 768]


def test_black_mirrors_white():
    assert run(move_identity, AFTER_E4, "e7e5") == [12, 412, 768]


def test_knight_capture():
    # Ne3xd5 takes a bishop: from 64+20, to 384+64+35, captured bishop 769+2.
    assert run(move_identity, "4k3/8/8/3b4/8/4N3/8/4K3 w - - 0 1", "e3d5") == [84, 483, 771]


def test_en_passant_counts_as_pawn():
    # exd6 e.p.: from e5 (36), to d6 (384+43), captured pawn 769.
    assert run(move_identity, EP_FEN, "e5d6") == [36, 427, 769]


def test_kingside_castle_white():
    # King e1 -> g1: from 5*64+4, to 384+5*64+6, no capture, 775.
    assert run(move_identity, CASTLE_FEN, "e1g1") == [324, 710, 768, 775]


def test_queenside_castle_black():
    # Black e8 -> c8 is e1 -> c1 after the flip: 324, 384+320+2, 776.
    assert run(move_identity, CASTLE_FEN.replace(" w ", " b "), "e8c8") == [324, 706, 768, 776]


def test_castle_rook_square_form_same_as_king_form():
    board = chess.Board(CASTLE_FEN)
    assert move_identity(board, chess.Move.from_uci("e1h1")) == move_identity(board, chess.Move.from_uci("e1g1"))
    assert move_identity(board, chess.Move.from_uci("e1a1")) == move_identity(board, chess.Move.from_uci("e1c1"))


def test_promotion_queen_with_capture():
    # axb8=Q+: moving piece is a pawn for both indices, takes a knight (770), check (774), queen promo (777).
    assert run(move_identity, PROMO_FEN, "a7b8q") == [48, 441, 770, 774, 777]


def test_underpromotion_knight():
    assert run(move_identity, "4k3/1P6/8/8/8/8/8/4K3 w - - 0 1", "b7b8n") == [49, 441, 768, 778]


def test_black_promotion_is_flipped():
    # Black g2-g1=Q is "g7-g8" from Black's point of view: from 54, to 384+62.
    assert run(move_identity, "4k3/8/8/8/8/K7/6p1/8 b - - 0 1", "g2g1q") == [54, 446, 768, 777]


def test_gives_check():
    assert run(move_identity, CHECK_FEN, "a1a8") == [192, 632, 768, 774]
    assert run(move_identity, CHECK_FEN, "a1a2") == [192, 584, 768]


# ---------------------------------------------------------------------------
# Task 5: safety (779-781, 812, 813)
# ---------------------------------------------------------------------------

def test_safe_quiet_move():
    assert run(safety, START, "g1f3") == []


def test_hanging_queen_move():
    # Qa4 walks into the b5 pawn, nothing defends a4, 9 > 0 + 1.
    assert run(safety, "4k3/8/8/1p6/8/8/8/3QK3 w - - 0 1", "d1a4") == [779, 780, 781]


def test_defended_offer():
    # Ne4 is attacked by d5 but defended by the d3 pawn, 3 > 0 + 1.
    assert run(safety, "4k3/8/8/3p4/8/3P4/3N4/4K3 w - - 0 1", "d2e4") == [779, 781]


def test_even_trade_not_sacrifice():
    # Nxd5: d5 is covered by the e6 pawn (779) and not by me (780). 3 > 3 + 1 is false, so no 781.
    # The d5 knight was defended, so no 813. Our knight on e3 was attacked by it before, so 812.
    assert run(safety, "4k3/8/4p3/3n4/8/4N3/8/4K3 w - - 0 1", "e3d5") == [779, 780, 812]


def test_pinned_defender_still_counts():
    # The d2 bishop is pinned to the king by Ba5 but still counts as defending e3, so no 780.
    assert run(safety, PINNED_FEN, "g4e3") == [779, 781]


def test_escape():
    # The e3 knight is attacked by the d4 pawn and steps away to a safe square.
    assert run(safety, "4k3/8/8/8/3p4/4N3/8/4K3 w - - 0 1", "e3g2") == [812]


def test_free_capture():
    # Rxh8: the h8 rook is undefended (813), and our h1 rook was attacked by it (812).
    assert run(safety, "4k2r/8/8/8/8/8/8/4K2R w - - 0 1", "h1h8") == [812, 813]


def test_en_passant_free_material_uses_captured_square():
    # d6 is covered by the f8 bishop (779, 780), but the captured pawn on d5 is undefended (813).
    assert run(safety, EP_FEN, "e5d6") == [779, 780, 813]


@pytest.mark.parametrize("uci", ["e1g1", "e1h1"])
def test_castling_uses_king_destination(uci):
    # The h8 rook covers h1 after castling, but the king lands on g1, which is safe.
    assert run(safety, "4k2r/8/8/8/8/8/8/4K2R w K - 0 1", uci) == []


# ---------------------------------------------------------------------------
# Task 6: king_and_space (782-786, 805-810, 814)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "fen, uci, expected",
    [
        # Enemy king on h8.
        ("7k/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d7", [782, 805]),  # distance 7 -> 4 (-3), rank +6
        ("7k/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d2", [783, 806]),  # 7 -> 6 (-1), rank +1
        ("7k/8/8/8/8/8/8/3QK3 w - - 0 1", "d1c1", [784, 807]),  # 7 -> 7 (0), rank 0
        ("7k/8/8/8/3Q4/8/8/4K3 w - - 0 1", "d4c4", [785, 807]),  # 4 -> 5 (+1), rank 0
        ("7k/8/8/8/3Q4/8/8/4K3 w - - 0 1", "d4a1", [786, 809]),  # 4 -> 7 (+3), rank -3
    ],
)
def test_king_distance_buckets(fen, uci, expected):
    assert run(king_and_space, fen, uci) == expected


@pytest.mark.parametrize(
    "fen, uci, expected",
    [
        ("7k/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d3", [782, 805]),  # rank +2, distance 7 -> 5
        ("7k/8/8/8/8/8/8/3QK3 w - - 0 1", "d1d2", [783, 806]),  # rank +1
        ("7k/8/8/8/8/8/8/3QK3 w - - 0 1", "d1c1", [784, 807]),  # rank 0
        ("7k/8/8/8/3Q4/8/8/4K3 w - - 0 1", "d4d3", [785, 808]),  # rank -1, distance 4 -> 5
        ("7k/8/8/8/3Q4/8/8/4K3 w - - 0 1", "d4a1", [786, 809]),  # rank -3
        # Black e7-e5 is rank +2 after the flip. Enemy king e1: distance 6 -> 4. Pawn on the king's file.
        (AFTER_E4, "e7e5", [782, 805, 810]),
    ],
)
def test_rank_change_buckets(fen, uci, expected):
    assert run(king_and_space, fen, uci) == expected


def test_pawn_storm():
    fen = "6k1/8/8/8/8/8/P5P1/4K3 w - - 0 1"
    assert run(king_and_space, fen, "g2g4") == [782, 805, 810]
    assert run(king_and_space, fen, "a2a3") == [784, 806]


def test_near_enemy_king():
    fen = "7k/8/8/8/3Q4/8/8/4K3 w - - 0 1"
    assert run(king_and_space, fen, "d4f6") == [782, 805, 814]  # f6 is distance 2 from h8
    assert run(king_and_space, fen, "d4e5") == [783, 806]  # e5 is distance 3


@pytest.mark.parametrize("uci", ["e1g1", "e1h1"])
def test_king_and_space_castling_uses_king_destination(uci):
    # Enemy king e8: e1 -> g1 keeps distance 7, rank unchanged.
    assert run(king_and_space, CASTLE_FEN, uci) == [784, 807]


# ---------------------------------------------------------------------------
# Task 7: game_phase, phase_feature, features
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "fen, phase",
    [
        ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 10", 0),  # fullmove 10
        ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 11", 1),  # 62 material
        ("3qk1n1/8/8/8/8/8/8/3QK2R w - - 0 11", 2),  # Q+R vs Q+N = 26
        ("r2nk2r/8/8/8/8/8/8/3QK2R w - - 0 11", 1),  # Q+R vs R+R+N = 27
        ("4k3/8/8/8/8/8/8/4K3 w - - 0 5", 0),  # opening wins over endgame
        ("4k3/pppppppp/8/8/8/8/PPPPPPPP/4K3 w - - 0 30", 2),  # pawns don't count
    ],
)
def test_phase_boundaries(fen, phase):
    assert game_phase(chess.Board(fen)) == phase


def test_phase_feature_index():
    assert run(phase_feature, "4k3/8/8/8/8/8/8/4K3 w - - 0 40", "e1e2") == [804]  # 787 + 2*6 + 5
    assert run(phase_feature, START, "g1f3") == [788]  # 787 + 0*6 + 1


@pytest.mark.parametrize(
    "name, fen, uci, expected",
    [
        ("castling", CASTLE_FEN, "e1g1", [324, 710, 768, 775, 784, 792, 807]),
        ("en passant", EP_FEN, "e5d6", [36, 427, 769, 779, 780, 783, 787, 806, 810, 813, 814]),
        ("promotion", PROMO_FEN, "a7b8q", [48, 441, 770, 774, 777, 783, 787, 806, 813]),
        ("pinned defender", PINNED_FEN, "g4e3", [94, 468, 768, 779, 781, 785, 788, 808]),
        ("check", CHECK_FEN, "a1a8", [192, 632, 768, 774, 782, 790, 805]),
        ("black reply", AFTER_E4, "e7e5", [12, 412, 768, 782, 787, 805, 810]),
    ],
)
def test_features_parity(name, fen, uci, expected):
    assert features(chess.Board(fen), chess.Move.from_uci(uci)) == expected


VARIED_FENS = [
    START,
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",  # busy middlegame
    "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3",  # en passant available
    "8/P1k5/K7/8/8/8/6p1/8 b - - 0 40",  # promotions
    "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 5",  # castling available
]


@pytest.mark.parametrize("fen", VARIED_FENS)
def test_features_sorted_in_range_no_811(fen):
    board = chess.Board(fen)
    for move in board.legal_moves:
        result = features(board, move)
        assert result == sorted(set(result)), move
        assert all(0 <= i < NUM_FEATURES for i in result), move
        assert 811 not in result, move


@pytest.mark.parametrize("fen", VARIED_FENS)
def test_one_index_per_exclusive_group(fen):
    # Each move has exactly one from-square, to-square, capture, king-distance,
    # phase and rank-change index.
    groups = [(0, 384), (384, 768), (768, 774), (782, 787), (787, 805), (805, 810)]
    board = chess.Board(fen)
    for move in board.legal_moves:
        result = features(board, move)
        for lo, hi in groups:
            assert sum(lo <= i < hi for i in result) == 1, (move, lo, hi)


@pytest.mark.parametrize("fen", VARIED_FENS)
def test_features_do_not_mutate_board(fen):
    board = chess.Board(fen)
    stack_len = len(board.move_stack)
    for move in list(board.legal_moves):
        features(board, move)
        assert board.fen() == fen
        assert len(board.move_stack) == stack_len


# ---------------------------------------------------------------------------
# Milestone 3: feature_name, for printing weights
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "index, name",
    [
        (0, "P from a1"),
        (1 * 64 + 21, "N from f3"),
        (384 + 1 * 64 + 21, "N to f3"),
        (384 + 5 * 64 + 6, "K to g1"),
        (768, "no capture"),
        (769, "captures P"),
        (773, "captures Q"),
        (774, "gives check"),
        (775, "castles kingside"),
        (776, "castles queenside"),
        (777, "promotes to queen"),
        (778, "underpromotes"),
        (779, "lands on attacked square"),
        (780, "lands on undefended attacked square"),
        (781, "sacrifice or offer"),
        (782, "enemy king distance -2 or more closer"),
        (784, "enemy king distance unchanged"),
        (786, "enemy king distance +2 or more further"),
        (787, "opening P move"),
        (787 + 6 + 4, "middlegame Q move"),
        (804, "endgame K move"),
        (805, "rank +2 or more"),
        (807, "rank unchanged"),
        (809, "rank -2 or more"),
        (810, "pawn storm"),
        (811, "unused"),
        (812, "escapes attack"),
        (813, "takes free material"),
        (814, "lands near enemy king"),
    ],
)
def test_feature_name(index, name):
    assert feature_name(index) == name


def test_every_feature_has_a_unique_name():
    names = [feature_name(i) for i in range(NUM_FEATURES)]
    assert len(set(names)) == NUM_FEATURES

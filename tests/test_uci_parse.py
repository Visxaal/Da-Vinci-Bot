"""Milestone 5: wrapper/uci_parse.py and wrapper/timeman.py (pure functions)."""

import chess
import pytest

from wrapper.timeman import search_time_ms
from wrapper.uci_parse import Candidate, GoParams, append_move, parse_go, parse_info, parse_position, parse_setoption


# --- go -------------------------------------------------------------------

def test_parse_go_clock():
    assert parse_go("go wtime 60000 btime 59000 winc 1000 binc 500 movestogo 20") == GoParams(
        wtime=60000, btime=59000, winc=1000, binc=500, movestogo=20
    )


def test_parse_go_other_forms():
    assert parse_go("go movetime 1500") == GoParams(movetime=1500)
    assert parse_go("go infinite") == GoParams(infinite=True)
    assert parse_go("go depth 12") == GoParams(depth=12)
    assert parse_go("go nodes 50000") == GoParams(nodes=50000)
    assert parse_go("go") == GoParams()


def test_parse_go_ignores_unknown_and_negative_clock():
    # Some GUIs send negative times when a clock has run out.
    assert parse_go("go wtime -20 btime 1000 ponder searchmoves e2e4") == GoParams(wtime=0, btime=1000)


# --- position ---------------------------------------------------------------

def test_parse_position_startpos_moves():
    board = parse_position("position startpos moves e2e4 e7e5 g1f3")
    assert board.fen() == "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2"


def test_parse_position_startpos_no_moves():
    assert parse_position("position startpos").fen() == chess.STARTING_FEN


def test_parse_position_fen_moves():
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    board = parse_position(f"position fen {fen} moves e2e4")
    assert board.fen() == "4k3/8/8/8/4P3/8/8/4K3 b - - 0 1"


def test_parse_position_keeps_history_for_repetition():
    board = parse_position("position startpos moves g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1 f6g8")
    assert board.can_claim_threefold_repetition()


@pytest.mark.parametrize("cmd", ["position", "position startpos moves e2e5", "position fen nonsense"])
def test_parse_position_invalid(cmd):
    with pytest.raises(ValueError):
        parse_position(cmd)


# --- setoption --------------------------------------------------------------

def test_parse_setoption():
    assert parse_setoption("setoption name Hash value 128") == ("Hash", "128")
    assert parse_setoption("setoption name BaseEnginePath value /Users/me/My Engines/patricia") == (
        "BaseEnginePath",
        "/Users/me/My Engines/patricia",
    )
    assert parse_setoption("setoption name Clear Hash") == ("Clear Hash", None)
    assert parse_setoption("setoption garbage") is None


# --- info -------------------------------------------------------------------

def test_parse_info_cp():
    line = "info multipv 2 depth 12 seldepth 24 score cp -35 nodes 455735 nps 597293 time 763 pv g1f3 g8f6"
    assert parse_info(line) == Candidate(multipv=2, depth=12, move="g1f3", cp=-35, mate=None)


def test_parse_info_mate_and_default_multipv():
    assert parse_info("info depth 20 score mate -3 pv e1e2") == Candidate(
        multipv=1, depth=20, move="e1e2", cp=None, mate=-3
    )


@pytest.mark.parametrize(
    "line",
    [
        "info multipv 2 depth 12 seldepth 27 score cp 25 upperbound nodes 491145 time 812 pv g1f3",
        "info multipv 1 depth 12 score cp 35 lowerbound pv d2d4",
        "info depth 3 currmove e2e4 currmovenumber 1",
        "info string hello",
        "info multipv 1 depth 4 score cp 10",  # no pv
        "bestmove e2e4",
    ],
)
def test_parse_info_ignores_non_candidates(line):
    assert parse_info(line) is None


# --- time management ----------------------------------------------------------

@pytest.mark.parametrize(
    "go, color, expected",
    [
        (GoParams(movetime=1000), chess.WHITE, 900),
        (GoParams(movetime=50), chess.WHITE, 10),
        (GoParams(wtime=60000, btime=1000), chess.WHITE, 1900),  # 60000/30 - 100
        (GoParams(wtime=1000, btime=60000), chess.BLACK, 1900),
        (GoParams(wtime=180000, winc=2000), chess.WHITE, 7500),  # 6000 + 1600 - 100
        (GoParams(wtime=60000, movestogo=10), chess.WHITE, 5900),
        (GoParams(wtime=3000, movestogo=1), chess.WHITE, 1400),  # capped at half the clock
        (GoParams(wtime=1000, winc=5000), chess.WHITE, 400),  # big increment, still capped
        (GoParams(wtime=3000), chess.WHITE, 50),  # 0 after overhead -> 50 ms floor
        (GoParams(wtime=1500), chess.WHITE, 10),  # under 2 s left -> 10 ms floor
    ],
)
def test_search_time_ms(go, color, expected):
    assert search_time_ms(go, color, overhead_ms=100) == expected


@pytest.mark.parametrize("go", [GoParams(infinite=True), GoParams(depth=10), GoParams(nodes=1000), GoParams()])
def test_search_time_none_without_clock(go):
    assert search_time_ms(go, chess.WHITE, overhead_ms=100) is None


def test_append_move():
    assert append_move("position startpos", "e2e4") == "position startpos moves e2e4"
    assert append_move("position startpos moves e2e4", "e7e5") == "position startpos moves e2e4 e7e5"
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    assert append_move(f"position fen {fen}", "e2e4") == f"position fen {fen} moves e2e4"


def test_search_time_moves_left():
    # Against computers DaVinci assumes 20 moves left instead of 30: more time per move.
    assert search_time_ms(GoParams(wtime=60000), chess.WHITE, overhead_ms=100, moves_left=20) == 2900
    assert search_time_ms(GoParams(wtime=60000), chess.WHITE, overhead_ms=100) == 1900

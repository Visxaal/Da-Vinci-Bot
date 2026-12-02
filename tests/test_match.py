"""tools/match.py: openings, Elo math, and a tiny real match between two fake engines."""

import stat
import sys
from pathlib import Path

import chess
import pytest

from tools.match import OPENINGS, EngineConfig, elo_from_score, parse_opts, parse_tc, play_game, summarize

FAKE = Path(__file__).resolve().parent / "fake_engine.py"


def test_openings_are_legal_and_unique():
    assert len(OPENINGS) == 50
    assert len(set(OPENINGS)) == 50
    for line in OPENINGS:
        board = chess.Board()
        for uci in line.split():
            move = chess.Move.from_uci(uci)
            assert move in board.legal_moves, (line, uci)
            board.push(move)
        assert not board.is_game_over()


def test_elo_from_score():
    assert elo_from_score(0.5) == pytest.approx(0.0)
    assert elo_from_score(0.75) == pytest.approx(190.85, abs=0.01)
    assert elo_from_score(0.25) == pytest.approx(-190.85, abs=0.01)


def test_summarize_interval_contains_estimate():
    elo, lo, hi = summarize([1.0, 0.5, 0.5, 0.0, 0.5, 1.0, 0.5, 0.5])
    assert lo < elo < hi
    assert elo == pytest.approx(elo_from_score(4.5 / 8))


def test_parse_helpers():
    assert parse_tc("10+0.1") == (10.0, 0.1)
    assert parse_tc("60") == (60.0, 0.0)
    assert parse_opts(["StyleOff=true", "Candidates=3", "ModelPath=/x/y.json"]) == {
        "StyleOff": True, "Candidates": 3, "ModelPath": "/x/y.json",
    }


@pytest.fixture
def fake_cmd(tmp_path):
    script = tmp_path / "fake"
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_play_game_completes(fake_cmd):
    g = play_game(OPENINGS[0], EngineConfig(fake_cmd, name="W"), EngineConfig(fake_cmd, name="B"), 5.0, 0.0)
    assert g["result"] in ("1-0", "0-1", "1/2-1/2")
    assert g["plies"] > 0
    assert '[White "W"]' in g["pgn"]


def test_play_game_crash_loses(fake_cmd, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "crash")
    g = play_game(OPENINGS[0], EngineConfig(fake_cmd, name="W"), EngineConfig(fake_cmd, name="B"), 5.0, 0.0)
    # White moves first in this opening position (after 6 plies), so White crashes first.
    assert g["result"] == "0-1"
    assert "W crashed" in g["reason"]

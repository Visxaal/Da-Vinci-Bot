"""Task 3: load_games and main in data/load_pgn.py. Uses tests/fixtures/sample_games.pgn."""

import json
from collections import Counter
from pathlib import Path

from data.load_pgn import load_games, main

FIXTURE = Path(__file__).parent / "fixtures" / "sample_games.pgn"

RECORD_KEYS = {"src", "time_class", "my_color", "result", "termination", "date", "link", "san_moves"}


def test_load_counts():
    records, skips = load_games(FIXTURE)
    assert len(records) == 5
    assert skips == Counter(
        {
            "parse_error": 1,
            "not_rated": 1,
            "bad_event": 1,
            "excluded_time_class": 1,
            "custom_start": 1,
            "variant": 1,
            "not_me": 1,
            "no_result": 1,
        }
    )


def test_load_accepts_str_path():
    records, _ = load_games(str(FIXTURE))
    assert len(records) == 5


def test_load_preserves_order():
    records, _ = load_games(FIXTURE)
    assert [r["link"] for r in records] == [
        "https://www.chess.com/game/live/101",
        "https://www.chess.com/game/live/102",
        "https://www.chess.com/game/live/103",
        "https://lichess.org/game/aaaa0001",
        "https://lichess.org/game/aaaa0002",
    ]


def test_load_skips_broken_game():
    # The game right after the broken one (live/903) must still load.
    records, skips = load_games(FIXTURE)
    assert skips["parse_error"] == 1
    assert "https://www.chess.com/game/live/103" in [r["link"] for r in records]


def test_load_results():
    records, _ = load_games(FIXTURE)
    summary = [(r["src"], r["time_class"], r["my_color"], r["result"]) for r in records]
    assert summary == [
        ("chesscom", "blitz", "white", "W"),
        ("chesscom", "blitz", "black", "L"),
        ("chesscom", "rapid", "white", "D"),
        ("lichess", "blitz", "black", "W"),
        ("lichess", "rapid", "white", "L"),
    ]


def test_load_include_bullet():
    records, skips = load_games(FIXTURE, include_bullet=True)
    assert len(records) == 6
    assert "excluded_time_class" not in skips


def test_main_writes_jsonl(tmp_path):
    out = tmp_path / "g.jsonl"
    assert main([str(FIXTURE), "--out", str(out)]) == 0
    lines = out.read_text().splitlines()
    assert len(lines) == 5
    for line in lines:
        record = json.loads(line)
        assert set(record) == RECORD_KEYS


def test_main_include_bullet(tmp_path):
    out = tmp_path / "g.jsonl"
    assert main([str(FIXTURE), "--out", str(out), "--include-bullet"]) == 0
    assert len(out.read_text().splitlines()) == 6


def test_main_prints_counts(tmp_path, capsys):
    main([str(FIXTURE), "--out", str(tmp_path / "g.jsonl")])
    printed = capsys.readouterr().out
    assert "5" in printed  # total kept
    assert "parse_error" in printed  # skip reasons are listed

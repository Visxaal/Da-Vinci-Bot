"""Milestone 7: style/book.py, the opening book built from my own games."""

import json
import random

import chess
import pytest

from style.book import Book, build_book, main


def record(san_moves, my_color="white"):
    return {"my_color": my_color, "san_moves": san_moves, "result": "W", "src": "chesscom",
            "time_class": "blitz", "termination": "", "date": "", "link": ""}


def epd_after(*sans):
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board.epd()


START = chess.Board().epd()


def test_counts_only_my_moves():
    book = build_book([record(["e4", "e5", "Nf3"]), record(["e4", "c5", "Nf3"])], min_count=1)
    assert book[START] == {"e2e4": 2}
    assert book[epd_after("e4", "e5")] == {"g1f3": 1}
    assert epd_after("e4") not in book  # Black's moves are the opponent's here


def test_black_games():
    book = build_book([record(["e4", "e5", "Nf3", "Nc6"], my_color="black")], min_count=1)
    assert book[epd_after("e4")] == {"e7e5": 1}
    assert book[epd_after("e4", "e5", "Nf3")] == {"b8c6": 1}
    assert START not in book


def test_min_count_drops_rare_positions():
    games = [record(["e4", "e5", "Nf3"])] * 3 + [record(["d4", "d5", "c4"])]
    book = build_book(games, min_count=3)
    assert book[START] == {"e2e4": 3, "d2d4": 1}  # the position is common; all my moves in it are kept
    assert epd_after("e4", "e5") in book
    assert epd_after("d4", "d5") not in book  # reached once


def test_max_ply():
    book = build_book([record(["e4", "e5", "Nf3", "Nc6", "Bb5"])], min_count=1, max_ply=2)
    assert set(book) == {START}  # ply 0 only; ply 2 (Nf3) is the limit, not included


def test_transpositions_merge():
    games = [record(["Nf3", "d5", "d4"]), record(["d4", "d5", "Nf3"])]
    book = build_book(games, min_count=1)
    # 1.Nf3 d5 2.d4 and 1.d4 d5 2.Nf3 reach the same position, but it's Black to move there,
    # so check the earlier shared position instead: after 1...d5 the two games differ.
    assert book[START] == {"g1f3": 1, "d2d4": 1}
    games = [record(["Nf3", "Nf6", "d4", "d5", "c4"]), record(["d4", "d5", "Nf3", "Nf6", "c4"])]
    book = build_book(games, min_count=1)
    assert book[epd_after("d4", "d5", "Nf3", "Nf6")] == {"c2c4": 2}


def test_pick_most_common():
    book = Book({START: {"e2e4": 10, "g1f3": 6, "d2d4": 6}})
    assert book.pick(chess.Board()) == "e2e4"
    assert book.pick(chess.Board(), sample=False) == "e2e4"


def test_pick_ties_break_by_uci():
    book = Book({START: {"g1f3": 6, "d2d4": 6}})
    assert book.pick(chess.Board()) == "d2d4"


def test_pick_sample_by_frequency():
    book = Book({START: {"e2e4": 3, "g1f3": 1}})
    rng = random.Random(0)
    picks = [book.pick(chess.Board(), sample=True, rng=rng) for _ in range(4000)]
    assert picks.count("e2e4") / len(picks) == pytest.approx(0.75, abs=0.03)


def test_pick_unknown_position_and_illegal_moves():
    board = chess.Board()
    board.push_san("e4")
    book = Book({START: {"e2e4": 5}, board.epd(): {"e2e4": 5}})  # e2e4 is illegal for Black
    assert book.pick(board) is None
    assert Book({}).pick(chess.Board()) is None


def test_entry():
    book = Book({START: {"e2e4": 3, "g1f3": 1}})
    assert book.entry(chess.Board()) == {"e2e4": 3, "g1f3": 1}
    assert book.entry(chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")) == {}


def test_save_load_round_trip(tmp_path):
    path = tmp_path / "book.json"
    Book({START: {"e2e4": 3}}).save(path, {"games": 1})
    data = json.loads(path.read_text())
    assert data["meta"] == {"games": 1}
    assert Book.load(path).entry(chess.Board()) == {"e2e4": 3}


def test_cli_excludes_test_games(tmp_path):
    # Game numbers 9, 19, ... are the held-out test games (style/build_dataset.split_of).
    games = [record(["e4", "e5", "Nf3"])] * 9 + [record(["d4", "d5", "c4"])]
    src = tmp_path / "games.jsonl"
    src.write_text("".join(json.dumps(g) + "\n" for g in games))
    out = tmp_path / "book.json"
    assert main([str(src), "--out", str(out), "--min-count", "1"]) == 0
    book = Book.load(out)
    assert book.entry(chess.Board()) == {"e2e4": 9}  # game 9 (1.d4) is a test game: left out

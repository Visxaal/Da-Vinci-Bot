"""Milestone 5: davinci.py end to end, as a GUI would drive it.

Most tests use tests/fake_engine.py as the base engine. The last ones use the real
Patricia build and are skipped if engines/patricia doesn't exist.
"""

import os
import queue
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import chess
import numpy as np
import pytest

from style.book import Book
from style.features import NUM_FEATURES
from style.train import save_weights

REPO = Path(__file__).resolve().parent.parent
FAKE = REPO / "tests" / "fake_engine.py"
PATRICIA = REPO / "engines" / "patricia"


class Driver:
    """Talks UCI to davinci.py over pipes, like a chess GUI."""

    def __init__(self, cwd, env, args=()):
        self.proc = subprocess.Popen(
            [sys.executable, str(REPO / "davinci.py"), *args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, cwd=cwd, env=env,
        )
        self.lines = queue.Queue()
        self.seen = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)

    def send(self, line):
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def expect(self, prefix, timeout=10.0):
        """Return the first new line starting with prefix; fail on timeout or exit."""
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError(f"timed out waiting for {prefix!r}; saw {self.seen[-10:]}")
            try:
                line = self.lines.get(timeout=remaining)
            except queue.Empty:
                continue
            if line is None:
                raise AssertionError(f"davinci exited while waiting for {prefix!r}; saw {self.seen[-10:]}")
            self.seen.append(line)
            if line.startswith(prefix):
                return line

    def close(self):
        if self.proc.poll() is None:
            try:
                self.send("quit")  # lets DaVinci shut the base engine down cleanly
                self.proc.wait(timeout=3)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.proc.kill()
        self.proc.wait()


@pytest.fixture
def fake_log(tmp_path):
    return tmp_path / "fake.log"


def weights_file(path, **values):
    """A weights.json where feature fN has weight values['fN'] and everything else is 0."""
    w = np.zeros(NUM_FEATURES)
    for key, value in values.items():
        w[int(key[1:])] = value
    save_weights(path, w, {})
    return path


def start(tmp_path, fake_log, mode="normal", engine=None, args=()):
    if engine is None:
        engine = tmp_path / "fake_engine"
        engine.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
        engine.chmod(engine.stat().st_mode | stat.S_IEXEC)
    env = dict(os.environ, FAKE_LOG=str(fake_log), FAKE_MODE=mode)
    # cwd is a temp dir, so relative default paths must resolve against the repo, not the cwd.
    driver = Driver(cwd=tmp_path, env=env, args=args)
    driver.send("uci")
    driver.expect("uciok")
    driver.send(f"setoption name BaseEnginePath value {engine}")
    # All-zero style weights: every candidate ties, so the engine's order decides.
    driver.send(f"setoption name ModelPath value {weights_file(tmp_path / 'zero.json')}")
    driver.send("setoption name OwnBook value false")  # book tests turn it on with their own book
    driver.send("isready")
    driver.expect("readyok")
    return driver


@pytest.fixture
def make(tmp_path, fake_log):
    drivers = []

    def _make(**kwargs):
        d = start(tmp_path, fake_log, **kwargs)
        drivers.append(d)
        return d

    yield _make
    for d in drivers:
        d.close()


def legal(fen_or_board, uci):
    board = fen_or_board if isinstance(fen_or_board, chess.Board) else chess.Board(fen_or_board)
    return chess.Move.from_uci(uci) in board.legal_moves


def log_lines(fake_log):
    return fake_log.read_text().splitlines() if fake_log.exists() else []


def wait_for_log(fake_log, line, timeout=3.0):
    """The base engine logs commands as it reads them, a moment after DaVinci sends them."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if line in log_lines(fake_log):
            return True
        time.sleep(0.05)
    return False


def test_uci_handshake(tmp_path):
    d = Driver(cwd=tmp_path, env=dict(os.environ))
    try:
        d.send("uci")
        assert d.expect("id name") == "id name DaVinci"
        assert d.expect("id author") == "id author Caleb"
        d.expect("uciok")
        options = " ".join(line for line in d.seen if line.startswith("option"))
        for name in ("BaseEnginePath", "ModelPath", "Candidates", "StyleMargin", "StyleOff", "Hash", "Threads",
                     "MoveOverhead"):
            assert f"option name {name} type" in options
        assert "option name Candidates type spin default 5 min 1 max 16" in options
        assert "option name StyleMargin type spin default 5 min 0 max 1000" in options
        assert "option name StyleTemperature type spin default 0 min 0 max 300" in options
        assert "option name StyleOff type check default false" in options
        assert "option name SearchMode type combo default verify var verify var multipv" in options
        assert "option name StyleChecks type spin default 2 min 0 max 8" in options
        assert "option name MaxMoveTime type spin default 0 min 0 max 600000" in options
        assert "option name UCI_Opponent type string default " in options
        assert "option name BotStyleMargin type spin default 0 min 0 max 1000" in options
        assert "option name BotBookMargin type spin default 20 min 0 max 1000" in options
        assert "option name BotMovesLeft type spin default 20 min 5 max 60" in options
        assert "option name OpeningMoveTime type spin default 0 min 0 max 600000" in options
        assert "option name OpeningMoves type spin default 10 min 0 max 100" in options
    finally:
        d.close()


def test_go_clock_plays_legal_move_and_forwards_info(make, fake_log):
    d = make()
    d.send("setoption name SearchMode value multipv")
    d.send("position startpos moves e2e4")
    d.send("go wtime 60000 btime 60000")
    best = d.expect("bestmove").split()[1]
    after_e4 = chess.Board()
    after_e4.push_uci("e2e4")
    assert legal(after_e4, best)
    assert any(line.startswith("info multipv") for line in d.seen)  # Patricia's lines reach the GUI
    sent = log_lines(fake_log)
    assert "go movetime 1900" in sent  # 60000/30 - 100 ms overhead
    assert "setoption name MultiPV value 5" in sent  # Candidates default
    assert "setoption name Skill_Level value 21" in sent  # full strength, only because Fake advertises it
    assert "setoption name Move_Overhead value 10" in sent  # DaVinci handles overhead itself
    assert "position startpos moves e2e4" in sent


def test_passthrough_plays_base_engine_move(make):
    d = make()
    d.send("setoption name StyleOff value true")
    d.send("position startpos")
    d.send("go movetime 300")
    # Fake plays the first legal move in UCI order from the start position.
    assert d.expect("bestmove") == "bestmove a2a3"
    log = [line for line in d.seen if line.startswith("info string")]
    assert any("a2a3" in line for line in log)


def test_style_off_uses_single_pv(make, fake_log):
    d = make()
    d.send("setoption name StyleOff value true")
    d.send("position startpos")
    d.send("go movetime 300")
    d.expect("bestmove")
    sent = log_lines(fake_log)
    assert "setoption name MultiPV value 1" in sent
    assert "setoption name MultiPV value 5" not in sent


def test_hash_and_threads_forwarded(make, fake_log):
    d = make()
    d.send("setoption name Hash value 256")
    d.send("setoption name Threads value 2")
    d.send("isready")
    d.expect("readyok")
    assert wait_for_log(fake_log, "setoption name Hash value 256")
    assert wait_for_log(fake_log, "setoption name Threads value 2")


def test_style_choice_overrides_engine(make, tmp_path):
    # Fake's lines from the start: a2a3 cp 100, a2a4 cp 90, b1a3 cp 80, ... With the default
    # 1.5% margin only a2a3 and a2a4 survive. These weights like "rank +2", so a2a4 wins.
    d = make()
    d.send("setoption name SearchMode value multipv")
    d.send("setoption name StyleMargin value 15")
    d.send(f"setoption name ModelPath value {weights_file(tmp_path / 'w.json', f805=3.0)}")
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a4"
    assert any("style prefers a2a4 over a2a3" in line for line in d.seen)


def test_style_margin_limits_choice(make, tmp_path):
    # b1c3 (cp 70, about 2.7% worse than a2a3) is liked, but outside a 1.5% margin.
    d = make()
    d.send("setoption name SearchMode value multipv")
    d.send("setoption name StyleMargin value 15")
    d.send(f"setoption name ModelPath value {weights_file(tmp_path / 'w.json', f466=5.0)}")  # N to c3: 384 + 1*64 + 18
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a3"
    d.send("setoption name StyleMargin value 30")
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove b1c3"


def test_verify_mode_searches_main_line_then_checks(make, fake_log):
    # Default DaVinci: one line for 70% of the budget, then the two style favourites
    # (zero weights: the first two legal moves other than Patricia's) share the rest.
    d = make()
    d.send("position startpos")
    d.send("go movetime 1000")  # budget 900: main 630, checks 135 each
    assert d.expect("bestmove", timeout=5) == "bestmove a2a3"  # checks score -100: far worse
    sent = log_lines(fake_log)
    assert "go movetime 630" in sent
    assert sent.count("go movetime 135") == 2
    assert sum(line.startswith("position startpos moves ") for line in sent) == 2
    assert "setoption name MultiPV value 5" not in sent


def test_verify_mode_plays_checked_style_move(make, fake_log, tmp_path):
    d = make()
    d.send(f"setoption name ModelPath value {weights_file(tmp_path / 'w.json', f412=5.0)}")  # P to e4
    d.send("setoption name StyleMargin value 1000")  # accept any checked move
    d.send("position startpos")
    d.send("go movetime 1000")
    assert d.expect("bestmove", timeout=5) == "bestmove e2e4"
    assert "position startpos moves e2e4" in log_lines(fake_log)
    # Checks are not forwarded to the GUI: every forwarded line is about the start position.
    assert not any(line.startswith("info multipv") and " pv e7" in line for line in d.seen)


def book_file(path, moves):
    Book({chess.Board().epd(): moves}).save(path, {})
    return path


def test_book_move_played_when_within_margin(make, fake_log, tmp_path):
    d = make()
    d.send("setoption name OwnBook value true")
    d.send(f"setoption name BookPath value {book_file(tmp_path / 'book.json', {'e2e4': 5, 'd2d4': 2})}")
    d.send("setoption name BookMargin value 1000")
    d.send("position startpos")
    d.send("go movetime 1000")
    assert d.expect("bestmove", timeout=5) == "bestmove e2e4"
    assert any("book e2e4 (5 of 7 games)" in line for line in d.seen)
    assert "position startpos moves e2e4" in log_lines(fake_log)  # the book move was checked


def test_book_move_is_checked_quickly(make, fake_log, tmp_path):
    # With a minute on the clock the budget would be 1,900 ms; a book move gets 500 ms at most:
    # 350 ms for Patricia, 150 ms for the check.
    d = make()
    d.send("setoption name OwnBook value true")
    d.send(f"setoption name BookPath value {book_file(tmp_path / 'book.json', {'e2e4': 5})}")
    d.send("setoption name BookMargin value 1000")
    d.send("position startpos")
    d.send("go wtime 60000 btime 60000")
    assert d.expect("bestmove", timeout=5) == "bestmove e2e4"
    sent = log_lines(fake_log)
    assert "go movetime 350" in sent and "go movetime 150" in sent


def test_max_move_time_caps_thinking(make, fake_log):
    d = make()
    d.send("setoption name MaxMoveTime value 300")
    d.send("position startpos")
    d.send("go wtime 60000 btime 60000")  # uncapped budget: 1,900 ms
    d.expect("bestmove", timeout=5)
    sent = log_lines(fake_log)
    assert "go movetime 210" in sent  # verify mode: 70% of 300
    assert sent.count("go movetime 45") == 2  # the two style checks share the other 90


def test_opening_move_time_caps_only_the_opening(make, fake_log):
    d = make()
    d.send("setoption name OpeningMoveTime value 300")
    d.send("setoption name OpeningMoves value 10")
    d.send("position startpos")  # move 1: opening
    d.send("go wtime 60000 btime 60000")
    d.expect("bestmove", timeout=5)
    assert "go movetime 210" in log_lines(fake_log)  # 70% of the 300 ms cap
    # Move 11 is past the opening: the normal 1,900 ms budget, 70% of it for the main search.
    d.send("position fen r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 11")
    d.send("go wtime 60000 btime 60000")
    d.expect("bestmove", timeout=8)
    assert "go movetime 1330" in log_lines(fake_log)


def test_book_move_rejected_when_too_costly(make, tmp_path):
    # Fake rates every reply +100 for the opponent: e2e4 looks 18% worse than a2a3 (+100).
    d = make()
    d.send("setoption name OwnBook value true")
    d.send(f"setoption name BookPath value {book_file(tmp_path / 'book.json', {'e2e4': 5})}")
    d.send("position startpos")
    d.send("go movetime 1000")
    assert d.expect("bestmove", timeout=5) == "bestmove a2a3"
    assert any("book e2e4 (5 of 5 games) rejected" in line for line in d.seen)


def test_book_move_patricia_agrees_needs_no_check(make, fake_log, tmp_path):
    d = make()
    d.send("setoption name OwnBook value true")
    d.send(f"setoption name BookPath value {book_file(tmp_path / 'book.json', {'a2a3': 3})}")
    d.send("position startpos")
    d.send("go movetime 1000")
    assert d.expect("bestmove", timeout=5) == "bestmove a2a3"
    assert any("Patricia agrees" in line for line in d.seen)
    assert "position startpos moves a2a3" not in log_lines(fake_log)


def test_book_not_used_with_style_off(make, tmp_path):
    d = make()
    d.send("setoption name OwnBook value true")
    d.send(f"setoption name BookPath value {book_file(tmp_path / 'book.json', {'e2e4': 5})}")
    d.send("setoption name BookMargin value 1000")
    d.send("setoption name StyleOff value true")
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a3"


def test_missing_book_is_not_fatal(make, tmp_path):
    d = make()
    d.send("setoption name OwnBook value true")
    d.send(f"setoption name BookPath value {tmp_path / 'nope.json'}")
    d.send("position startpos")
    d.send("go movetime 300")
    assert legal(chess.STARTING_FEN, d.expect("bestmove").split()[1])
    assert any("can't load opening book" in line for line in d.seen)


def test_style_off_ignores_weights(make, tmp_path):
    d = make()
    d.send(f"setoption name ModelPath value {weights_file(tmp_path / 'w.json', f805=3.0)}")
    d.send("setoption name StyleOff value true")
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a3"


def test_missing_weights_falls_back_to_engine(make, tmp_path):
    d = make()
    d.send(f"setoption name ModelPath value {tmp_path / 'nope.json'}")
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a3"
    assert any("can't load style weights" in line for line in d.seen)


def test_little_davinci_identity(tmp_path):
    d = Driver(cwd=tmp_path, env=dict(os.environ), args=["--little"])
    try:
        d.send("uci")
        assert d.expect("id name") == "id name Little DaVinci"
        d.expect("uciok")
        options = " ".join(line for line in d.seen if line.startswith("option"))
        assert "option name Candidates type spin default 8 min 1 max 16" in options
        assert "option name StyleMargin type spin default 100 min 0 max 1000" in options
        assert "option name StyleTemperature type spin default 100 min 0 max 300" in options
        assert "option name SearchMode type combo default multipv var verify var multipv" in options
    finally:
        d.close()


def test_little_davinci_samples_varied_moves(make, fake_log):
    # Fake's 8 lines from the start span 100..30 cp (within 10% win probability), and the
    # zero weights make them equally likely, so 12 searches should not all pick one move.
    d = make(args=["--little"])
    picks = set()
    for _ in range(12):
        d.send("position startpos")
        d.send("go movetime 100")
        picks.add(d.expect("bestmove").split()[1])
    assert len(picks) > 1
    assert "setoption name MultiPV value 8" in log_lines(fake_log)


# --- Opponent-aware settings (UCI_Opponent) ---------------------------------------

BOT_OPPONENT = "setoption name UCI_Opponent value BOT 2950 computer SomeEngine"
HUMAN_OPPONENT = "setoption name UCI_Opponent value none 1800 human someone"


def test_bot_opponent_uses_bot_style_margin(make, tmp_path):
    # b1c3 (cp 70) is about 2.7% worse than a2a3 (cp 100). With StyleMargin 30 a human game
    # plays the liked b1c3; against a computer BotStyleMargin (default 0) keeps a2a3.
    d = make()
    d.send("setoption name SearchMode value multipv")
    d.send("setoption name StyleMargin value 30")
    d.send(f"setoption name ModelPath value {weights_file(tmp_path / 'w.json', f466=5.0)}")
    d.send(HUMAN_OPPONENT)
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove b1c3"
    d.send(BOT_OPPONENT)
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a3"
    assert any("SomeEngine: computer settings" in line for line in d.seen)


def test_bot_opponent_uses_the_clock_without_caps(make, fake_log):
    d = make()
    d.send("setoption name MaxMoveTime value 300")
    d.send("setoption name OpeningMoveTime value 200")
    d.send(BOT_OPPONENT)
    d.send("position startpos")
    d.send("go wtime 60000 btime 60000")  # vs computer: 60000/20 - 100 = 2900, uncapped
    d.expect("bestmove", timeout=8)
    assert "go movetime 2029" in log_lines(fake_log)  # verify mode: int(2900 * 0.7) = 2029 (float rounding)


def test_ucinewgame_resets_to_human_settings(make, fake_log):
    d = make()
    d.send("setoption name OpeningMoveTime value 200")
    d.send(BOT_OPPONENT)
    d.send("ucinewgame")  # a new game without opponent info: human settings again
    d.send("position startpos")
    d.send("go wtime 60000 btime 60000")
    d.expect("bestmove", timeout=8)
    assert "go movetime 140" in log_lines(fake_log)  # 70% of the 200 ms opening cap


def test_bot_threads_forwarded_only_against_computers(make, fake_log):
    d = make()
    d.send("setoption name Threads value 1")
    d.send("setoption name BotThreads value 2")
    d.send("isready")
    d.expect("readyok")
    d.send(BOT_OPPONENT)
    d.send("isready")
    d.expect("readyok")
    assert wait_for_log(fake_log, "setoption name Threads value 2")
    d.send("ucinewgame")
    d.send("isready")
    d.expect("readyok")
    # back to Threads 1 for the human game (sent again after the BotThreads switch)
    assert wait_for_log(fake_log, "ucinewgame")
    assert log_lines(fake_log).count("setoption name Threads value 1") >= 2


def test_syzygy_path_forwarded_when_set(make, fake_log):
    d = make()
    d.send("setoption name SyzygyPath value /data/syzygy")
    d.send("isready")
    d.expect("readyok")
    assert wait_for_log(fake_log, "setoption name SyzygyPath value /data/syzygy")


def test_relative_syzygy_path_resolved_against_repo(make, fake_log):
    d = make()
    d.send("setoption name SyzygyPath value ./engines/syzygy")
    d.send("isready")
    d.expect("readyok")
    assert wait_for_log(fake_log, f"setoption name SyzygyPath value {REPO / 'engines' / 'syzygy'}")


def test_syzygy_path_not_sent_when_empty(make, fake_log):
    d = make()
    d.send("isready")
    d.expect("readyok")
    assert not any("SyzygyPath" in line for line in log_lines(fake_log))


def test_little_davinci_keeps_style_against_bots(tmp_path):
    d = Driver(cwd=tmp_path, env=dict(os.environ), args=["--little"])
    try:
        d.send("uci")
        d.expect("uciok")
        options = " ".join(line for line in d.seen if line.startswith("option"))
        assert "option name BotStyleMargin type spin default 100" in options
        assert "option name BotBookMargin type spin default 100" in options
    finally:
        d.close()


def test_single_legal_move_is_instant(make, fake_log):
    d = make()
    # After 1. e4 f6 2. Qh5+ Black's only legal move is g6.
    d.send("position startpos moves e2e4 f7f6 d1h5")
    d.send("go wtime 60000 btime 60000")
    assert d.expect("bestmove") == "bestmove g7g6"
    assert not any(line.startswith("go") for line in log_lines(fake_log))


def test_base_engine_crash_still_answers(make):
    d = make(mode="crash")
    d.send("position startpos")
    d.send("go movetime 300")
    assert legal(chess.STARTING_FEN, d.expect("bestmove").split()[1])
    # The next search restarts the base engine (which crashes again) and still answers.
    d.send("position startpos moves e2e4")
    d.send("go movetime 300")
    after_e4 = chess.Board()
    after_e4.push_uci("e2e4")
    assert legal(after_e4, d.expect("bestmove").split()[1])


def test_illegal_base_move_falls_back_to_top_line(make):
    d = make(mode="illegal")
    d.send("setoption name StyleOff value true")
    d.send("position startpos")
    d.send("go movetime 300")
    assert d.expect("bestmove") == "bestmove a2a3"  # multipv 1 line, not Fake's illegal e2e5


def test_hanging_base_engine_times_out(make):
    d = make(mode="hang")
    d.send("position startpos")
    start = time.time()
    d.send("go movetime 300")
    assert legal(chess.STARTING_FEN, d.expect("bestmove", timeout=10).split()[1])
    assert time.time() - start < 5


def test_infinite_until_stop(make):
    d = make()
    d.send("position startpos")
    d.send("go infinite")
    d.expect("info multipv")
    time.sleep(0.3)
    assert not any(line.startswith("bestmove") for line in d.seen)
    d.send("stop")
    assert d.expect("bestmove") == "bestmove a2a3"


def test_isready_during_search(make):
    d = make()
    d.send("position startpos")
    d.send("go infinite")
    d.expect("info multipv")
    d.send("isready")
    d.expect("readyok", timeout=2)
    d.send("stop")
    d.expect("bestmove")


def test_bad_position_does_not_crash(make):
    d = make()
    d.send("position startpos moves e2e5")
    d.send("isready")
    d.expect("readyok")
    d.send("position startpos")
    d.send("go movetime 300")
    d.expect("bestmove")


def test_quit_exits_promptly(make):
    d = make()
    d.send("position startpos")
    d.send("go infinite")
    d.expect("info multipv")
    d.send("quit")
    assert d.proc.wait(timeout=3) == 0


def test_missing_base_engine_still_answers(tmp_path, fake_log):
    d = start(tmp_path, fake_log, engine=tmp_path / "does-not-exist")
    try:
        d.send("position startpos")
        d.send("go movetime 300")
        assert legal(chess.STARTING_FEN, d.expect("bestmove").split()[1])
        assert any("does-not-exist" in line for line in d.seen if line.startswith("info string"))
    finally:
        d.close()


# --- Real Patricia -------------------------------------------------------------

needs_patricia = pytest.mark.skipif(not PATRICIA.exists(), reason="engines/patricia not built")


@needs_patricia
def test_real_patricia_default_path(tmp_path):
    # No BaseEnginePath set: the default ./engines/patricia resolves against the repo.
    d = Driver(cwd=tmp_path, env=dict(os.environ))
    try:
        d.send("uci")
        d.expect("uciok")
        d.send("isready")
        d.expect("readyok")
        for moves in ["", " moves e2e4 e7e5", " moves d2d4 g8f6 c2c4 e7e6"]:
            board = chess.Board()
            for uci in moves.split()[1:]:
                board.push_uci(uci)
            d.send("position startpos" + moves)
            d.send("go wtime 10000 btime 10000 winc 100 binc 100")
            assert legal(board, d.expect("bestmove").split()[1])
        assert any(line.startswith("info multipv 1") for line in d.seen)
    finally:
        d.close()

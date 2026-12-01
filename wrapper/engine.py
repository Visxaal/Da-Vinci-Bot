"""DaVinci: the UCI engine a GUI or lichess-bot talks to (DESIGN.md section 6).

DaVinci asks Patricia for its top `Candidates` moves, drops those more than `StyleMargin`
worse in win probability than the best, and plays the one the style model likes most
(wrapper/select.py). With StyleOff it plays Patricia's own move.

Threads: the main thread reads commands from stdin. Each `go` runs in a search thread,
so `stop`, `isready` and `quit` are handled while the base engine is thinking.
"""

import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import chess
import numpy as np

from style.model import WeightsError, load_weights
from wrapper.base_engine import BaseEngine, BaseEngineError, SearchResult
from wrapper.select import choose_move
from wrapper.timeman import search_time_ms
from wrapper.uci_parse import Candidate, parse_go, parse_position, parse_setoption

REPO_ROOT = Path(__file__).resolve().parent.parent
FULL_STRENGTH = 21  # Patricia's Skill_Level; lower values switch it to "human" mode
# Patricia subtracts its own Move_Overhead (default 50 ms) from every movetime. DaVinci's
# MoveOverhead already covers the delay, so keep Patricia's small.
BASE_MOVE_OVERHEAD_MS = 10


@dataclass
class Option:
    name: str
    kind: str  # spin | check | string
    default: object
    min: int | None = None
    max: int | None = None

    def uci_line(self) -> str:
        default = str(self.default).lower() if self.kind == "check" else self.default
        line = f"option name {self.name} type {self.kind} default {default}"
        if self.kind == "spin":
            line += f" min {self.min} max {self.max}"
        return line

    def parse(self, value: str | None):
        """Convert a setoption value. Raises ValueError if it's invalid."""
        if self.kind == "check":
            if value is None or value.lower() not in ("true", "false"):
                raise ValueError(f"{self.name} must be true or false")
            return value.lower() == "true"
        if self.kind == "spin":
            return max(self.min, min(self.max, int(value)))
        return "" if value is None else value


OPTIONS = [
    Option("BaseEnginePath", "string", "./engines/patricia"),
    Option("ModelPath", "string", "./style/weights.json"),
    Option("Candidates", "spin", 5, 1, 8),
    Option("StyleMargin", "spin", 15, 0, 100),
    Option("StyleOff", "check", False),
    Option("MoveOverhead", "spin", 100, 0, 5000),
    Option("Hash", "spin", 32, 1, 131072),  # forwarded to the base engine
    Option("Threads", "spin", 1, 1, 1024),  # forwarded to the base engine
]
FORWARDED = ("Hash", "Threads")


def resolve_path(value: str) -> Path:
    """Relative paths are relative to the repo, not to wherever the GUI starts us."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else REPO_ROOT / path


def describe(candidates: list[Candidate]) -> str:
    def score(c: Candidate) -> str:
        return f"mate {c.mate}" if c.mate is not None else f"cp {c.cp}"

    return ", ".join(f"{c.multipv}:{c.move} {score(c)} d{c.depth}" for c in candidates) or "none"


class DaVinci:
    def __init__(self, out=sys.stdout):
        self.out = out
        self.out_lock = threading.Lock()
        self.options = {opt.name: opt for opt in OPTIONS}
        self.values = {opt.name: opt.default for opt in OPTIONS}
        self.board = chess.Board()
        self.position_cmd = "position startpos"
        self.base: BaseEngine | None = None
        self.base_path: Path | None = None
        self.search_thread: threading.Thread | None = None
        self.weights: np.ndarray | None = None
        self.weights_path: Path | None = None

    # --- output ---------------------------------------------------------------

    def send(self, line: str) -> None:
        with self.out_lock:
            self.out.write(line + "\n")
            self.out.flush()

    def note(self, text: str) -> None:
        self.send(f"info string {text}")

    # --- base engine ------------------------------------------------------------

    def ensure_base(self) -> BaseEngine:
        """Start (or restart) the base engine if it isn't running with the configured path."""
        path = resolve_path(self.values["BaseEnginePath"])
        if self.base is not None and self.base.alive and self.base_path == path:
            return self.base
        self.close_base()
        base = BaseEngine(path, on_info=self.send)
        try:
            base.handshake()
            for name in FORWARDED:
                base.set_option(name, self.values[name])
            base.set_option("Skill_Level", FULL_STRENGTH)
            base.set_option("Move_Overhead", BASE_MOVE_OVERHEAD_MS)
            base.isready()
        except BaseEngineError:
            base.quit()
            raise
        self.base, self.base_path = base, path
        return base

    def ensure_weights(self) -> np.ndarray | None:
        """Load the style weights from ModelPath (once per path). None if they can't be loaded."""
        path = resolve_path(self.values["ModelPath"])
        if self.weights_path != path:
            self.weights_path = path
            try:
                self.weights = load_weights(path)
            except (OSError, ValueError, WeightsError) as e:
                self.weights = None
                self.note(f"error: can't load style weights ({e}); playing Patricia's moves")
        return self.weights

    def close_base(self) -> None:
        if self.base is not None:
            self.base.quit()
        self.base = None

    # --- commands ---------------------------------------------------------------

    def searching(self) -> bool:
        return self.search_thread is not None and self.search_thread.is_alive()

    def wait_for_search(self) -> None:
        if self.search_thread is not None:
            self.search_thread.join()
            self.search_thread = None

    def handle(self, line: str) -> bool:
        """Handle one command. Returns False when it's time to exit."""
        line = line.strip()
        if not line:
            return True
        cmd = line.split()[0]

        if cmd == "uci":
            self.send("id name DaVinci")
            self.send("id author Caleb")
            for opt in OPTIONS:
                self.send(opt.uci_line())
            self.send("uciok")
        elif cmd == "isready":
            if not self.searching():
                try:
                    self.ensure_base()
                except BaseEngineError as e:
                    self.note(f"error: {e}")
                if not self.values["StyleOff"]:
                    self.ensure_weights()
            self.send("readyok")
        elif cmd == "setoption":
            self.wait_for_search()
            self.set_option(line)
        elif cmd == "ucinewgame":
            self.wait_for_search()
            if self.base is not None and self.base.alive:
                try:
                    self.base.send("ucinewgame")
                except BaseEngineError:
                    pass
        elif cmd == "position":
            self.wait_for_search()
            try:
                self.board = parse_position(line)
                self.position_cmd = line
            except ValueError as e:
                self.note(f"error: bad position command ({e}); keeping the previous position")
        elif cmd == "go":
            self.wait_for_search()
            self.search_thread = threading.Thread(target=self.search, args=(line,), daemon=True)
            self.search_thread.start()
        elif cmd == "stop":
            if self.searching() and self.base is not None:
                self.base.stop()
        elif cmd == "quit":
            if self.searching() and self.base is not None:
                self.base.stop()
            if self.search_thread is not None:
                self.search_thread.join(timeout=2.0)
            self.close_base()
            return False
        return True

    def set_option(self, line: str) -> None:
        parsed = parse_setoption(line)
        if parsed is None:
            self.note(f"error: can't parse {line!r}")
            return
        name, value = parsed
        option = next((opt for opt in OPTIONS if opt.name.lower() == name.lower()), None)
        if option is None:
            self.note(f"unknown option {name!r} ignored")
            return
        try:
            self.values[option.name] = option.parse(value)
        except ValueError as e:
            self.note(f"error: bad value for {option.name}: {e}")
            return
        if option.name in FORWARDED and self.base is not None and self.base.alive:
            try:
                self.base.set_option(option.name, self.values[option.name])
            except BaseEngineError as e:
                self.note(f"error: {e}")

    # --- search -------------------------------------------------------------------

    def search(self, go_line: str) -> None:
        board = self.board.copy()
        legal = list(board.legal_moves)
        if not legal:
            self.note("no legal moves")
            self.send("bestmove 0000")
            return
        if len(legal) == 1:
            self.note(f"only one legal move: {legal[0].uci()}")
            self.send(f"bestmove {legal[0].uci()}")
            return

        go = parse_go(go_line)
        budget_ms = search_time_ms(go, board.turn, self.values["MoveOverhead"])
        if budget_ms is not None:
            go_cmd = f"go movetime {budget_ms}"
        elif go.depth is not None:
            go_cmd = f"go depth {go.depth}"
        elif go.nodes is not None:
            go_cmd = f"go nodes {go.nodes}"
        else:
            go_cmd = "go infinite"

        result: SearchResult | None = None
        try:
            base = self.ensure_base()
            base.set_multipv(1 if self.values["StyleOff"] else self.values["Candidates"])
            result = base.search(self.position_cmd, go_cmd, budget_ms)
        except BaseEngineError as e:
            self.note(f"error: {e}; falling back")
            self.close_base()

        move, reason = self.choose(board, result)
        patricia = result.bestmove if result else "none"
        self.note(f"patricia {patricia} | played {move} | {reason}")
        self.send(f"bestmove {move}")

    def choose(self, board: chess.Board, result: SearchResult | None) -> tuple[str, str]:
        """The style choice among Patricia's candidates. With StyleOff (or no weights), play
        Patricia's move. If that's missing or illegal, fall back to its best legal MultiPV line,
        and failing that to any legal move."""
        if result is not None and not self.values["StyleOff"]:
            weights = self.ensure_weights()
            if weights is not None:
                choice = choose_move(board, result.ranked(), weights, self.values["StyleMargin"])
                if choice is not None:
                    return choice.move, choice.reason

        def is_legal(uci: str | None) -> bool:
            try:
                return uci is not None and chess.Move.from_uci(uci) in board.legal_moves
            except ValueError:
                return False

        if result is not None:
            if is_legal(result.bestmove):
                return result.bestmove, f"passthrough; candidates {describe(result.ranked())}"
            for candidate in result.ranked():
                if is_legal(candidate.move):
                    return candidate.move, "fallback: base engine move missing or illegal"
        return next(iter(board.legal_moves)).uci(), "fallback: no usable base engine result"


def main() -> int:
    engine = DaVinci()
    while True:
        line = sys.stdin.readline()
        if not line:  # stdin closed: treat as quit
            engine.handle("quit")
            return 0
        if not engine.handle(line):
            return 0

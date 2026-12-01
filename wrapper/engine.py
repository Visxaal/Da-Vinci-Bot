"""DaVinci: the UCI engine a GUI or lichess-bot talks to (DESIGN.md section 6).

Two search modes (DESIGN.md section 6 and 13):
  verify   (DaVinci) Patricia searches one line for most of the time. The style model's
           favourite moves are then checked with short searches of the position after
           each, so the main search keeps nearly its full depth.
  multipv  (Little DaVinci) Patricia reports its top `Candidates` lines in one search.
Either way, candidates more than `StyleMargin` worse in win probability than the best are
dropped, and the style model picks among the rest (wrapper/select.py). StyleOff plays
Patricia's own move.

Threads: the main thread reads commands from stdin. Each `go` runs in a search thread,
so `stop`, `isready` and `quit` are handled while the base engine is thinking.
"""

import random
import sys
import threading
from dataclasses import dataclass, replace
from pathlib import Path

import chess
import numpy as np

from style.model import WeightsError, load_weights
from wrapper.base_engine import BaseEngine, BaseEngineError, SearchResult
from wrapper.select import choose_move, from_reply, style_checks
from wrapper.timeman import PANIC_SEARCH_MS, search_time_ms
from wrapper.uci_parse import Candidate, append_move, parse_go, parse_position, parse_setoption

REPO_ROOT = Path(__file__).resolve().parent.parent
FULL_STRENGTH = 21  # Patricia's Skill_Level; lower values switch it to "human" mode
# Patricia subtracts its own Move_Overhead (default 50 ms) from every movetime. DaVinci's
# MoveOverhead already covers the delay, so keep Patricia's small.
BASE_MOVE_OVERHEAD_MS = 10
MAIN_SEARCH_SHARE = 0.7  # verify mode: share of the budget for Patricia's main search


@dataclass
class Option:
    name: str
    kind: str  # spin | check | string | combo
    default: object
    min: int | None = None
    max: int | None = None
    choices: tuple[str, ...] = ()

    def uci_line(self) -> str:
        default = str(self.default).lower() if self.kind == "check" else self.default
        line = f"option name {self.name} type {self.kind} default {default}"
        if self.kind == "spin":
            line += f" min {self.min} max {self.max}"
        if self.kind == "combo":
            line += "".join(f" var {choice}" for choice in self.choices)
        return line

    def parse(self, value: str | None):
        """Convert a setoption value. Raises ValueError if it's invalid."""
        if self.kind == "check":
            if value is None or value.lower() not in ("true", "false"):
                raise ValueError(f"{self.name} must be true or false")
            return value.lower() == "true"
        if self.kind == "spin":
            return max(self.min, min(self.max, int(value)))
        if self.kind == "combo":
            for choice in self.choices:
                if value is not None and value.lower() == choice.lower():
                    return choice
            raise ValueError(f"{self.name} must be one of {', '.join(self.choices)}")
        return "" if value is None else value


OPTIONS = [
    Option("BaseEnginePath", "string", "./engines/patricia"),
    Option("ModelPath", "string", "./style/weights.json"),
    Option("Candidates", "spin", 5, 1, 16),
    Option("StyleMargin", "spin", 15, 0, 1000),  # tenths of a percent of win probability
    Option("StyleTemperature", "spin", 0, 0, 300),  # hundredths; 0 = always the style favourite
    Option("StyleOff", "check", False),
    Option("SearchMode", "combo", "verify", choices=("verify", "multipv")),
    Option("StyleChecks", "spin", 2, 0, 8),  # verify mode: style favourites to check
    Option("MoveOverhead", "spin", 100, 0, 5000),
    Option("Hash", "spin", 32, 1, 131072),  # forwarded to the base engine
    Option("Threads", "spin", 1, 1, 1024),  # forwarded to the base engine
]
FORWARDED = ("Hash", "Threads")

# Engine identities. Little DaVinci samples your moves from a much wider set, mistakes included.
PROFILES = {
    "davinci": {"name": "DaVinci", "defaults": {}},
    "little": {
        "name": "Little DaVinci",
        "defaults": {"Candidates": 8, "StyleMargin": 100, "StyleTemperature": 100, "SearchMode": "multipv"},
    },
}


def resolve_path(value: str) -> Path:
    """Relative paths are relative to the repo, not to wherever the GUI starts us."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else REPO_ROOT / path


def describe(candidates: list[Candidate]) -> str:
    def score(c: Candidate) -> str:
        return f"mate {c.mate}" if c.mate is not None else f"cp {c.cp}"

    return ", ".join(f"{c.multipv}:{c.move} {score(c)} d{c.depth}" for c in candidates) or "none"


class DaVinci:
    def __init__(self, out=sys.stdout, profile: str = "davinci"):
        self.out = out
        self.out_lock = threading.Lock()
        self.name = PROFILES[profile]["name"]
        overrides = PROFILES[profile]["defaults"]
        self.option_list = [replace(opt, default=overrides.get(opt.name, opt.default)) for opt in OPTIONS]
        self.options = {opt.name: opt for opt in self.option_list}
        self.values = {opt.name: opt.default for opt in self.option_list}
        self.rng = random.Random()
        self.stop_requested = False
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
            self.send(f"id name {self.name}")
            self.send("id author Caleb")
            for opt in self.option_list:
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
            self.stop_requested = False
            self.search_thread = threading.Thread(target=self.search, args=(line,), daemon=True)
            self.search_thread.start()
        elif cmd == "stop":
            self.stop_requested = True
            if self.searching() and self.base is not None:
                self.base.stop()
        elif cmd == "quit":
            self.stop_requested = True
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
        option = next((opt for opt in self.option_list if opt.name.lower() == name.lower()), None)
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
        checked: list[Candidate] = []
        style_on = not self.values["StyleOff"]
        verify = (style_on and self.values["SearchMode"] == "verify" and budget_ms is not None
                  and self.values["StyleChecks"] > 0 and self.ensure_weights() is not None)
        try:
            base = self.ensure_base()
            if verify:
                main_ms = max(PANIC_SEARCH_MS, int(budget_ms * MAIN_SEARCH_SHARE))
                base.set_multipv(1)
                result = base.search(self.position_cmd, f"go movetime {main_ms}", main_ms)
                checked = self.verify(base, board, result, budget_ms - main_ms)
            else:
                base.set_multipv(self.values["Candidates"] if style_on else 1)
                result = base.search(self.position_cmd, go_cmd, budget_ms)
        except BaseEngineError as e:
            self.note(f"error: {e}; falling back")
            self.close_base()

        move, reason = self.choose(board, result, checked)
        patricia = result.bestmove if result else "none"
        self.note(f"patricia {patricia} | played {move} | {reason}")
        self.send(f"bestmove {move}")

    def verify(self, base: BaseEngine, board: chess.Board, result: SearchResult, remaining_ms: int) -> list[Candidate]:
        """Check the style model's favourite moves (other than Patricia's) with a short search
        of the position after each. Returns them as candidates from my point of view."""
        if self.stop_requested or result.bestmove is None:
            return []
        moves = style_checks(board, self.weights, exclude=result.bestmove, count=self.values["StyleChecks"])
        if not moves:
            return []
        each_ms = max(PANIC_SEARCH_MS, remaining_ms // len(moves))
        checked = []
        for uci in moves:
            if self.stop_requested:
                break
            after = board.copy(stack=False)
            after.push_uci(uci)
            if after.is_checkmate():
                checked.append(Candidate(0, 0, uci, None, 1))
                continue
            if after.is_game_over(claim_draw=False):
                checked.append(Candidate(0, 0, uci, 0, None))
                continue
            reply = base.search(append_move(self.position_cmd, uci), f"go movetime {each_ms}", each_ms,
                                forward_info=False)
            ranked = reply.ranked()
            if ranked:
                checked.append(from_reply(uci, ranked[0]))
        return checked

    def choose(self, board: chess.Board, result: SearchResult | None,
               checked: list[Candidate] | None = None) -> tuple[str, str]:
        """The style choice among Patricia's candidates. With StyleOff (or no weights), play
        Patricia's move. If that's missing or illegal, fall back to its best legal MultiPV line,
        and failing that to any legal move."""
        if result is not None and not self.values["StyleOff"]:
            weights = self.ensure_weights()
            if weights is not None:
                candidates = result.ranked()[:1] + checked if checked else result.ranked()
                choice = choose_move(board, candidates, weights, self.values["StyleMargin"],
                                     self.values["StyleTemperature"] / 100, self.rng)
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


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    engine = DaVinci(profile="little" if "--little" in argv else "davinci")
    while True:
        line = sys.stdin.readline()
        if not line:  # stdin closed: treat as quit
            engine.handle("quit")
            return 0
        if not engine.handle(line):
            return 0

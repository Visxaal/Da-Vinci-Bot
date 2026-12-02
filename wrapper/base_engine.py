"""Runs the base engine (Patricia) as a subprocess and talks UCI to it.

A reader thread puts every line the engine prints onto a queue, so a search can
wait with a deadline and DaVinci never hangs on a stuck or crashed engine.
"""

import queue
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from wrapper.uci_parse import Candidate, parse_info

HANDSHAKE_TIMEOUT_S = 10.0
SEARCH_GRACE_S = 1.0  # after the budget runs out, wait this long, then send stop
STOP_GRACE_S = 1.0  # after stop, wait this long for bestmove before giving up
QUIT_TIMEOUT_S = 1.0


class BaseEngineError(RuntimeError):
    """The base engine failed to start, crashed, or stopped answering."""


@dataclass
class SearchResult:
    bestmove: str | None
    candidates: dict[int, Candidate] = field(default_factory=dict)  # latest exact line per multipv index

    def ranked(self) -> list[Candidate]:
        return [self.candidates[k] for k in sorted(self.candidates)]


class BaseEngine:
    def __init__(self, path: str | Path, on_info: Callable[[str], None] = lambda line: None):
        self.path = str(path)
        self.on_info = on_info
        self.options: set[str] = set()  # option names the engine advertises (lowercase)
        self.multipv: int | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._send_lock = threading.Lock()
        try:
            self.proc = subprocess.Popen(
                [self.path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
            )
        except OSError as e:
            raise BaseEngineError(f"can't start base engine {self.path}: {e}") from e
        threading.Thread(target=self._read, daemon=True).start()

    # --- low level -----------------------------------------------------------

    def _read(self) -> None:
        for line in self.proc.stdout:
            self._lines.put(line.rstrip("\r\n"))
        self._lines.put(None)  # EOF: the engine exited

    def send(self, command: str) -> None:
        try:
            with self._send_lock:  # the search thread and the main thread (stop) both send
                self.proc.stdin.write(command + "\n")
                self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as e:
            raise BaseEngineError(f"base engine is not accepting input: {e}") from e

    def _next_line(self, timeout: float | None) -> str:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError from None
        if line is None:
            self._lines.put(None)  # keep reporting EOF to later callers
            raise BaseEngineError(f"base engine exited (code {self.proc.poll()})")
        return line

    def _wait_for(self, prefix: str, timeout: float) -> list[str]:
        deadline = time.monotonic() + timeout
        seen = []
        while True:
            try:
                line = self._next_line(max(0.0, deadline - time.monotonic()))
            except TimeoutError:
                raise BaseEngineError(f"base engine didn't send {prefix!r} within {timeout:.0f}s") from None
            seen.append(line)
            if line.startswith(prefix):
                return seen

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    # --- UCI -----------------------------------------------------------------

    def handshake(self) -> None:
        self.send("uci")
        for line in self._wait_for("uciok", HANDSHAKE_TIMEOUT_S):
            if line.startswith("option name "):
                name = line[len("option name "):].split(" type ")[0]
                self.options.add(name.lower())

    def isready(self) -> None:
        self.send("isready")
        self._wait_for("readyok", HANDSHAKE_TIMEOUT_S)

    def set_option(self, name: str, value) -> None:
        """Send an option only if the engine advertises it."""
        if name.lower() in self.options:
            self.send(f"setoption name {name} value {value}")

    def set_multipv(self, k: int) -> None:
        if self.multipv != k:
            self.set_option("MultiPV", k)
            self.multipv = k

    def search(self, position_cmd: str, go_cmd: str, budget_ms: int | None, forward_info: bool = True) -> SearchResult:
        """Run one search and return Patricia's bestmove and its MultiPV lines.
        Every info line is passed to on_info as it arrives (unless forward_info is False). With a budget, a search that
        runs long gets a stop; one that still doesn't answer raises BaseEngineError."""
        self.send(position_cmd)
        self.send(go_cmd)
        result = SearchResult(bestmove=None)
        deadline = None if budget_ms is None else time.monotonic() + budget_ms / 1000 + SEARCH_GRACE_S
        stop_sent = False

        while True:
            timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                line = self._next_line(timeout)
            except TimeoutError:
                if stop_sent:
                    raise BaseEngineError("base engine didn't answer stop") from None
                self.send("stop")
                stop_sent = True
                deadline = time.monotonic() + STOP_GRACE_S
                continue

            if line.startswith("info"):
                if forward_info:
                    self.on_info(line)
                candidate = parse_info(line)
                if candidate is not None:
                    result.candidates[candidate.multipv] = candidate
            elif line.startswith("bestmove"):
                parts = line.split()
                result.bestmove = parts[1] if len(parts) > 1 else None
                return result

    def stop(self) -> None:
        try:
            self.send("stop")
        except BaseEngineError:
            pass

    def quit(self) -> None:
        try:
            self.send("quit")
            self.proc.wait(timeout=QUIT_TIMEOUT_S)
        except (BaseEngineError, subprocess.TimeoutExpired):
            pass
        if self.alive:
            self.proc.kill()
            self.proc.wait()

"""Parsing for the UCI commands DaVinci receives and the info lines the base engine sends."""

import re
from dataclasses import dataclass

import chess


@dataclass(frozen=True)
class GoParams:
    wtime: int | None = None
    btime: int | None = None
    winc: int | None = None
    binc: int | None = None
    movestogo: int | None = None
    movetime: int | None = None
    depth: int | None = None
    nodes: int | None = None
    infinite: bool = False


_GO_INT_FIELDS = {"wtime", "btime", "winc", "binc", "movestogo", "movetime", "depth", "nodes"}


def parse_go(command: str) -> GoParams:
    """Parse `go ...`. Unknown tokens (ponder, searchmoves, ...) are ignored. Negative clocks become 0."""
    tokens = command.split()[1:]
    values: dict = {}
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in _GO_INT_FIELDS and i + 1 < len(tokens):
            try:
                values[token] = max(0, int(tokens[i + 1]))
            except ValueError:
                pass
            i += 2
            continue
        if token == "infinite":
            values["infinite"] = True
        i += 1
    return GoParams(**values)


def parse_position(command: str) -> chess.Board:
    """Parse `position startpos|fen <fen> [moves ...]` into a board with full move history.
    Raises ValueError for anything malformed or illegal."""
    tokens = command.split()
    if len(tokens) < 2:
        raise ValueError("position: missing startpos or fen")
    if "moves" in tokens:
        split = tokens.index("moves")
        setup, moves = tokens[1:split], tokens[split + 1:]
    else:
        setup, moves = tokens[1:], []

    if setup == ["startpos"]:
        board = chess.Board()
    elif setup and setup[0] == "fen" and len(setup) > 1:
        board = chess.Board(" ".join(setup[1:]))  # raises ValueError if invalid
    else:
        raise ValueError(f"position: can't parse {' '.join(setup)!r}")

    for uci in moves:
        move = chess.Move.from_uci(uci)  # raises ValueError (InvalidMoveError) if malformed
        if move not in board.legal_moves:
            raise ValueError(f"position: illegal move {uci} in {board.fen()}")
        board.push(move)
    return board


def append_move(position_cmd: str, uci: str) -> str:
    """`position ...` command for the position after one more move."""
    if "moves" in position_cmd.split():
        return f"{position_cmd} {uci}"
    return f"{position_cmd} moves {uci}"


_SETOPTION_RE = re.compile(r"setoption\s+name\s+(.+?)(?:\s+value\s+(.*))?\s*$", re.IGNORECASE)


def parse_setoption(command: str) -> tuple[str, str | None] | None:
    """`setoption name <name> [value <value>]` -> (name, value). Names and values may contain spaces."""
    match = _SETOPTION_RE.match(command.strip())
    if match is None:
        return None
    return match.group(1).strip(), match.group(2)


@dataclass(frozen=True)
class Candidate:
    """One completed MultiPV line from the base engine."""

    multipv: int
    depth: int
    move: str  # first move of the pv, in UCI notation
    cp: int | None  # centipawns from the side to move, or None if mate
    mate: int | None  # moves to mate (negative = getting mated), or None


def parse_info(line: str) -> Candidate | None:
    """Parse an `info` line into a Candidate. Returns None for anything that isn't a complete,
    exact scored line with a pv (bound lines, currmove lines, strings, ...)."""
    tokens = line.split()
    if not tokens or tokens[0] != "info" or "string" in tokens:
        return None
    if "lowerbound" in tokens or "upperbound" in tokens:
        return None
    if "score" not in tokens or "pv" not in tokens:
        return None
    pv_at = tokens.index("pv")
    if pv_at + 1 >= len(tokens):
        return None

    def int_after(key, default=None):
        if key in tokens[:pv_at]:
            at = tokens.index(key)
            try:
                return int(tokens[at + 1])
            except (IndexError, ValueError):
                return default
        return default

    score_at = tokens.index("score")
    kind = tokens[score_at + 1] if score_at + 2 < len(tokens) else None
    try:
        value = int(tokens[score_at + 2])
    except (IndexError, ValueError):
        return None
    if kind not in ("cp", "mate"):
        return None

    return Candidate(
        multipv=int_after("multipv", 1),
        depth=int_after("depth", 0),
        move=tokens[pv_at + 1],
        cp=value if kind == "cp" else None,
        mate=value if kind == "mate" else None,
    )

"""How long DaVinci lets the base engine think (DESIGN.md section 6, step 2)."""

import chess

from wrapper.uci_parse import GoParams

MOVES_LEFT_GUESS = 30  # assume the game lasts about 30 more of my moves
INCREMENT_SHARE = 0.8  # spend most of each increment
MAX_CLOCK_SHARE = 0.5  # never spend more than half the remaining clock on one move
MIN_SEARCH_MS = 50
PANIC_CLOCK_MS = 2000  # under this, allow searches as short as PANIC_SEARCH_MS
PANIC_SEARCH_MS = 10


def search_time_ms(go: GoParams, color: chess.Color, overhead_ms: int,
                   moves_left: int = MOVES_LEFT_GUESS) -> int | None:
    """Milliseconds to give the base engine, after subtracting `overhead_ms` for the second
    process and Python. `moves_left` is the assumed number of moves still to play (a lower
    value spends more time per move). None means no clock applies (infinite, depth or nodes)."""
    if go.movetime is not None:
        return max(PANIC_SEARCH_MS, go.movetime - overhead_ms)

    remaining = go.wtime if color == chess.WHITE else go.btime
    if remaining is None:
        return None
    increment = (go.winc if color == chess.WHITE else go.binc) or 0
    moves_left = min(go.movestogo, moves_left) if go.movestogo else moves_left

    budget = min(remaining / moves_left + INCREMENT_SHARE * increment, remaining * MAX_CLOCK_SHARE)
    floor = MIN_SEARCH_MS if remaining >= PANIC_CLOCK_MS else PANIC_SEARCH_MS
    return int(max(budget - overhead_ms, floor))

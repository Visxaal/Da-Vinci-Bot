"""Load my exported PGN and write normalized games to JSONL.

Usage:
    python -m data.load_pgn data/raw/games.pgn --out data/games.jsonl [--include-bullet]
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import chess.pgn

MY_NAMES = {"themetandmodern", "vou6"}

SITES = {"Chess.com": "chesscom", "Lichess": "lichess"}

# "Rated Blitz Game", "Unrated Bullet Game", ... (any letter case)
EVENT_RE = re.compile(r"(rated|unrated) (bullet|blitz|rapid|daily) game", re.IGNORECASE)

# Result header -> result from White's point of view.
WHITE_RESULTS = {"1-0": "W", "0-1": "L", "1/2-1/2": "D"}
FLIP_RESULT = {"W": "L", "L": "W", "D": "D"}


class SkipGame(Exception):
    """Raised by normalize_game when a game should not be used. str(e) is the reason."""


def parse_event(event: str) -> tuple[bool, str] | None:
    """Return (rated, time_class) for an Event header, or None if it isn't one we recognize."""
    match = EVENT_RE.fullmatch(event.strip())
    if match is None:
        return None
    rated, time_class = match.groups()
    return rated.lower() == "rated", time_class.lower()


def normalize_game(
    game: chess.pgn.Game,
    my_names: set[str] = MY_NAMES,
    include_bullet: bool = False,
) -> dict:
    """Turn one game into a record, or raise SkipGame with the reason it's skipped."""
    headers = game.headers

    if game.errors:
        raise SkipGame("parse_error")

    parsed = parse_event(headers.get("Event", ""))
    if parsed is None:
        raise SkipGame("bad_event")
    rated, time_class = parsed
    if not rated:
        raise SkipGame("not_rated")
    if time_class == "daily" or (time_class == "bullet" and not include_bullet):
        raise SkipGame("excluded_time_class")

    if "FEN" in headers or "SetUp" in headers:
        raise SkipGame("custom_start")
    if headers.get("Variant", "Standard") != "Standard":
        raise SkipGame("variant")

    if headers.get("White", "").lower() in my_names:
        my_color = "white"
    elif headers.get("Black", "").lower() in my_names:
        my_color = "black"
    else:
        raise SkipGame("not_me")

    result = WHITE_RESULTS.get(headers.get("Result", "*"))
    if result is None:
        raise SkipGame("no_result")
    if my_color == "black":
        result = FLIP_RESULT[result]

    board = game.board()
    san_moves = []
    for move in game.mainline_moves():
        san_moves.append(board.san(move))
        board.push(move)

    return {
        "src": SITES.get(headers.get("Site", ""), headers.get("Site", "").lower()),
        "time_class": time_class,
        "my_color": my_color,
        "result": result,
        "termination": headers.get("Termination", ""),
        "date": f"{headers['UTCDate'].replace('.', '-')}T{headers['UTCTime']}Z",
        "link": headers.get("GameLink", ""),
        "san_moves": san_moves,
    }


def load_games(path: str | Path, include_bullet: bool = False) -> tuple[list[dict], Counter]:
    """Read every game in a PGN file. Return kept records (in file order) and skip-reason counts."""
    records = []
    skips = Counter()
    # utf-8-sig drops a byte-order mark if the export has one.
    with open(path, encoding="utf-8-sig") as f:
        while (game := chess.pgn.read_game(f)) is not None:
            try:
                records.append(normalize_game(game, include_bullet=include_bullet))
            except SkipGame as reason:
                skips[str(reason)] += 1
    return records, skips


def print_summary(records: list[dict], skips: Counter) -> None:
    print(f"Kept {len(records)} games, skipped {sum(skips.values())}.")
    print()
    print(f"{'site':<10}{'class':<8}{'W':>6}{'D':>6}{'L':>6}")
    groups = Counter((r["src"], r["time_class"], r["result"]) for r in records)
    for src, time_class in sorted({(s, t) for s, t, _ in groups}):
        w, d, l = (groups[(src, time_class, res)] for res in "WDL")
        print(f"{src:<10}{time_class:<8}{w:>6}{d:>6}{l:>6}")
    print()
    print("Skipped:")
    for reason, count in skips.most_common():
        print(f"  {reason:<22}{count:>6}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Normalize my exported PGN into JSONL.")
    parser.add_argument("pgn", help="exported PGN file, e.g. data/raw/games.pgn")
    parser.add_argument("--out", required=True, help="output JSONL path, e.g. data/games.jsonl")
    parser.add_argument("--include-bullet", action="store_true", help="also keep rated bullet games")
    args = parser.parse_args(argv)

    records, skips = load_games(args.pgn, include_bullet=args.include_bullet)
    with open(args.out, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record) + "\n")

    print_summary(records, skips)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

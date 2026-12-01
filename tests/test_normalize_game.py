"""Task 2: normalize_game in data/load_pgn.py."""

import io

import chess.pgn
import pytest

from data.load_pgn import SkipGame, normalize_game

def make_game(
    event="Rated Blitz Game",
    site="Chess.com",
    white="TheMetAndModern",
    black="opponent",
    result="1-0",
    moves="1. e4 e5 2. Nf3",
    termination="TheMetAndModern won by resignation",
    link="https://www.chess.com/game/live/1",
    extra_headers=None,
):
    """Build a chess.pgn.Game from headers and a move string, like one game of the export."""
    headers = {
        "Event": event,
        "Site": site,
        "Date": "2017.09.14",
        "Round": "-",
        "White": white,
        "Black": black,
        "Result": result,
        "UTCDate": "2017.09.14",
        "UTCTime": "08:22:10",
        "Termination": termination,
        "Platform": site,
        "GameLink": link,
    }
    headers.update(extra_headers or {})
    text = "".join(f'[{k} "{v}"]\n' for k, v in headers.items())
    text += f"\n{moves} {result}\n"
    return chess.pgn.read_game(io.StringIO(text))


def test_rated_blitz_white_win():
    assert normalize_game(make_game()) == {
        "src": "chesscom",
        "time_class": "blitz",
        "my_color": "white",
        "result": "W",
        "termination": "TheMetAndModern won by resignation",
        "date": "2017-09-14T08:22:10Z",
        "link": "https://www.chess.com/game/live/1",
        "san_moves": ["e4", "e5", "Nf3"],
    }


def test_lichess_black_loss():
    game = make_game(
        site="Lichess",
        white="someone",
        black="vou6",
        result="1-0",
        termination="Normal",
        extra_headers={"Variant": "Standard"},
    )
    record = normalize_game(game)
    assert record["src"] == "lichess"
    assert record["my_color"] == "black"
    assert record["result"] == "L"


def test_black_win():
    record = normalize_game(make_game(white="someone", black="TheMetAndModern", result="0-1"))
    assert record["my_color"] == "black"
    assert record["result"] == "W"


def test_draw():
    assert normalize_game(make_game(result="1/2-1/2"))["result"] == "D"


def test_rapid_time_class():
    assert normalize_game(make_game(event="Rated Rapid Game"))["time_class"] == "rapid"


def test_my_color_case_insensitive():
    assert normalize_game(make_game(white="THEMETANDMODERN"))["my_color"] == "white"


def test_substring_name_not_me():
    with pytest.raises(SkipGame) as excinfo:
        normalize_game(make_game(white="vou66", black="someone"))
    assert str(excinfo.value) == "not_me"


def test_skip_unfinished():
    with pytest.raises(SkipGame) as excinfo:
        normalize_game(make_game(result="*"))
    assert str(excinfo.value) == "no_result"


@pytest.mark.parametrize(
    "kwargs, reason",
    [
        ({"moves": "1. e4 e5 2. Ke3"}, "parse_error"),
        ({"event": "Unrated Blitz Game"}, "not_rated"),
        ({"event": "Live Chess"}, "bad_event"),
        ({"event": "Rated Bullet Game"}, "excluded_time_class"),
        ({"event": "Rated Daily Game"}, "excluded_time_class"),
        (
            {
                "moves": "1. e4",
                "extra_headers": {"SetUp": "1", "FEN": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/4KBN1 w kq - 0 1"},
            },
            "custom_start",
        ),
        ({"moves": "1. e4", "extra_headers": {"Variant": "Chess960"}}, "variant"),
        ({"white": "alice", "black": "bob"}, "not_me"),
        ({"result": "*"}, "no_result"),
    ],
)
def test_skip_reasons(kwargs, reason):
    with pytest.raises(SkipGame) as excinfo:
        normalize_game(make_game(**kwargs))
    assert str(excinfo.value) == reason


def test_unrated_bullet_reports_not_rated():
    # Checks run in a fixed order: rating status is checked before time class.
    with pytest.raises(SkipGame) as excinfo:
        normalize_game(make_game(event="Unrated Bullet Game"))
    assert str(excinfo.value) == "not_rated"


def test_include_bullet():
    record = normalize_game(make_game(event="Rated Bullet Game"), include_bullet=True)
    assert record["time_class"] == "bullet"


def test_include_bullet_still_skips_daily():
    with pytest.raises(SkipGame) as excinfo:
        normalize_game(make_game(event="Rated Daily Game"), include_bullet=True)
    assert str(excinfo.value) == "excluded_time_class"


def test_variant_standard_is_kept():
    record = normalize_game(make_game(extra_headers={"Variant": "Standard"}))
    assert record["result"] == "W"


def test_zero_move_game_kept():
    record = normalize_game(make_game(moves=""))
    assert record["san_moves"] == []


def test_custom_names():
    record = normalize_game(make_game(white="Alice", black="bob"), my_names={"alice"})
    assert record["my_color"] == "white"

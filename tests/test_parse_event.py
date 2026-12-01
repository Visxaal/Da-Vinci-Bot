"""Task 1: parse_event in data/load_pgn.py."""

import pytest

from data.load_pgn import parse_event

@pytest.mark.parametrize(
    "event, expected",
    [
        ("Rated Blitz Game", (True, "blitz")),
        ("Rated Rapid Game", (True, "rapid")),
        ("Unrated Bullet Game", (False, "bullet")),
        ("Rated Daily Game", (True, "daily")),
        ("Unrated Rapid Game", (False, "rapid")),
        ("rated rapid game", (True, "rapid")),  # case-insensitive
    ],
)
def test_parse_event_known(event, expected):
    assert parse_event(event) == expected


@pytest.mark.parametrize("event", ["Live Chess", "", "Rated Game", "Rated Classical Game", "Casual Blitz Game"])
def test_parse_event_unknown_returns_none(event):
    assert parse_event(event) is None

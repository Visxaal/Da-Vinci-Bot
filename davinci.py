#!/usr/bin/env python3
"""DaVinci UCI engine. Load this in a chess GUI (via the `davinci` launcher) or lichess-bot."""

from wrapper.engine import main

if __name__ == "__main__":
    raise SystemExit(main())

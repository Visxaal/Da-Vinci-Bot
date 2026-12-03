#!/bin/sh
# Run one of the bots on Lichess through lichess-bot.
#
#   lichess/run-bot.sh davinci        # DaVinci
#   lichess/run-bot.sh little         # Little DaVinci
#   lichess/run-bot.sh davinci -u     # first time only: upgrade the account to a BOT (irreversible)
#
# The token is read from $LICHESS_BOT_TOKEN, or from ~/.config/davinci-bot/<bot>.token
# (keep that file private: chmod 600). It is never stored in the repo.
# On macOS the bot runs under caffeinate, so the Mac doesn't sleep while it's online.
set -e
BOT="${1:?usage: lichess/run-bot.sh davinci|little [lichess-bot options]}"
shift
REPO="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG="$REPO/lichess/config.$BOT.yml"
[ -f "$CONFIG" ] || { echo "No config for '$BOT' (expected $CONFIG)" >&2; exit 1; }
[ -d "$REPO/lichess-bot" ] || { echo "lichess-bot isn't installed at $REPO/lichess-bot (see lichess/README.md)" >&2; exit 1; }

PY="$REPO/lichess-bot/venv/bin/python"
[ -x "$PY" ] || { echo "lichess-bot has no venv at lichess-bot/venv (see lichess/README.md)" >&2; exit 1; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
  echo "lichess-bot needs Python 3.11 or newer; lichess-bot/venv has $("$PY" --version 2>&1)." >&2
  echo "Rebuild it with a newer Python (see 'Python version' in lichess/README.md)." >&2
  exit 1
}

# The base engine the config asks for must exist, or DaVinci would have nothing to search with.
BASE_REL="$(sed -n 's/^[[:space:]]*BaseEnginePath:[[:space:]]*\([^[:space:]#]*\).*/\1/p' "$CONFIG" | head -1)"
BASE_REL="${BASE_REL:-./engines/patricia}"
case "$BASE_REL" in /*) BASE_ABS="$BASE_REL" ;; *) BASE_ABS="$REPO/${BASE_REL#./}" ;; esac
if [ ! -x "$BASE_ABS" ]; then
  echo "The base engine $BASE_REL isn't built yet. Build it first:" >&2
  case "$BASE_REL" in
    *stockfish*) echo "  tools/build_stockfish.sh" >&2 ;;
    *patricia*)  echo "  tools/build_patricia.sh" >&2 ;;
  esac
  exit 1
fi

if [ -z "$LICHESS_BOT_TOKEN" ]; then
  TOKEN_FILE="$HOME/.config/davinci-bot/${BOT%-server}.token"   # davinci-server uses davinci.token
  [ -r "$TOKEN_FILE" ] || { echo "No token: set LICHESS_BOT_TOKEN or create $TOKEN_FILE" >&2; exit 1; }
  LICHESS_BOT_TOKEN="$(tr -d ' \n' < "$TOKEN_FILE")"
fi
export LICHESS_BOT_TOKEN

cd "$REPO/lichess-bot"
if command -v caffeinate >/dev/null 2>&1; then
  exec caffeinate -i ./venv/bin/python lichess-bot.py --config "$CONFIG" "$@"
fi
exec ./venv/bin/python lichess-bot.py --config "$CONFIG" "$@"

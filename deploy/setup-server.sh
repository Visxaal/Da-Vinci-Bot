#!/usr/bin/env bash
# One-time setup of a Linux server to run the bot 24/7 (tested on Ubuntu 24.04).
# Works on x86_64 and ARM (e.g. Oracle Cloud's free Ampere A1). Safe to re-run: it
# updates what's already there.
#
#   bash setup-server.sh
#
# Settings (environment variables):
#   REPO_URL   git URL of the repo   (default: https://github.com/Visxaal/Da-Vinci-Bot.git)
#   BRANCH     branch to run         (default: claude)
#   REPO_DIR   where to put it       (default: ~/Da-Vinci-Bot)
#   BOT        config name           (default: davinci-server -> lichess/config.davinci-server.yml)
#   SKIP_APT=1, SKIP_SYSTEMD=1       skip installing packages / the service (for testing)
#   SKIP_SYZYGY=1                    skip downloading the endgame tablebases (~1 GB)
#   SKIP_STOCKFISH=1                 skip building Stockfish (the optional stronger base engine)
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Visxaal/Da-Vinci-Bot.git}"
BRANCH="${BRANCH:-claude}"
REPO_DIR="${REPO_DIR:-$HOME/Da-Vinci-Bot}"
BOT="${BOT:-davinci-server}"
TOKEN_NAME="${BOT%-server}"   # davinci-server -> davinci
TOKEN_FILE="$HOME/.config/davinci-bot/$TOKEN_NAME.token"

step() { printf '\n==> %s\n' "$*"; }

if [ "${SKIP_APT:-0}" != 1 ]; then
  step "Installing packages (git, clang, make, Python)"
  sudo apt-get update -q
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q git clang make python3 python3-venv python3-pip
fi

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || {
  echo "Python 3.11+ is needed (lichess-bot); this server has $(python3 --version). Use Ubuntu 24.04." >&2; exit 1; }

step "Getting the repo ($BRANCH) into $REPO_DIR"
if [ -d "$REPO_DIR/.git" ]; then
  git -C "$REPO_DIR" fetch -q origin "$BRANCH"
  git -C "$REPO_DIR" checkout -q "$BRANCH"
  git -C "$REPO_DIR" merge -q --ff-only "origin/$BRANCH"
else
  if ! GIT_TERMINAL_PROMPT=0 git clone -q -b "$BRANCH" "$REPO_URL" "$REPO_DIR"; then
    echo "Couldn't clone $REPO_URL. If the repo is private, see 'Private repo' in deploy/README.md." >&2
    exit 1
  fi
fi
cd "$REPO_DIR"

step "Python environment for DaVinci (.venv)"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

step "Building Patricia (a few minutes on a small server)"
tools/build_patricia.sh

if [ "${SKIP_STOCKFISH:-0}" != 1 ]; then
  step "Building Stockfish (optional base engine; downloads its networks)"
  tools/build_stockfish.sh
fi

if [ "${SKIP_SYZYGY:-0}" != 1 ]; then
  step "Downloading endgame tablebases (3-4-5 pieces, about 1 GB; skips files already there)"
  tools/get_syzygy.sh
fi

step "Installing lichess-bot"
if [ -d lichess-bot/.git ]; then
  git -C lichess-bot pull -q --ff-only
else
  git clone -q --depth 1 https://github.com/lichess-bot-devs/lichess-bot.git lichess-bot
fi
[ -x lichess-bot/venv/bin/python ] || python3 -m venv lichess-bot/venv
lichess-bot/venv/bin/pip install -q --upgrade pip
lichess-bot/venv/bin/pip install -q -r lichess-bot/requirements.txt

step "Checking DaVinci answers like a chess engine"
printf 'uci\nisready\nposition startpos\ngo movetime 500\n' | timeout 30 ./davinci | grep -E '^(id name|readyok|bestmove)' || {
  echo "DaVinci didn't answer; check the output of ./davinci" >&2; exit 1; }

step "Checking the bot config ($BOT)"
(cd lichess-bot && ./venv/bin/python -c "from lib.config import load_config; load_config('../lichess/config.$BOT.yml'); print('config OK')")

if [ "${SKIP_SYSTEMD:-0}" != 1 ]; then
  step "Installing the systemd service davinci-bot@$BOT"
  sed -e "s#__USER__#$(id -un)#g" -e "s#__REPO__#$REPO_DIR#g" deploy/davinci-bot@.service |
    sudo tee /etc/systemd/system/davinci-bot@.service >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable -q "davinci-bot@$BOT"
fi

step "Done"
if [ ! -s "$TOKEN_FILE" ]; then
  cat <<MSG
Next: save the bot's Lichess token (it never goes in the repo), then start the service:

  mkdir -p ~/.config/davinci-bot
  read -rs TOKEN && printf '%s' "\$TOKEN" > $TOKEN_FILE && unset TOKEN
  chmod 600 $TOKEN_FILE
  sudo systemctl start davinci-bot@$BOT

(after the read command, paste the token and press Enter; nothing is shown)
MSG
else
  echo "Token found. Start or restart the bot with: sudo systemctl restart davinci-bot@$BOT"
fi
echo "Watch it with: journalctl -u davinci-bot@$BOT -f"

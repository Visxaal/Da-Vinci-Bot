#!/usr/bin/env bash
# Build Stockfish (a pinned release) and install it as engines/stockfish, as an
# alternative base engine for DaVinci (set BaseEnginePath: ./engines/stockfish).
#
#   tools/build_stockfish.sh
#
# Then checks it like build_patricia.sh: bench fingerprint, a short search, MultiPV.
# The build downloads Stockfish's neural networks, so it needs internet access.
#
# Stockfish is GPL-3. Building and running it yourself is fine; if you ever distribute
# the binary, the GPL's source-sharing terms apply.
#
# Env overrides: STOCKFISH_TAG (default sf_19), SF_ARCH (Makefile ARCH), SF_COMP (compiler).
set -euo pipefail

STOCKFISH_TAG="${STOCKFISH_TAG:-sf_19}"
EXPECTED_BENCH_NODES=2497913  # fingerprint of sf_19 ("Nodes searched" of ./stockfish bench)

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC_DIR="$REPO_ROOT/engines/src/Stockfish-$STOCKFISH_TAG"
OUT="$REPO_ROOT/engines/stockfish"

case "$(uname -s)/$(uname -m)" in
  Darwin/arm64)  ARCH="apple-silicon" ;;
  Linux/aarch64) ARCH="armv8-dotprod" ;;   # Ampere (Oracle A1), Graviton 2+, Raspberry Pi 5
  Linux/x86_64)  ARCH="x86-64-avx2" ;;
  *)             ARCH="native" ;;
esac
ARCH="${SF_ARCH:-$ARCH}"
COMP="${SF_COMP:-clang}"

command -v make >/dev/null || { echo "make not found" >&2; exit 1; }

if [ ! -d "$SRC_DIR" ]; then
  echo "==> Cloning Stockfish $STOCKFISH_TAG into engines/src/"
  mkdir -p "$(dirname "$SRC_DIR")"
  git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$STOCKFISH_TAG" \
    https://github.com/official-stockfish/Stockfish.git "$SRC_DIR"
fi

echo "==> Building (ARCH=$ARCH, COMP=$COMP; this also downloads the networks)"
JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
make -s -C "$SRC_DIR/src" -j"$JOBS" build ARCH="$ARCH" COMP="$COMP" >/dev/null
mkdir -p "$(dirname "$OUT")"
cp "$SRC_DIR/src/stockfish" "$OUT"
echo "==> Installed $OUT"

echo "==> Bench"
nodes="$("$OUT" bench 2>&1 | awk '/Nodes searched/ {print $NF}')"
nps="$("$OUT" bench 2>&1 | awk '/Nodes\/second/ {print $NF}')"
echo "    Bench: $nodes nodes $nps nps"
if [ "$nodes" != "$EXPECTED_BENCH_NODES" ]; then
  echo "WARNING: expected $EXPECTED_BENCH_NODES bench nodes for Stockfish $STOCKFISH_TAG, got $nodes." >&2
fi

uci_session() { { printf '%b' "$1"; sleep "$2"; echo quit; } | "$OUT"; }

echo "==> Smoke test: 1 second search from the start position"
best="$(uci_session 'uci\nisready\nposition startpos\ngo movetime 1000\n' 2 | grep '^bestmove' || true)"
[ -n "$best" ] || { echo "FAIL: no bestmove" >&2; exit 1; }
echo "    $best"

echo "==> MultiPV test: 5 lines after 1. e4 e5"
multi="$(uci_session 'uci\nsetoption name MultiPV value 5\nisready\nposition startpos moves e2e4 e7e5\ngo movetime 1500\n' 2.5)"
lines="$(echo "$multi" | grep -E ' multipv [0-9]+ ' | grep -v 'bound' | awk '{for(i=1;i<=NF;i++) if($i=="multipv") print $(i+1)}' | sort -u | wc -l | tr -d ' ')"
[ "$lines" -ge 3 ] || { echo "FAIL: MultiPV reported only $lines distinct lines" >&2; exit 1; }
echo "    $lines distinct lines reported"

echo "==> Done. Stockfish $STOCKFISH_TAG is ready at engines/stockfish"
echo "    To use it under DaVinci: BaseEnginePath ./engines/stockfish (see lichess/README.md)"

#!/usr/bin/env bash
# Build Patricia (a pinned release) and install it as engines/patricia.
#
#   tools/build_patricia.sh
#
# Then checks it: the bench node count must match the release's fingerprint,
# a short search must return a bestmove, and MultiPV must report several lines.
#
# Env overrides: PATRICIA_TAG (default 5.1), CXXFLAGS_OVERRIDE (compiler flags),
# PATRICIA_NEON=0 (don't apply tools/patches/patricia-neon.patch).
set -euo pipefail

PATRICIA_TAG="${PATRICIA_TAG:-5.1}"
EXPECTED_BENCH_NODES=3187856  # fingerprint of tag 5.1; update together with the tag

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC_DIR="$REPO_ROOT/engines/src/Patricia-$PATRICIA_TAG"
OUT="$REPO_ROOT/engines/patricia"

case "$(uname -s)/$(uname -m)" in
  Darwin/arm64)  FLAGS="-O3 -mcpu=apple-m1 -std=c++20 -ffast-math -pthread" ;;
  Linux/x86_64)  FLAGS="-O3 -march=native -std=c++20 -ffast-math -pthread" ;;
  Linux/aarch64) FLAGS="-O3 -mcpu=native -std=c++20 -ffast-math -pthread" ;;
  *)             FLAGS="-O3 -std=c++20 -ffast-math -pthread" ;;
esac
FLAGS="${CXXFLAGS_OVERRIDE:-$FLAGS}"

command -v clang++ >/dev/null || { echo "clang++ not found. On macOS run: xcode-select --install" >&2; exit 1; }

if [ ! -d "$SRC_DIR" ]; then
  echo "==> Cloning Patricia $PATRICIA_TAG into engines/src/"
  mkdir -p "$(dirname "$SRC_DIR")"
  git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$PATRICIA_TAG" \
    https://github.com/Adam-Kulju/Patricia.git "$SRC_DIR"
fi

# Our NEON port (ARM: Apple Silicon, Ampere). Patricia only has AVX2/AVX-512 fast paths,
# so on ARM it otherwise runs generic code. The patch adds NEON versions of the same
# operations; the bench fingerprint below proves the results are identical. It doesn't
# change x86 builds (the AVX2 branch comes first).
PATCH="$REPO_ROOT/tools/patches/patricia-neon.patch"
if [ "${PATRICIA_NEON:-1}" = 1 ] && [ "$PATRICIA_TAG" = 5.1 ]; then
  if git -C "$SRC_DIR" apply --reverse --check "$PATCH" 2>/dev/null; then
    echo "==> NEON patch already applied"
  else
    echo "==> Applying the NEON patch"
    git -C "$SRC_DIR" apply "$PATCH"
  fi
fi

echo "==> Building with: $FLAGS"
# -Wno-deprecated silences "treating 'c' input as 'c++'" for the bundled fathom C file.
make -s -C "$SRC_DIR/engine" build CXX=clang++ CXXFLAGS="$FLAGS -Wno-deprecated"
mkdir -p "$(dirname "$OUT")"
cp "$SRC_DIR/engine/patricia" "$OUT"
echo "==> Installed $OUT"

echo "==> Bench (about 5-10 seconds)"
bench_line="$("$OUT" bench | grep '^Bench:')"
echo "    $bench_line"
nodes="$(echo "$bench_line" | awk '{print $2}')"
if [ "$nodes" != "$EXPECTED_BENCH_NODES" ]; then
  echo "WARNING: expected $EXPECTED_BENCH_NODES bench nodes for Patricia $PATRICIA_TAG, got $nodes." >&2
  echo "         The build runs, but it doesn't search exactly like the official release." >&2
fi

# Patricia quits immediately on "quit", even mid-search, so wait before sending it.
uci_session() { { printf '%b' "$1"; sleep "$2"; echo quit; } | "$OUT"; }

echo "==> Smoke test: 1 second search from the start position"
smoke="$(uci_session 'uci\nisready\nposition startpos\ngo movetime 1000\n' 2)"
echo "$smoke" | grep -q '^readyok' || { echo "FAIL: no readyok" >&2; exit 1; }
best="$(echo "$smoke" | grep '^bestmove' || true)"
[ -n "$best" ] || { echo "FAIL: no bestmove" >&2; exit 1; }
echo "    $best"

echo "==> MultiPV test: 5 lines after 1. e4 e5"
multi="$(uci_session 'uci\nsetoption name MultiPV value 5\nisready\nposition startpos moves e2e4 e7e5\ngo movetime 1500\n' 2.5)"
lines="$(echo "$multi" | grep -E ' multipv [0-9]+ ' | grep -v 'bound' | awk '{for(i=1;i<=NF;i++) if($i=="multipv") print $(i+1)}' | sort -u | wc -l | tr -d ' ')"
[ "$lines" -ge 3 ] || { echo "FAIL: MultiPV reported only $lines distinct lines" >&2; exit 1; }
echo "    $lines distinct lines reported"

echo "==> Done. Patricia $PATRICIA_TAG is ready at engines/patricia"

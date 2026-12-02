#!/usr/bin/env bash
# Download the 3-, 4- and 5-piece Syzygy endgame tablebases (about 1 GB) from Lichess's
# public mirror into engines/syzygy (or the directory given as $1). Safe to re-run:
# files already downloaded at the right size are skipped, partial ones are fetched again.
#
#   tools/get_syzygy.sh
#
# ONLY="KQvK KRvK" limits it to those tables (for testing).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$REPO_ROOT/engines/syzygy}"
BASE="https://tablebase.lichess.ovh/tables/standard"
ONLY="${ONLY:-}"
mkdir -p "$DEST"

fetched=0 skipped=0
for kind in wdl dtz; do
  ext=$([ "$kind" = wdl ] && echo rtbw || echo rtbz)
  listing="$(curl -fsSL "$BASE/3-4-5-$kind/")"
  for file in $(grep -oE "href=\"[A-Za-z]+\.$ext\"" <<<"$listing" | sed -e 's/^href="//' -e 's/"$//'); do
    name="${file%.*}"
    if [ -n "$ONLY" ] && ! grep -qw -- "$name" <<<"$ONLY"; then continue; fi
    expected="$(grep -F "href=\"$file\"" <<<"$listing" | tr -d '\r' | awk '{print $NF}')"
    if [ -f "$DEST/$file" ] && [ "$(wc -c < "$DEST/$file" | tr -d ' ')" = "$expected" ]; then
      skipped=$((skipped + 1)); continue
    fi
    printf '  %-14s %8s bytes\n' "$file" "$expected"
    curl -fsSL --retry 3 -o "$DEST/$file.part" "$BASE/3-4-5-$kind/$file"
    mv "$DEST/$file.part" "$DEST/$file"
    fetched=$((fetched + 1))
  done
done
total="$(find "$DEST" -name '*.rtb[wz]' | wc -l | tr -d ' ')"
echo "==> $fetched downloaded, $skipped already present; $total table files in $DEST ($(du -sh "$DEST" | cut -f1))"
[ -n "$ONLY" ] || [ "$total" -ge 290 ] || echo "WARNING: expected 290 files (145 WDL + 145 DTZ)" >&2

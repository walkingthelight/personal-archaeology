#!/bin/bash
# Same dedup-copy as copy_unique_dir2.sh, written for bash 3.2 (macOS default).
# Project: vlogs/audio (MediaChub)
# Status: dormant
# Needs: external drive: MediaChub; bash 3.2-compatible variant of copy_unique_dir2.sh (awk, comm, sed, sort)
set -euo pipefail

DIR1="/Users/carlosdeleon/_whisper working dir"
DIR2="/Volumes/MediaChub/_Myself/_vlogs/Videos"
OUT="/Volumes/MediaChub/_Myself/_vlogs/Audio"

mkdir -p "$OUT"

tmp1="$(mktemp -t dir1_keys)"
tmp2="$(mktemp -t dir2_map)"
tmpU="$(mktemp -t uniq_keys)"
trap 'rm -f "$tmp1" "$tmp2" "$tmpU"' EXIT

# 1) DIR1: normalized keys (unique)
find "$DIR1" -type f -print0 \
| xargs -0 -n1 basename \
| egrep -v '^(\\._|\\.smbdelete)' \
| sed 's/\.[^.]*$//' \
| tr -d '.' \
| sort -u > "$tmp1"

# 2) DIR2: normalized_key<TAB>fullpath, keep first path per key
find "$DIR2" -type f -print0 \
| while IFS= read -r -d '' f; do
    base="$(basename "$f")"
    case "$base" in
      ._*) continue ;;
      .smbdelete*) continue ;;
    esac
    noext="${base%.*}"
    key="$(printf '%s' "$noext" | tr -d '.')"
    printf '%s\t%s\n' "$key" "$f"
  done \
| sort -t "$(printf '\t')" -k1,1 \
| awk -F "$(printf '\t')" '!seen[$1]++ {print}' > "$tmp2"

# 3) Unique keys: in DIR2 but not DIR1 (no process substitution)
cut -f1 "$tmp2" > "$tmp2.keys"
sort -u "$tmp2.keys" > "$tmp2.keys.sorted"
comm -13 "$tmp1" "$tmp2.keys.sorted" > "$tmpU"

# 4) Copy representative file for each unique key
while IFS= read -r key; do
  [ -z "$key" ] && continue
  src="$(awk -F "$(printf '\t')" -v k="$key" '$1==k {print $2; exit}' "$tmp2")"
  echo "COPYING: $src"
  cp -p "$src" "$OUT/"
done < "$tmpU"

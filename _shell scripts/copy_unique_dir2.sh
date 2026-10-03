#!/usr/bin/env bash
# Dedup-copies audio files by normalized filename between two vlog directories (copies only those not already in the other).
# Project: vlogs/audio (MediaChub)
# Status: dormant
# Needs: external drive: MediaChub; standard macOS tools only (find, cp)
set -euo pipefail

DIR1="/Users/carlosdeleon/_whisper working dir"
DIR2="/Volumes/MediaChub/_Myself/_vlogs/Videos"
OUT="/Volumes/MediaChub/_Myself/_vlogs/Audio"

mkdir -p "$OUT"

normalize() {
  local b
  b="$(basename "$1")"
  b="${b%.*}"
  printf '%s' "$b" | tr -d '.'
}

declare -A dir1_keys
while IFS= read -r -d '' f; do
  base="$(basename "$f")"
  [[ "$base" =~ ^\._ ]] && continue
  [[ "$base" =~ ^\.smbdelete ]] && continue
  dir1_keys["$(normalize "$f")"]=1
done < <(find "$DIR1" -type f -print0)

declare -A dir2_rep
while IFS= read -r -d '' f; do
  base="$(basename "$f")"
  [[ "$base" =~ ^\._ ]] && continue
  [[ "$base" =~ ^\.smbdelete ]] && continue

  key="$(normalize "$f")"
  if [[ -z "${dir2_rep[$key]+x}" ]]; then
    dir2_rep["$key"]="$f"
  fi
done < <(find "$DIR2" -type f -print0)

for key in "${!dir2_rep[@]}"; do
  if [[ -z "${dir1_keys[$key]+x}" ]]; then
    src="${dir2_rep[$key]}"
    echo "COPYING: $src"
    cp -p "$src" "$OUT/"
  fi
done

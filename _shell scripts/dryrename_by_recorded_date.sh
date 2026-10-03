#!/bin/bash
# Dry run of rename_by_recorded_date.sh: shows the renames by recorded date it would make, changing nothing.
# Project: M2_01 Photos → NewSpare
# Status: paused
# Needs: programs: mediainfo (not installed on this Mac); external drive: NewSpare; dry run of rename_by_recorded_date.sh
set -euo pipefail

DIR="/Volumes/NewSpare/_FromPhotos_Missing/test"

cd "$DIR"

for f in *; do
  [ -f "$f" ] || continue

  rd="$(mediainfo --Output='General;%Recorded_Date%\n' "$f" | sed -E 's/^UTC[[:space:]]*//')"

  if [ -z "$rd" ]; then
    echo "SKIP (no Recorded Date): $f"
    continue
  fi

  # Input example: 2025-12-22 21:21:37 -06:00
  # Output:        2025.12.22 2121
  base="$(printf '%s\n' "$rd" \
    | sed -E 's/^([0-9]{4})-([0-9]{2})-([0-9]{2})[[:space:]]+([0-9]{2}):([0-9]{2}).*/\1.\2.\3 \4\5/')"

  ext="${f##*.}"
  new="${base}.${ext}"

  n=1
  while [ -e "$new" ] && [ "$new" != "$f" ]; do
    new="${base}_${n}.${ext}"
    n=$((n + 1))
  done

  if [ "$new" != "$f" ]; then
    echo "RENAMING: $f → $new"
    echo "WOULD RENAME: $f → $new"
  fi
done

#!/bin/bash
# ffprobe-based renamer: renames vlog files in _toberenamed by their creation date.
# Project: vlogs/audio (MediaChub)
# Status: dormant
# Needs: programs: ffprobe; external drive: MediaChub
set -euo pipefail

DIR="/Volumes/MediaChub/_Myself/_vlogs/_toberenamed"

cd "$DIR"

for f in *; do
  [ -f "$f" ] || continue

  # Extract creation_time via ffprobe
  ct="$(/Applications/ffmpegstuff/ffprobe -v error -select_streams v:0 \
        -show_entries format_tags=creation_time \
        -of default=nw=1:nk=1 "$f" | head -n 1)"

  if [ -z "$ct" ]; then
    echo "SKIP (no creation_time): $f"
    continue
  fi

  # Normalize ISO timestamp → YYYY.DD.MM HHMM
  # Example input: 2025-11-10T09:13:42Z
  base="$(printf '%s\n' "$ct" \
    | sed -E 's/^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}).*/\1.\3.\2 \4\5/')"

  ext="${f##*.}"
  new="${base}.${ext}"

  # Handle duplicates: add _X
  if [ "$f" != "$new" ]; then
    n=1
    while [ -e "$new" ]; do
      new="${base}_${n}.${ext}"
      n=$((n + 1))
    done

    echo "RENAMING: $f → $new"
    mv -- "$f" "$new"
  fi
done

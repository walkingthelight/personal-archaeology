#!/bin/bash
# Renames media files by recorded date across subfolders, storing the original filename in an extended attribute.
# Project: M2_01 Photos → NewSpare
# Status: paused
# Needs: programs: mediainfo (not installed on this Mac), xattr; external drive: NewSpare
set -euo pipefail

ROOT_DIR="/Volumes/NewSpare/_FromPhotos_Missing"
XATTR_KEY="com.cdeleon.original_filename"

cd "$ROOT_DIR"

# Use find to walk all subfolders, null-delimited for safety
find . -type f -print0 | while IFS= read -r -d '' f; do
  # Strip leading ./ for nicer output
  f="${f#./}"

  # 1) Store the current filename in an extended attribute (only once)
  if xattr -p "$XATTR_KEY" "$f" >/dev/null 2>&1; then
    :
  else
    xattr -w "$XATTR_KEY" "$(basename "$f")" "$f"
  fi

  # 2) Extract Recorded Date
  rd="$(mediainfo --Output='General;%Recorded_Date%\n' "$f" \
        | sed -E 's/^UTC[[:space:]]*//')"

  if [ -z "$rd" ]; then
    echo "SKIP (no Recorded Date): $f"
    continue
  fi

  # Input example: 2025-12-22 21:21:37 -06:00
  # Output:        2025.12.22 2121
  base="$(printf '%s\n' "$rd" \
    | sed -E 's/^([0-9]{4})-([0-9]{2})-([0-9]{2})[[:space:]]+([0-9]{2}):([0-9]{2}).*/\1.\2.\3 \4\5/')"

  ext="${f##*.}"
  dir="$(dirname "$f")"
  new="${dir}/${base}.${ext}"

  n=1
  while [ -e "$new" ] && [ "$new" != "$f" ]; do
    new="${dir}/${base}_${n}.${ext}"
    n=$((n + 1))
  done

  if [ "$new" != "$f" ]; then
    echo "RENAMING: $f → $new"
    mv -- "$f" "$new"
  fi
done
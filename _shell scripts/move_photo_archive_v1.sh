#!/usr/bin/env bash
# Hash-index based dedup mover for Photo A libraries into the archive, with a persistent SHA-256 index; excludes video.
# Project: Photo A archive dedup
# Status: dormant
# Needs: external drive: Photo A; standard macOS tools (shasum, find, mv)
set -euo pipefail

# ================== CONFIG ==================
SOURCE="/Volumes/Photo A/_Photos History/libraries"
DEST="/Volumes/Photo A/_Photos History/archive"
INDEX_FILE="$DEST/.hashindex_sha256.txt"

# 1 = preview only (no moves), 0 = move files for real
DRYRUN=0

# Video extensions to EXCLUDE (case-insensitive)
VIDEO_EXTS=("mov" "mp4" "m4v" "avi" "mkv" "mts" "m2ts" "3gp" "3g2")

# Other files to exclude by name
EXCLUDE_NAMES=(".DS_Store" ".hashindex_sha256.txt")

# Progress print frequency
PROGRESS_EVERY=100
# ============================================

lower() { echo "$1" | tr '[:upper:]' '[:lower:]'; }

is_video_ext() {
  local ext="$(lower "$1")"
  local v
  for v in "${VIDEO_EXTS[@]}"; do
    [[ "$ext" == "$v" ]] && return 0
  done
  return 1
}

name_is_excluded() {
  local base="$1"
  local n
  for n in "${EXCLUDE_NAMES[@]}"; do
    [[ "$base" == "$n" ]] && return 0
  done
  return 1
}

unique_dest() {
  local dest="$1"
  if [[ ! -e "$dest" ]]; then
    printf '%s' "$dest"
    return
  fi
  local dir base ext stem i
  dir="$(dirname "$dest")"
  base="$(basename "$dest")"
  ext="${base##*.}"
  if [[ "$base" == "$ext" ]]; then
    stem="$base"
    ext=""
  else
    stem="${base%.*}"
    ext=".$ext"
  fi
  i=1
  while :; do
    local cand="$dir/${stem}_$i$ext"
    [[ ! -e "$cand" ]] && { printf '%s' "$cand"; return; }
    ((i++))
  done
}

build_incremental_index() {
  echo "Building (incremental) archive hash index…"
  mkdir -p "$DEST"
  touch "$INDEX_FILE"

  # Paths already indexed → temp file (strip leading "<hash><space><space>")
  local tmp_paths
  tmp_paths="$(mktemp)"
  sed -E 's/^[0-9a-fA-F]+[[:space:]][[:space:]]//' "$INDEX_FILE" > "$tmp_paths"

  local count_new=0 count_seen=0 count_skipped_video=0

  # Walk DEST; hash only not-yet-indexed, non-video, non-excluded files
  find "$DEST" -type f -print0 | \
  while IFS= read -r -d '' f; do
    local base ext
    base="$(basename "$f")"
    name_is_excluded "$base" && { count_seen=$((count_seen+1)); continue; }

    ext="${f##*.}"
    if is_video_ext "$ext"; then
      count_skipped_video=$((count_skipped_video+1))
      continue
    fi

    if grep -Fxq "$f" "$tmp_paths"; then
      count_seen=$((count_seen+1))
      continue
    fi

    local h
    h="$(shasum -a 256 "$f" | awk '{print $1}')"
    printf "%s  %s\n" "$h" "$f" >> "$INDEX_FILE"
    echo "$f" >> "$tmp_paths"
    count_new=$((count_new+1))
  done

  rm -f "$tmp_paths"
  echo "Index updated: new=$count_new, already-indexed=$count_seen, skipped-video=$count_skipped_video"
}

hash_exists_in_index() {
  # $1 = sha256 hex
  grep -q "^${1} " "$INDEX_FILE"
}

move_nonduplicates() {
  echo "Scanning source and moving non-duplicates…"
  mkdir -p "$DEST"

  local moved=0 skipped_dup=0 skipped_video=0 processed=0

  find "$SOURCE" -type f -print0 | \
  while IFS= read -r -d '' f; do
    local base ext dest_path h
    base="$(basename "$f")"
    name_is_excluded "$base" && continue

    ext="${f##*.}"
    if is_video_ext "$ext"; then
      skipped_video=$((skipped_video+1))
      continue
    fi

    h="$(shasum -a 256 "$f" | awk '{print $1}')"

    if hash_exists_in_index "$h"; then
      skipped_dup=$((skipped_dup+1))
    else
      dest_path="$DEST/$base"
      dest_path="$(unique_dest "$dest_path")"
      if [[ "$DRYRUN" -eq 1 ]]; then
        echo "MOVE → '$dest_path'  (from '$f')"
      else
        mv "$f" "$dest_path"
        printf "%s  %s\n" "$h" "$dest_path" >> "$INDEX_FILE"
      fi
      moved=$((moved+1))
    fi

    processed=$((processed+1))
    if (( processed % PROGRESS_EVERY == 0 )); then
      echo "…processed=$processed, moved=$moved, dupes_skipped=$skipped_dup, videos_skipped=$skipped_video"
    fi
  done

  echo "Done scanning."
  echo "Summary: moved=$moved, dupes_skipped=$skipped_dup, videos_skipped=$skipped_video, processed=$processed"
}

main() {
  [[ -d "$SOURCE" ]] || { echo "ERROR: SOURCE not found: $SOURCE" >&2; exit 1; }
  mkdir -p "$DEST"
  build_incremental_index
  [[ "$DRYRUN" -eq 1 ]] && echo "DRY RUN is ON. No file moves will occur."
  move_nonduplicates
}

main "$@"

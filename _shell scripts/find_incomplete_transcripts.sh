#!/bin/bash
# Flags .txt files whose last line doesn't end in sentence punctuation (possibly truncated transcripts).
# Project: text/transcript tools
# Status: dormant
# Needs: standard macOS tools only (awk, find, sed)
set -euo pipefail

# Usage:
#   ./find_incomplete_transcripts.sh /path/to/txts
# Default directory: current directory
DIR="${1:-.}"

# Sentence-ending pattern:
# punctuation optionally followed by quotes or brackets
END_RE='[.!?…]["'\''\)\]\}]*$'

find "$DIR" -type f -name '*.txt' -print0 \
| while IFS= read -r -d '' f; do
    # Get the last non-empty line
    last="$(awk 'NF{line=$0} END{print line}' "$f")"

    # Empty or whitespace-only file
    if [[ -z "${last//[[:space:]]/}" ]]; then
      printf "EMPTY_OR_WHITESPACE\t%s\n" "$f"
      continue
    fi

    # Trim trailing whitespace
    last="$(printf '%s' "$last" | sed 's/[[:space:]]*$//')"

    # Flag if it doesn't end like a sentence
    if ! printf '%s' "$last" | grep -Eq "$END_RE"; then
      # Include a short tail snippet for inspection
      tail_snip="$(printf '%s' "$last" | awk '{ if (length($0) > 120) print substr($0, length($0)-119); else print $0 }')"
      printf "LIKELY_INCOMPLETE\t%s\t%s\n" "$f" "$tail_snip"
    fi
  done

#!/bin/zsh
# Strips leading numbers from PDF filenames in the iCloud Sheet Music folder.
# Project: PDF / sheet-music utilities (2025)
# Status: dormant
# Needs: iCloud Drive 'Sheet Music' folder; standard macOS tools only (find, mv, sed)

find "/Users/carlosdeleon/Library/Mobile Documents/com~apple~CloudDocs/Sheet Music" \
  -type f -name '[0-9]*.pdf' -print0 | \
while IFS= read -r -d '' f; do
    dir=$(dirname "$f")
    base=$(basename "$f")

    # Strip leading digits + spaces
    newbase=$(printf '%s\n' "$base" | sed -E 's/^[0-9]+[[:space:]]*//')

    if [[ "$base" == "$newbase" ]]; then
        continue
    fi

    echo "Renaming: $base  →  $newbase"
    target="$dir/$newbase"

    # Handle collisions
    if [[ -e "$target" ]]; then
        i=1
        filename="${newbase%.pdf}"
        ext="pdf"
        while [[ -e "$dir/${filename} ($i).$ext" ]]; do
            i=$((i+1))
        done
        target="$dir/${filename} ($i).$ext"
        echo "  (Using: $(basename "$target"))"
    fi

    mv "$f" "$target"
done

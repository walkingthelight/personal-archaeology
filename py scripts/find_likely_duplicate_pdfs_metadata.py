#!/usr/bin/env python3
"""
Lists likely duplicate PDFs using only metadata (normalized name plus file size) without opening any file; report only, deletes nothing.

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: stdlib only
"""
import os
import argparse
from collections import defaultdict
from pathlib import Path
import re

def normalize_name(name: str) -> str:
    """
    Normalize a PDF filename for comparison:
    - Lowercase
    - Strip extension
    - Remove common 'copy' / '(1)' / '(2)' / '- copy' style suffixes
    - Collapse whitespace
    """
    # Strip extension
    base = re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)
    base = base.lower().strip()

    # Remove common suffix patterns like " (1)", " (2)", etc.
    base = re.sub(r"\s*\(\d+\)$", "", base)

    # Remove "copy", "copy 2", "- copy", etc. at the end
    base = re.sub(r"\s*-\s*copy(\s*\d+)?$", "", base)
    base = re.sub(r"\s*copy(\s*\d+)?$", "", base)

    # Collapse multiple spaces
    base = re.sub(r"\s+", " ", base)

    return base.strip()

def find_pdfs(root: Path):
    """Yield all PDF paths under root (case-insensitive .pdf)."""
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.lower().endswith(".pdf"):
                yield Path(dirpath) / name

def main():
    parser = argparse.ArgumentParser(
        description="Find likely duplicate PDFs using only metadata (name + size). Does NOT open files."
    )
    parser.add_argument(
        "root",
        help="Root folder to scan (e.g. /Users/you/Library/Mobile Documents/com~apple~CloudDocs/Sheet Music)"
    )
    parser.add_argument(
        "--min-group-size",
        type=int,
        default=2,
        help="Minimum number of files in a group to show (default: 2)",
    )

    args = parser.parse_args()
    root = Path(args.root)

    if not root.is_dir():
        print(f"Error: {root} is not a directory.")
        return

    print(f"Scanning for PDFs under: {root}")
    pdfs = list(find_pdfs(root))
    print(f"Found {len(pdfs)} PDFs. Gathering metadata (name + size only)...")

    # Map: normalized_name -> list of (path, size)
    by_norm_name = defaultdict(list)

    for p in pdfs:
        try:
            st = p.stat()
            size = st.st_size
        except OSError as e:
            print(f"  Skipping (stat failed): {p} ({e})")
            continue

        norm = normalize_name(p.name)
        by_norm_name[norm].append((p, size))

    # Now print groups where normalized name appears multiple times
    groups_shown = 0
    for norm_name, entries in sorted(by_norm_name.items(), key=lambda kv: kv[0]):
        if len(entries) < args.min_group_size:
            continue

        groups_shown += 1
        print(f"\n=== Group {groups_shown}: '{norm_name}' ({len(entries)} files) ===")

        # Sort by size, then path for easier comparison
        entries_sorted = sorted(entries, key=lambda x: (x[1], str(x[0])))

        # Build a quick index by size to highlight exact size matches vs variants
        by_size = defaultdict(list)
        for path, size in entries_sorted:
            by_size[size].append(path)

        for size, paths in sorted(by_size.items(), key=lambda kv: kv[0]):
            if len(paths) > 1:
                size_label = f"{size} bytes (SAME SIZE)"
            else:
                size_label = f"{size} bytes"
            print(f"  Size: {size_label}")
            for path in paths:
                print(f"    {path}")

    if groups_shown == 0:
        print("\nNo likely duplicate groups found (by normalized name).")
    else:
        print(f"\nDone. Shown {groups_shown} groups of likely duplicates.")
        print("Note: This is metadata-only (name + size). You may still need to manually open a few to confirm.")

if __name__ == "__main__":
    main()

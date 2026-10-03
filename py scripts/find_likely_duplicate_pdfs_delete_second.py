#!/usr/bin/env python3
"""
Groups PDFs whose normalized names match (ignoring case, '(1)' and 'copy' suffixes), lists each group by size, and with `--delete` removes the second file of each group; dry run by default.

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
    base = re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)
    base = base.lower().strip()

    # Remove " (1)", " (2)", etc. at the end
    base = re.sub(r"\s*\(\d+\)$", "", base)

    # Remove " - copy", " copy", " copy 2", etc. at the end
    base = re.sub(r"\s*-\s*copy(\s*\d+)?$", "", base)
    base = re.sub(r"\s*copy(\s*\d+)?$", "", base)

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
        description=(
            "Delete the SECOND PDF in each 'likely duplicate' group "
            "(grouped by normalized name). Uses metadata only."
        )
    )
    parser.add_argument(
        "root",
        help="Root folder to scan (e.g. /Users/.../Sheet Music)",
    )
    parser.add_argument(
        "--min-group-size",
        type=int,
        default=2,
        help="Minimum number of files in a group to act on (default: 2)",
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Actually delete the second file in each group. Without this, dry run only."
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

    to_delete = []
    group_index = 0

    for norm_name, entries in sorted(by_norm_name.items(), key=lambda kv: kv[0]):
        if len(entries) < args.min_group_size:
            continue

        # Sort consistently: by size, then path
        entries_sorted = sorted(entries, key=lambda x: (x[1], str(x[0])))

        # Only act if there *is* a second file
        if len(entries_sorted) >= 2:
            group_index += 1
            keep = entries_sorted[0]
            second = entries_sorted[1]

            print(f"\n=== Group {group_index}: '{norm_name}' ({len(entries_sorted)} files) ===")
            print(f"Keeping (index 1):  {keep[0]}  ({keep[1]} bytes)")
            print(f"SECOND (to delete): {second[0]}  ({second[1]} bytes)")

            to_delete.append(second[0])

    if not to_delete:
        print("\nNo eligible groups found (nothing to delete).")
        return

    print(f"\nPlanned deletions: {len(to_delete)} files (SECOND entry of each group).")

    if not args.delete:
        print("Dry run only. Re-run with --delete to actually remove these files.")
        return

    # Perform deletion
    deleted = 0
    for path in to_delete:
        try:
            print(f"Deleting: {path}")
            path.unlink()
            deleted += 1
        except OSError as e:
            print(f"  Failed to delete {path}: {e}")

    print(f"\nDone. Deleted {deleted} files (second entry in each group).")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Finds duplicate PDFs under a folder by identical size and SHA-256 content and prints the groups; with `--delete` removes all but one per group (the oldest is kept, or the newest with `--keep-newest`).

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: external drive: M2_01
"""
import os
import sys
import hashlib
import argparse
from collections import defaultdict
from pathlib import Path

def hash_file(path, block_size=1024 * 1024):
    """Return SHA256 hash of the file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(block_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def find_pdfs(root):
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.lower().endswith(".pdf"):
                yield Path(dirpath) / name

def main():
    parser = argparse.ArgumentParser(
        description="Find (and optionally delete) duplicate PDFs by content."
    )
    parser.add_argument(
        "root",
        help="Root folder to scan (e.g. /Users/you or /Volumes/M2_01)"
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Delete duplicates (keep one file per group; by default, just print)"
    )
    parser.add_argument(
        "--keep-newest",
        action="store_true",
        help="When deleting, keep the newest file instead of the oldest"
    )

    args = parser.parse_args()
    root = args.root

    print(f"Scanning for PDFs under: {root}")
    pdfs = list(find_pdfs(root))
    print(f"Found {len(pdfs)} PDFs. Grouping by size...")

    # First group by file size to avoid hashing singletons
    by_size = defaultdict(list)
    for p in pdfs:
        try:
            size = p.stat().st_size
        except OSError:
            continue
        by_size[size].append(p)

    # Now hash only groups where size matches
    by_hash = defaultdict(list)
    total_groups = 0
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        total_groups += 1
        for p in paths:
            try:
                h = hash_file(p)
            except OSError:
                continue
            by_hash[h].append(p)

    if not by_hash:
        print("No duplicate PDFs found.")
        return

    print("\nPotential duplicate groups (same size + same content):\n")
    dup_groups = []
    for h, paths in by_hash.items():
        if len(paths) < 2:
            continue
        dup_groups.append(paths)

    if not dup_groups:
        print("No duplicate PDFs found.")
        return

    for i, group in enumerate(dup_groups, start=1):
        print(f"Group {i}:")
        for p in group:
            try:
                size = p.stat().st_size
            except OSError:
                size = -1
            print(f"  {p}  ({size} bytes)")
        print()

    if not args.delete:
        print("Dry run only (no deletions). Re-run with --delete to remove duplicates.")
        return

    # Deletion mode
    print("\nDeleting duplicates...")
    deleted = 0
    for group in dup_groups:
        # Decide which file to keep
        try:
            sorted_group = sorted(
                group,
                key=lambda p: p.stat().st_mtime,
                reverse=args.keep_newest,
            )
        except OSError:
            # If stat fails for some, skip this group
            continue

        keep = sorted_group[0]
        to_delete = sorted_group[1:]

        print(f"Keeping: {keep}")
        for p in to_delete:
            try:
                print(f"Deleting: {p}")
                p.unlink()
                deleted += 1
            except OSError as e:
                print(f"  Failed to delete {p}: {e}")

    print(f"\nDone. Deleted {deleted} duplicate files.")

if __name__ == "__main__":
    main()

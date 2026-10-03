#!/usr/bin/env python3
"""
Cleans PDF filenames under a folder (hyphens become spaces, whitespace collapsed, Title Case); dry run unless `--rename`, and name collisions get (1), (2) suffixes.

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: stdlib only
"""
import os
import argparse
import re
from pathlib import Path

def human_title_case(name: str) -> str:
    """
    Convert to a nicer Title Case:
    - Capitalize most words
    - Leave small words lowercase unless first/last
    """
    small = {"the", "a", "an", "and", "but", "or", "for",
             "nor", "on", "at", "to", "from", "by", "of", "in"}

    words = name.split()
    result = []

    for i, w in enumerate(words):
        lw = w.lower()
        if i != 0 and i != len(words) - 1 and lw in small:
            result.append(lw)
        else:
            result.append(lw.capitalize())

    return " ".join(result)

def clean_name(filename: str) -> str:
    """
    Clean up a PDF filename:
    - Replace '-' with space
    - Collapse whitespace
    - Title Case
    """
    base, ext = os.path.splitext(filename)

    # Replace hyphens with spaces
    base = base.replace("-", " ")

    # Collapse multiple spaces
    base = re.sub(r"\s+", " ", base).strip()

    # Title case with custom rules
    base = human_title_case(base)

    return base + ext.lower()

def main():
    parser = argparse.ArgumentParser(
        description="Clean PDF filenames: replace hyphens, collapse spaces, title-case."
    )
    parser.add_argument("root", help="Root directory to process")
    parser.add_argument("--rename", action="store_true",
                        help="Actually rename files (default is dry run)")

    args = parser.parse_args()
    root = Path(args.root)

    if not root.is_dir():
        print(f"Error: {root} is not a directory.")
        return

    print(f"Scanning for PDFs under {root} ...")

    pdf_paths = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.lower().endswith(".pdf"):
                pdf_paths.append(Path(dirpath) / name)

    print(f"Found {len(pdf_paths)} PDFs.\n")

    renames = []
    for path in pdf_paths:
        new_name = clean_name(path.name)
        if new_name != path.name:
            renames.append((path, path.with_name(new_name)))

    if not renames:
        print("No filenames need cleaning.")
        return

    print("Planned renames:\n")
    for old, new in renames:
        print(f"{old.name}  →  {new.name}")

    if not args.rename:
        print("\nDry run only. Re-run with --rename to apply changes.")
        return

    # Perform renames
    print("\nRenaming files...")
    for old, new in renames:
        if new.exists():
            # Resolve collisions: add (1), (2), etc.
            base, ext = os.path.splitext(new.name)
            counter = 1
            candidate = new.with_name(f"{base} ({counter}){ext}")
            while candidate.exists():
                counter += 1
                candidate = new.with_name(f"{base} ({counter}){ext}")
            new = candidate

        old.rename(new)
        print(f"Renamed: {old.name} → {new.name}")

    print("\nDone.")

if __name__ == "__main__":
    main()

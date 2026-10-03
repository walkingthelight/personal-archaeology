#!/usr/bin/env python3
"""Add missing 'Category: Fiction' / 'Category: Essays' header to Just_The_Ideas .md files.

Each target folder maps 1:1 to a category label. A file is considered to
already have the header if its first line exactly matches "Category: <Label>".
Files without it get "Category: <Label>\n\n" prepended.

Usage:
    python3 jti_add_category_headers.py            # dry run, prints planned changes
    python3 jti_add_category_headers.py --apply     # actually writes the files

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.CATALOG

FOLDERS = {
    "Fiction": "Fiction",
    "Essays": "Essays",
}


def process(apply: bool) -> None:
    total_checked = 0
    total_updated = 0

    for folder_name, label in FOLDERS.items():
        folder = BASE / folder_name
        if not folder.is_dir():
            print(f"WARNING: folder not found, skipping: {folder}")
            continue

        header = f"Category: {label}"

        for path in sorted(folder.glob("*.md")):
            total_checked += 1
            text = path.read_text(encoding="utf-8")
            first_line = text.split("\n", 1)[0]

            if first_line == header:
                continue

            total_updated += 1
            if apply:
                path.write_text(f"{header}\n\n{text}", encoding="utf-8")
                print(f"UPDATED: {path.relative_to(BASE)}")
            else:
                print(f"WOULD UPDATE: {path.relative_to(BASE)}")

    mode = "APPLY" if apply else "DRY RUN"
    print(f"\n[{mode}] checked {total_checked} files, "
          f"{'updated' if apply else 'would update'} {total_updated}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually write changes. Without this flag, only prints what would change.",
    )
    args = parser.parse_args()
    process(apply=args.apply)


if __name__ == "__main__":
    main()

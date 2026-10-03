#!/usr/bin/env python3
"""
writings_step0_inventory.py

Writings excavation, Step 0: build the file-level inventory that has never
existed for this folder. Unlike LiveJournal/Day One, which arrived as a
single clean JSON export the whole pipeline was built around, Raw_Source_Data/
Writings is a real folder of real files in a dozen formats -- this script
just walks it and records what's actually there, one row per file, so every
later step has a stable list to work from instead of re-discovering the
folder each time.

Deliberately does nothing else: no text extraction, no format judgment
beyond a coarse bucket (that's Step 0.5). This mirrors the same reasoning
as dayone_reconcile_journals.py needing to exist before dtc could run --
get the real inventory nailed down first, cheaply and mechanically, before
anything downstream depends on it.

Walks the folder recursively (os.walk, stdlib only -- no new dependency),
skips known-junk system files (.DS_Store), and classifies each remaining
file into one of three coarse buckets purely by extension:

  text_convertible  -- .txt .rtf .doc .docx .pdf .highland .fountain
                        (Step 0.5's actual candidate population)
  gdoc_placeholder   -- .gdoc (a Google Drive shortcut, not a real document --
                        needs a separate Drive pull to resolve, out of scope
                        for a local-file pipeline)
  non_literary       -- .xlsx .xls .csv .zip .numbers and anything else not
                        listed above (spreadsheets, archives -- explicitly
                        not idea-triage candidates, same reasoning as photos-
                        only Day One journals or poetry-lyrics being held out
                        by name rather than forced through triage)

Output is idempotent to regenerate (always a full fresh walk, not resumable/
appended-to like the embedding scripts -- a folder walk is cheap enough not
to need resumability).

Usage:
    python3 writings_step0_inventory.py --dry-run
    python3 writings_step0_inventory.py

Project: Personal Archaeology — Writings/Vlog extraction
Status: done
Needs: stdlib only
"""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

SOURCE_ROOT = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Raw Source Data/Writings"
)
OUTPUT_PATH = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Archive Index/writings_step0_inventory.jsonl"
)

SKIP_FILENAMES = {".DS_Store"}

TEXT_CONVERTIBLE_EXTS = {
    ".txt", ".rtf", ".doc", ".docx", ".pdf", ".highland", ".fountain",
    # .abw (AbiWord) added 2026-08-31: these are plain AWML/XML documents
    # holding real prose (e.g. paladincub/reply.abw) -- originally bucketed
    # non_literary and never attempted; Step 0.5 now has an extractor for them.
    ".abw",
}
GDOC_EXTS = {".gdoc"}
# Everything else falls through to non_literary -- deliberately a catch-all,
# not an exhaustive allowlist, so an unexpected extension (e.g. a stray
# .pages or .key file) still gets recorded and bucketed rather than crashing
# or silently vanishing.


def classify_ext(ext: str) -> str:
    ext = ext.lower()
    if ext in TEXT_CONVERTIBLE_EXTS:
        return "text_convertible"
    if ext in GDOC_EXTS:
        return "gdoc_placeholder"
    return "non_literary"


def walk_inventory():
    rows = []
    for dirpath, dirnames, filenames in os.walk(SOURCE_ROOT):
        for filename in sorted(filenames):
            if filename in SKIP_FILENAMES:
                continue
            full_path = Path(dirpath) / filename
            try:
                stat = full_path.stat()
            except OSError as e:
                rows.append({
                    "relative_path": str(full_path.relative_to(SOURCE_ROOT)),
                    "filename": filename,
                    "extension": full_path.suffix.lower(),
                    "bucket": "stat_error",
                    "size_bytes": None,
                    "mtime": None,
                    "error": str(e),
                })
                continue
            ext = full_path.suffix.lower()
            rows.append({
                "relative_path": str(full_path.relative_to(SOURCE_ROOT)),
                "filename": filename,
                "extension": ext,
                "bucket": classify_ext(ext),
                "size_bytes": stat.st_size,
                "mtime": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
            })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="report the inventory summary without writing output",
    )
    args = parser.parse_args()

    if not SOURCE_ROOT.exists():
        raise SystemExit(f"Source root not found: {SOURCE_ROOT}")

    rows = walk_inventory()

    from collections import Counter
    bucket_counts = Counter(r["bucket"] for r in rows)
    ext_counts = Counter(r["extension"] for r in rows)

    print(f"Walked: {SOURCE_ROOT}")
    print(f"Total files found: {len(rows)}\n")
    print("By bucket:")
    for bucket, count in bucket_counts.most_common():
        print(f"  {bucket:<20} {count}")
    print("\nBy extension:")
    for ext, count in ext_counts.most_common():
        label = ext if ext else "(no extension)"
        print(f"  {label:<15} {count}")

    if args.dry_run:
        print("\nDRY RUN -- nothing written.")
        return

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\nWrote {len(rows)} rows to {OUTPUT_PATH}")
    print("Next: writings_step0_5_extract_text.py, which reads this file and")
    print("attempts real text extraction for every text_convertible row.")


if __name__ == "__main__":
    main()

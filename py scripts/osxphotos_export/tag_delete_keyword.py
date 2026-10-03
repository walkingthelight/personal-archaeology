#!/usr/bin/env python3
"""
Adds the keyword "delete_these" to every verified-safe image (present in the
library, confirmed intact on NewSpare) so they can all be found with one
search in Photos.app, selected, and deleted together - instead of going
through 33 separate monthly albums.

Does not remove any existing keywords - reads current keywords per photo and
appends "delete_these" if not already present.

Usage:
    python3 tag_delete_keyword.py           # apply the tag
    python3 tag_delete_keyword.py --dry-run # just print counts, no changes

Project: M2_01 Photos → NewSpare
Status: paused
Needs: pip: photoscript; Photos.app library
"""

import argparse
import csv
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DATA_DIR = str(paths.LOCAL_DATA / "osxphotos_export")  # run data (db/csv/logs), untracked; scripts live in py scripts/osxphotos_export/
DB_PATH = os.path.join(DATA_DIR, "osxphotos_export.db")
RESULTS_CSV = os.path.join(DATA_DIR, "verify_images_results.csv")

IMAGE_EXTS = {".heic", ".png", ".jpg", ".jpeg", ".webp"}
TAG = "delete_these"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT uuid, filepath FROM export_data")
    rows = cur.fetchall()
    image_rows = [r for r in rows if os.path.splitext(r[1])[1].lower() in IMAGE_EXTS]

    exclude_uuids = set()
    if os.path.exists(RESULTS_CSV):
        with open(RESULTS_CSV, newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                exclude_uuids.add(row["uuid"])

    safe_uuids = sorted({uuid for uuid, filepath in image_rows if uuid not in exclude_uuids})
    print(f"Safe-to-delete images to tag: {len(safe_uuids)}")

    if args.dry_run:
        print("Dry run - no tags applied.")
        return

    print("Connecting to Photos.app via photoscript...")
    import photoscript
    photoslib = photoscript.PhotosLibrary()
    if not photoslib.running:
        print("ERROR: Photos.app is not running. Open it (with the M2_01 library) and rerun.")
        return

    tagged = 0
    already_tagged = 0
    errors = []

    for i, uuid in enumerate(safe_uuids, 1):
        try:
            photo = photoscript.Photo(uuid)
            current = photo.keywords or []
            if TAG in current:
                already_tagged += 1
            else:
                photo.keywords = current + [TAG]
                tagged += 1
        except Exception as e:
            errors.append((uuid, str(e)))

        if i % 200 == 0 or i == len(safe_uuids):
            print(f"  [{i}/{len(safe_uuids)}] tagged={tagged} already_tagged={already_tagged} errors={len(errors)}", flush=True)

    print()
    print("=" * 60)
    print(f"Newly tagged:    {tagged}")
    print(f"Already tagged:  {already_tagged}")
    print(f"Errors:          {len(errors)}")
    print("=" * 60)
    if errors:
        for uuid, err in errors[:20]:
            print(f"  {uuid}: {err}")
    print(f"\nIn Photos.app: search '{TAG}' (or File > New Smart Album > Keyword is {TAG}),")
    print("select all results, delete, then empty Recently Deleted.")


if __name__ == "__main__":
    main()

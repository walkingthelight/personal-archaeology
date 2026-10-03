#!/usr/bin/env python3
"""
Creates one Photos album per year-month, containing exactly the verified-safe
image originals (already confirmed present and intact on NewSpare) so they
can be reviewed and deleted through the Photos.app GUI in manageable batches.

This script does NOT delete or modify any photo. It only organizes photos
that are ALREADY in your library into new albums for your review. Photos.app
must be running with the M2_01 library open.

Safe-to-delete = every image in export_data, MINUS:
  - anything logged in verify_images_results.csv (already-deleted-from-source
    entries, or any real problem) - excluded out of caution.

Usage:
    python3 create_delete_albums.py           # create the albums
    python3 create_delete_albums.py --dry-run # just print counts, no albums created

Project: M2_01 Photos → NewSpare
Status: superseded
Needs: pip: photoscript; Photos.app library
"""

import argparse
import csv
import os
import sqlite3
from collections import defaultdict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DATA_DIR = str(paths.LOCAL_DATA / "osxphotos_export")  # run data (db/csv/logs), untracked; scripts live in py scripts/osxphotos_export/
DB_PATH = os.path.join(DATA_DIR, "osxphotos_export.db")
RESULTS_CSV = os.path.join(DATA_DIR, "verify_images_results.csv")

IMAGE_EXTS = {".heic", ".png", ".jpg", ".jpeg", ".webp"}
ALBUM_PREFIX = "SafeToDelete_"


def year_month_from_filepath(filepath):
    # filepath looks like "2024/01 Jan/IMG_1234.HEIC"
    parts = filepath.split("/")
    year = parts[0]
    month_num = parts[1].split(" ")[0]  # "01 Jan" -> "01"
    return f"{year}-{month_num}"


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
    print(f"Excluding {len(exclude_uuids)} UUIDs (already-deleted-from-source or flagged problems).")

    by_month = defaultdict(set)
    for uuid, filepath in image_rows:
        if uuid in exclude_uuids:
            continue
        ym = year_month_from_filepath(filepath)
        by_month[ym].add(uuid)

    total_safe = sum(len(v) for v in by_month.values())
    print(f"Safe-to-delete images: {total_safe}, across {len(by_month)} months.\n")

    for ym in sorted(by_month):
        print(f"  {ym}: {len(by_month[ym])} photos")

    if args.dry_run:
        print("\nDry run - no albums created.")
        return

    print("\nConnecting to Photos.app via photoscript...")
    import photoscript
    photoslib = photoscript.PhotosLibrary()
    if not photoslib.running:
        print("ERROR: Photos.app is not running. Open it (with the M2_01 library) and rerun.")
        return

    for ym in sorted(by_month):
        uuids = by_month[ym]
        album_name = f"{ALBUM_PREFIX}{ym}"
        print(f"Creating album '{album_name}' with {len(uuids)} photos...", flush=True)
        album = photoslib.create_album(album_name)
        photos = [photoscript.Photo(uuid) for uuid in uuids]
        # add in chunks to keep individual AppleScript calls manageable
        chunk_size = 100
        added_total = 0
        for i in range(0, len(photos), chunk_size):
            chunk = photos[i:i + chunk_size]
            added = album.add(chunk)
            added_total += len(added)
        print(f"  -> added {added_total} of {len(uuids)} to '{album_name}'")

    print("\nDone. Review each SafeToDelete_YYYY-MM album in Photos.app, then:")
    print("  1. Select All (Cmd+A)")
    print("  2. Delete (Cmd+Delete) - moves them to Recently Deleted")
    print("  3. Photos menu > Empty Recently Deleted (or the Recently Deleted album's own empty option)")
    print("  4. Check freed space, then move to the next album")


if __name__ == "__main__":
    main()

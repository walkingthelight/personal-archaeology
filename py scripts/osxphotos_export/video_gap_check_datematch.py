#!/usr/bin/env python3
"""
For videos still unmatched after the timestamp (qt_creationdate) and filename
checks, try matching against the "date added to library" timestamp instead of
the capture-date timestamp - since TikTok downloads generally have no camera
capture metadata, and were apparently renamed using a different metadata date
when captured-date wasn't available.

Builds an index of every date-pattern filename already in NewSpare/Videos
(format YYYY.MM.DD HHMM, minute precision) and checks each unmatched video's
date_added (and date_modified as a second candidate) against it, allowing a
few minutes of tolerance.

Read-only.

Usage:
    python3 video_gap_check_datematch.py

Project: M2_01 Photos → NewSpare
Status: unfinished
Needs: pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library
"""

import csv
import os
import re
from datetime import datetime, timedelta
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DATA_DIR = str(paths.LOCAL_DATA / "osxphotos_export")  # run data (db/csv/logs), untracked; scripts live in py scripts/osxphotos_export/
STILL_UNMATCHED_CSV = os.path.join(DATA_DIR, "video_still_unmatched.csv")
FINAL_UNMATCHED_CSV = os.path.join(DATA_DIR, "video_final_unmatched.csv")
LIBRARY_PATH = str(paths.M2_01 / "Photos" / "Photos Library.photoslibrary")
VIDEOS_ROOT = str(paths.NEWSPARE / "Videos")

FILENAME_DATE_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2}) (\d{4})")
TOLERANCE_MINUTES = 3


def build_filename_date_index():
    index = {}  # datetime (minute precision) -> list of paths
    for dirpath, _dirnames, filenames in os.walk(VIDEOS_ROOT):
        for fn in filenames:
            m = FILENAME_DATE_RE.match(fn)
            if not m:
                continue
            year, month, day, hhmm = m.groups()
            hour, minute = int(hhmm[:2]), int(hhmm[2:])
            try:
                dt = datetime(int(year), int(month), int(day), hour, minute)
            except ValueError:
                continue
            index.setdefault(dt, []).append(os.path.join(dirpath, fn))
    return index


def find_match(dt, index, tolerance_minutes=TOLERANCE_MINUTES):
    if dt is None:
        return None
    dt_naive = dt.replace(tzinfo=None, second=0, microsecond=0)
    for delta in range(-tolerance_minutes, tolerance_minutes + 1):
        candidate = dt_naive + timedelta(minutes=delta)
        if candidate in index:
            return index[candidate][0]
    return None


def main():
    print("Building date-pattern filename index from NewSpare/Videos...")
    index = build_filename_date_index()
    print(f"  {len(index)} distinct date-named files indexed.")

    with open(STILL_UNMATCHED_CSV, newline="") as f:
        reader = csv.DictReader(f)
        unmatched_rows = list(reader)
    uuids = [row["uuid"] for row in unmatched_rows]
    print(f"Checking {len(uuids)} still-unmatched videos against date_added / date_modified...")

    print("Loading Photos library...")
    import osxphotos
    photosdb = osxphotos.PhotosDB(LIBRARY_PATH)
    photos = photosdb.photos(uuid=uuids)
    photo_by_uuid = {p.uuid: p for p in photos}

    matched_by_date_added = []
    matched_by_date_modified = []
    still_unmatched = []

    for row in unmatched_rows:
        p = photo_by_uuid.get(row["uuid"])
        if p is None:
            still_unmatched.append(row)
            continue

        match = find_match(p.date_added, index)
        if match:
            matched_by_date_added.append((row, match))
            continue

        match = find_match(p.date_modified, index)
        if match:
            matched_by_date_modified.append((row, match))
            continue

        still_unmatched.append(row)

    print()
    print("=" * 60)
    print(f"Checked:                        {len(unmatched_rows)}")
    print(f"Matched via date_added:          {len(matched_by_date_added)}")
    print(f"Matched via date_modified:       {len(matched_by_date_modified)}")
    print(f"Still unmatched by any method:   {len(still_unmatched)}")
    print("=" * 60)

    if matched_by_date_added:
        print("\nMatched via date_added (first 15):")
        for row, path in matched_by_date_added[:15]:
            print(f"  {row['original_filename']} -> {path}")

    with open(FINAL_UNMATCHED_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["uuid", "original_filename", "date", "path", "hasadjustments"])
        for row in still_unmatched:
            writer.writerow([row["uuid"], row["original_filename"], row["date"], row["path"], row["hasadjustments"]])
    print(f"\nFinal unmatched list written to: {FINAL_UNMATCHED_CSV}")


if __name__ == "__main__":
    main()

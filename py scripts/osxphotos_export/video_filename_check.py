#!/usr/bin/env python3
"""
Cross-checks the videos that didn't match by timestamp (video_gap_results.csv)
against every filename actually present anywhere under /Volumes/NewSpare/Videos,
in case a video (e.g. a TikTok download with a hash-style filename) kept its
original name somewhere instead of being renamed by the video pipeline.

Read-only. Writes a refined "still truly unmatched" list.

Usage:
    python3 video_filename_check.py

Project: M2_01 Photos → NewSpare
Status: unfinished
Needs: external drive: NewSpare
"""

import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DATA_DIR = str(paths.LOCAL_DATA / "osxphotos_export")  # run data (db/csv/logs), untracked; scripts live in py scripts/osxphotos_export/
GAP_CSV = os.path.join(DATA_DIR, "video_gap_results.csv")
STILL_UNMATCHED_CSV = os.path.join(DATA_DIR, "video_still_unmatched.csv")
VIDEOS_ROOT = str(paths.NEWSPARE / "Videos")


def main():
    print(f"Walking {VIDEOS_ROOT} to build filename index...")
    filenames_on_disk = {}  # lowercase filename -> list of full paths
    for dirpath, _dirnames, filenames in os.walk(VIDEOS_ROOT):
        for fn in filenames:
            filenames_on_disk.setdefault(fn.lower(), []).append(os.path.join(dirpath, fn))
    print(f"  {sum(len(v) for v in filenames_on_disk.values())} files indexed.")

    with open(GAP_CSV, newline="") as f:
        reader = csv.DictReader(f)
        unmatched = list(reader)
    print(f"Checking {len(unmatched)} previously-unmatched videos by filename...")

    found_by_filename = []
    still_unmatched = []

    for row in unmatched:
        fn = row["original_filename"]
        if not fn:
            still_unmatched.append(row)
            continue
        key = fn.lower()
        if key in filenames_on_disk:
            found_by_filename.append((row, filenames_on_disk[key]))
        else:
            still_unmatched.append(row)

    print()
    print("=" * 60)
    print(f"Previously unmatched (by timestamp): {len(unmatched)}")
    print(f"Now found by exact filename match:   {len(found_by_filename)}")
    print(f"Still unmatched by either method:     {len(still_unmatched)}")
    print("=" * 60)

    if found_by_filename:
        print("\nFound by filename (first 20):")
        for row, paths in found_by_filename[:20]:
            print(f"  {row['original_filename']} -> {paths[0]}")

    with open(STILL_UNMATCHED_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["uuid", "original_filename", "date", "path", "hasadjustments"])
        for row in still_unmatched:
            writer.writerow([row["uuid"], row["original_filename"], row["date"], row["path"], row["hasadjustments"]])
    print(f"\nRefined unmatched list written to: {STILL_UNMATCHED_CSV}")


if __name__ == "__main__":
    main()

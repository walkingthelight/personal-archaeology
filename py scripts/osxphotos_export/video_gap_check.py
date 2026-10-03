#!/usr/bin/env python3
"""
Compares videos currently present in the M2_01 Photos library against what's
already been captured in /Volumes/NewSpare/Videos, matching by QuickTime
creation timestamp (since NewSpare's videos were renamed to a date-time
scheme by the video pipeline, so filenames don't correspond directly).

Read-only - does not modify the library or NewSpare in any way.

Usage:
    python3 video_gap_check.py

Project: M2_01 Photos → NewSpare
Status: unfinished
Needs: pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library
"""

import csv
import os
from datetime import timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `pa`
from pa import paths  # noqa: E402

LIBRARY_PATH = str(paths.M2_01 / "Photos" / "Photos Library.photoslibrary")
VIDEO_METADATA_CSV = str(paths.NEWSPARE / "Videos" / "Video_Metadata_Export.csv")
DATA_DIR = str(paths.LOCAL_DATA / "osxphotos_export")  # run data (db/csv/logs), untracked; scripts live in py scripts/osxphotos_export/
RESULTS_CSV = os.path.join(DATA_DIR, "video_gap_results.csv")


def load_newspare_timestamps():
    """Returns a dict of {iso_second_utc: [row dicts]} from the metadata CSV."""
    lookup = {}
    with open(VIDEO_METADATA_CSV, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ct = row.get("creation_time", "").strip()
            if not ct:
                continue
            # creation_time like 2024-01-12T06:08:39.000000Z
            try:
                ts = ct.replace("Z", "+00:00")
                # truncate fractional seconds for matching
                if "." in ts:
                    base, rest = ts.split(".", 1)
                    tz = rest[rest.index("+"):] if "+" in rest else ""
                    ts = base + tz
                from datetime import datetime
                dt = datetime.fromisoformat(ts).astimezone(timezone.utc)
            except Exception:
                continue
            key = dt.strftime("%Y-%m-%dT%H:%M:%S")
            lookup.setdefault(key, []).append(row)
    return lookup


def main():
    print("Loading NewSpare video metadata CSV...")
    newspare_lookup = load_newspare_timestamps()
    print(f"  {sum(len(v) for v in newspare_lookup.values())} rows, "
          f"{len(newspare_lookup)} distinct timestamps")

    print("Loading Photos library (this may take a bit)...")
    import osxphotos
    photosdb = osxphotos.PhotosDB(LIBRARY_PATH)
    videos = photosdb.photos(images=False, movies=True)
    present_videos = [p for p in videos if not p.ismissing]
    print(f"  {len(videos)} total video assets, {len(present_videos)} present locally")

    matched = []
    unmatched = []

    for p in present_videos:
        if p.date is None:
            unmatched.append(p)
            continue
        dt_utc = p.date.astimezone(timezone.utc)
        key = dt_utc.strftime("%Y-%m-%dT%H:%M:%S")
        if key in newspare_lookup:
            matched.append(p)
        else:
            unmatched.append(p)

    print()
    print("=" * 60)
    print(f"Present videos in library: {len(present_videos)}")
    print(f"Matched in NewSpare/Videos: {len(matched)}")
    print(f"NOT found in NewSpare/Videos: {len(unmatched)}")
    print("=" * 60)

    with open(RESULTS_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["uuid", "original_filename", "date", "path", "hasadjustments"])
        for p in unmatched:
            writer.writerow([p.uuid, p.original_filename, p.date, p.path, p.hasadjustments])

    print(f"Unmatched video details written to: {RESULTS_CSV}")


if __name__ == "__main__":
    main()

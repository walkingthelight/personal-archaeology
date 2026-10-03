#!/usr/bin/env python3
"""
Copies the 640 videos identified as not yet in NewSpare/Videos (from
video_final_unmatched.csv) into NewSpare/Videos, following the exact same
dating rule as the existing pipeline (media_audit.py): try ffprobe's
creation_time first, then mediainfo's date fields, using that as the
filename (YYYY.MM.DD HHMM, matching the existing convention).

Unlike the original pipeline, this does NOT fall back to filesystem
modification time when no real captured-date metadata exists - that fallback
produced meaningless "processing day" timestamps, not real dates. Files with
no real captured-date metadata keep their original filename instead.

This COPIES files - it does not touch or delete anything in the source
Photos library. Re-encoding to a uniform codec (H265) is a separate later
step.

Usage:
    python3 export_remaining_videos.py --dry-run   # preview only, no copying
    python3 export_remaining_videos.py              # actually copy

Project: M2_01 Photos → NewSpare
Status: unfinished
Needs: programs: ffprobe, mediainfo; external drive: NewSpare
"""

import argparse
import csv
import json
import os
import shutil
import subprocess
from datetime import datetime
from shutil import which
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DATA_DIR = str(paths.LOCAL_DATA / "osxphotos_export")  # run data (db/csv/logs), untracked; scripts live in py scripts/osxphotos_export/
UNMATCHED_CSV = os.path.join(DATA_DIR, "video_final_unmatched.csv")
MANIFEST_CSV = os.path.join(DATA_DIR, "video_export_manifest.csv")
VIDEOS_ROOT = str(paths.NEWSPARE / "Videos")
FFPROBE_BIN = "/Applications/ffmpegstuff/ffprobe" if os.path.exists("/Applications/ffmpegstuff/ffprobe") else "ffprobe"


def ffprobe_creation_time(path):
    try:
        out = subprocess.run(
            [FFPROBE_BIN, "-v", "quiet", "-print_format", "json", "-show_format", path],
            capture_output=True, text=True, timeout=60,
        ).stdout
        data = json.loads(out)
    except Exception:
        return "", ""

    tags = (data.get("format") or {}).get("tags") or {}
    ct = tags.get("creation_time")
    if not ct:
        return "", ""

    s = str(ct).strip()
    for fmtstr in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(s, fmtstr)
            return dt.strftime("%Y.%m.%d %H%M"), "FFPROBE_creation_time"
        except Exception:
            continue
    return "", ""


def mediainfo_creation_time(path):
    if not which("mediainfo"):
        return "", ""
    try:
        out = subprocess.run(
            ["mediainfo", "--Output=JSON", path],
            capture_output=True, text=True, timeout=60,
        ).stdout
        data = json.loads(out)
    except Exception:
        return "", ""

    tracks = ((data.get("media") or {}).get("track")) or []
    if not isinstance(tracks, list):
        return "", ""

    priority_keys = [
        "Recorded_Date", "Encoded_Date", "Tagged_Date",
        "Mastered_Date", "File_Created_Date", "File_Created_Date_Local",
    ]
    raw_val, raw_key = "", ""
    for key in priority_keys:
        for t in tracks:
            if isinstance(t, dict) and t.get(key):
                raw_val, raw_key = str(t[key]).strip(), key
                break
        if raw_val:
            break
    if not raw_val:
        return "", ""

    candidate = raw_val.replace("UTC", "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            dt = datetime.strptime(candidate, fmt)
            return dt.strftime("%Y.%m.%d %H%M"), f"MEDIAINFO_{raw_key}"
        except Exception:
            continue
    return "", ""


def unique_dest_path(dest_dir, filename):
    base, ext = os.path.splitext(filename)
    candidate = os.path.join(dest_dir, filename)
    n = 2
    while os.path.exists(candidate):
        candidate = os.path.join(dest_dir, f"{base} ({n}){ext}")
        n += 1
    return candidate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    with open(UNMATCHED_CSV, newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    print(f"{len(rows)} videos to process.")

    manifest = []
    dated = 0
    kept_original_name = 0
    skipped_missing = 0
    errors = []

    for i, row in enumerate(rows, 1):
        src = row["path"]
        if not src or not os.path.exists(src):
            skipped_missing += 1
            continue

        ext = os.path.splitext(src)[1]
        date_str, source_label = ffprobe_creation_time(src)
        if not date_str:
            date_str, source_label = mediainfo_creation_time(src)

        if date_str:
            filename = f"{date_str}{ext}"
            year, month_num = date_str.split(".")[0], date_str.split(".")[1]
            dated += 1
        else:
            filename = row["original_filename"] or os.path.basename(src)
            source_label = "NONE_KEPT_ORIGINAL_NAME"
            # file for organization using the library's own date field
            try:
                lib_dt = datetime.fromisoformat(row["date"])
                year, month_num = f"{lib_dt.year}", f"{lib_dt.month:02d}"
            except Exception:
                year, month_num = "unknown_date", "unknown"
            kept_original_name += 1

        month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
                       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        try:
            month_label = f"{month_num} {month_names[int(month_num)]}"
        except Exception:
            month_label = month_num
        dest_dir = os.path.join(VIDEOS_ROOT, year, month_label)

        if args.dry_run:
            manifest.append((row["uuid"], src, os.path.join(dest_dir, filename), source_label))
        else:
            try:
                os.makedirs(dest_dir, exist_ok=True)
                dest_path = unique_dest_path(dest_dir, filename)
                shutil.copy2(src, dest_path)
                manifest.append((row["uuid"], src, dest_path, source_label))
            except Exception as e:
                errors.append((row["uuid"], src, str(e)))

        if i % 25 == 0 or i == len(rows):
            print(f"  [{i}/{len(rows)}] dated={dated} kept_name={kept_original_name} "
                  f"skipped={skipped_missing} errors={len(errors)}", flush=True)

    with open(MANIFEST_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["uuid", "source_path", "dest_path", "date_source"])
        writer.writerows(manifest)

    print()
    print("=" * 60)
    print(f"Total processed:          {len(rows)}")
    print(f"Dated via ffprobe/mediainfo: {dated}")
    print(f"Kept original filename:   {kept_original_name}")
    print(f"Skipped (source missing): {skipped_missing}")
    print(f"Errors:                   {len(errors)}")
    print("=" * 60)
    print(f"Manifest written to: {MANIFEST_CSV}")
    if args.dry_run:
        print("\nDry run - no files were copied.")


if __name__ == "__main__":
    main()

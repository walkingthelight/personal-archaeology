#!/usr/bin/env python3
"""
Verifies exported IMAGE files (HEIC/JPG/PNG/WEBP) on NewSpare against their
source files in the Photos library. Videos are intentionally out of scope.

Fixes vs. the previous version:
  - Photos with edits (filename contains "_edited") are compared against
    photo.path_edited (the actual edited rendition), not photo.path (the
    unedited original) - comparing those was never going to match.
  - Dropped the sips-based "deep" pixel check: sips's PNG output isn't
    byte-deterministic (it embeds its own metadata/profile chunks per
    conversion), so hashing the converted output doesn't isolate pixel
    content and produces false positives. Existence + size is the
    meaningful signal here.
  - Source photos already deleted from the library since export are
    reported separately as informational (nothing to reclaim, not a risk)
    rather than lumped in with real problems.
  - Size differences are bucketed: minor drift (<2%, expected from Photos.app/
    OS touching master files since the Nov 2025 export) vs significant
    (>=2%, worth a manual look) instead of flagging every tiny diff.

Usage:
    python3 verify_images.py

Project: M2_01 Photos → NewSpare
Status: paused
Needs: pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library
"""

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
LIBRARY_PATH = str(paths.M2_01 / "Photos" / "Photos Library.photoslibrary")
EXPORT_ROOT = str(paths.NEWSPARE / "Photos")

IMAGE_EXTS = {".heic", ".png", ".jpg", ".jpeg", ".webp"}
DRIFT_THRESHOLD_PCT = 2.0


def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT uuid, filepath, src_size FROM export_data")
    rows = cur.fetchall()

    image_rows = [r for r in rows if os.path.splitext(r[1])[1].lower() in IMAGE_EXTS]
    print(f"{len(image_rows)} exported image files on record (of {len(rows)} total rows).")

    print("Loading Photos library to resolve source file paths (one-time cost)...")
    import osxphotos
    photosdb = osxphotos.PhotosDB(LIBRARY_PATH)
    uuids = list({r[0] for r in image_rows})
    photos = photosdb.photos(uuid=uuids)
    photo_by_uuid = {p.uuid: p for p in photos}
    print(f"Resolved {len(photo_by_uuid)} of {len(uuids)} UUIDs in library.")

    ok = 0
    minor_drift = 0
    already_deleted = []
    problems = []

    for i, (uuid, filepath, _src_size) in enumerate(image_rows, 1):
        dest_path = os.path.join(EXPORT_ROOT, filepath)
        photo = photo_by_uuid.get(uuid)
        is_edited_export = "_edited" in os.path.basename(filepath).lower()

        if photo is None:
            already_deleted.append(("ALREADY_DELETED_FROM_SOURCE", uuid, filepath, "", ""))
            continue

        if is_edited_export:
            src_path = photo.path_edited
            if not src_path:
                problems.append(("NO_EDITED_RENDER_FOUND", uuid, filepath, photo.path, ""))
                continue
        else:
            src_path = photo.path
            if not src_path:
                problems.append(("SOURCE_HAS_NO_LOCAL_FILE", uuid, filepath, "", ""))
                continue

        if not os.path.exists(dest_path):
            problems.append(("DEST_MISSING", uuid, filepath, src_path, ""))
            continue
        if not os.path.exists(src_path):
            problems.append(("SOURCE_FILE_MISSING", uuid, filepath, src_path, ""))
            continue

        src_sz = os.path.getsize(src_path)
        dest_sz = os.path.getsize(dest_path)

        if dest_sz >= src_sz:
            ok += 1
        else:
            pct_smaller = ((src_sz - dest_sz) / src_sz) * 100
            if pct_smaller < DRIFT_THRESHOLD_PCT:
                minor_drift += 1
            else:
                problems.append(("SIGNIFICANT_SIZE_DIFF", uuid, filepath, src_sz, dest_sz))

        if i % 500 == 0 or i == len(image_rows):
            print(f"  [{i}/{len(image_rows)}] ok={ok} minor_drift={minor_drift} "
                  f"already_deleted={len(already_deleted)} problems={len(problems)}", flush=True)

    with open(RESULTS_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["status", "uuid", "filepath", "detail_a", "detail_b"])
        writer.writerows(problems)
        writer.writerows(already_deleted)

    print()
    print("=" * 60)
    print(f"Total images checked:        {len(image_rows)}")
    print(f"OK (same size or grew):      {ok}")
    print(f"Minor drift (<{DRIFT_THRESHOLD_PCT}%, benign): {minor_drift}")
    print(f"Already deleted from source: {len(already_deleted)} (nothing to reclaim, not a risk)")
    print(f"Real problems needing review: {len(problems)}")
    print("=" * 60)
    print(f"Full details (problems + already-deleted list) written to: {RESULTS_CSV}")


if __name__ == "__main__":
    main()

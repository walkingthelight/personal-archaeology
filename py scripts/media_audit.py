#!/usr/bin/env python3
"""
Video_Audit (portable, run-from-root)

Behavior:
- Assumes you run this script from the audit root (e.g., /Volumes/NewSpare/Videos).
- Recursively scans ALL files under the root (regardless of extension).
- Skips:
  - this script file itself
  - the output CSV (if present)
  - macOS metadata files like .DS_Store (configurable)
- For each file:
  - Runs ffprobe first to extract stream/technical metadata.
  - If fields like Recorded Date or Rotation are blank, optionally uses mediainfo as fallback.
  - Writes one CSV for everything: Video_Audit.csv (in the root).

Requirements:
- ffprobe available in PATH (brew install ffmpeg)
- Optional fallback: mediainfo available in PATH (brew install mediainfo)

Columns (per your Video_Audit spec):
Filename, File Path, Video Stream Count, Video Codec, Width, Height, Rotation,
Effective Width, Effective Height, Orientation, Resolution Class, Resolution Label,
Recorded Date (YYYY.MM.DD HHMM), Recorded Date Source, File Modified,
Status, Notes

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: programs: ffprobe, mediainfo
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Tuple, List


OUTPUT_CSV_NAME = "Video_Audit.csv"

# Things to skip (in addition to the script and output CSV)
SKIP_FILENAMES = {".DS_Store"}
SKIP_DIRNAMES = {".Spotlight-V100", ".Trashes", ".fseventsd"}


@dataclass
class Row:
    filename: str
    file_path: str
    video_stream_count: int
    video_codec: str
    width: str
    height: str
    rotation: str
    effective_width: str
    effective_height: str
    orientation: str
    resolution_class: str
    resolution_label: str
    recorded_date: str
    recorded_date_source: str
    file_modified: str
    status: str
    notes: str


def which(cmd: str) -> bool:
    return subprocess.call(["/usr/bin/which", cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def run_cmd(args: List[str]) -> Tuple[int, str, str]:
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.returncode, p.stdout, p.stderr


def safe_mtime_str(path: Path) -> str:
    try:
        ts = path.stat().st_mtime
        return datetime.fromtimestamp(ts).strftime("%Y.%m.%d %H%M")
    except Exception:
        return ""


def classify_resolution(eff_w: Optional[int], eff_h: Optional[int]) -> Tuple[str, str, str]:
    """
    Returns: (orientation, resolution_class, resolution_label)
    Orientation:
      - Portrait if H > W
      - Landscape if W > H
      - Square if equal (and non-null)
    Resolution label uses effective HEIGHT (common convention: 720p, 1080p, 2160p).
    Resolution class buckets (based on effective height):
      SD < 720
      HD 720-1079
      4K 2160
      5K 2880
      6K 3160-ish (varies) -> we bucket 3000-3499 as 6K
      8K 4320
    """
    if eff_w is None or eff_h is None:
        return "", "", ""

    if eff_w == eff_h:
        orientation = "Square"
    elif eff_h > eff_w:
        orientation = "Portrait"
    else:
        orientation = "Landscape"

    # Resolution label
    res_label = f"{eff_h}p"

    # Resolution class (simple, deterministic buckets)
    if eff_h < 720:
        res_class = "SD"
    elif 720 <= eff_h < 1080:
        res_class = "HD"
    elif 1080 <= eff_h < 2160:
        # still "HD" in everyday talk; keep deterministic and simple
        res_class = "HD"
    elif 2160 <= eff_h < 2880:
        res_class = "4K"
    elif 2880 <= eff_h < 3000:
        res_class = "5K"
    elif 3000 <= eff_h < 4000:
        res_class = "6K"
    elif 4000 <= eff_h < 4320:
        # uncommon bucket, but keep deterministic
        res_class = "6K"
    else:
        res_class = "8K"

    return orientation, res_class, res_label


def parse_ffprobe_rotation(stream: dict) -> Optional[int]:
    """
    Rotation can appear as:
    - stream['tags']['rotate'] (string)
    - stream['side_data_list'] entries with rotation (display matrix)
    We return an int if found; else None.
    """
    # tags.rotate
    tags = stream.get("tags") or {}
    rot = tags.get("rotate")
    if rot is not None:
        try:
            return int(str(rot).strip())
        except Exception:
            pass

    # side_data_list rotation
    for sd in (stream.get("side_data_list") or []):
        if isinstance(sd, dict):
            if "rotation" in sd:
                try:
                    return int(sd["rotation"])
                except Exception:
                    pass

    return None


def ffprobe_file(path: Path) -> Tuple[Optional[dict], str]:
    """
    Returns (parsed_json, error_message).
    If ffprobe isn't available or fails, parsed_json is None.
    """
    if not which("ffprobe"):
        return None, "ffprobe not found in PATH"

    args = [
        "ffprobe",
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        "-show_entries",
        # show_entries isn't strictly necessary with show_streams/show_format, but kept explicit
        "format:stream",
        str(path),
    ]
    rc, out, err = run_cmd(args)
    if rc != 0:
        return None, err.strip() or f"ffprobe failed (rc={rc})"
    try:
        return json.loads(out), ""
    except Exception as e:
        return None, f"ffprobe JSON parse error: {type(e).__name__}: {e}"


def mediainfo_creation_time(path: Path) -> Tuple[str, str]:
    """
    Attempts to pull a creation/recorded date from mediainfo.
    Returns (recorded_date_YYYY.MM.DD_HHMM, source_label) or ("","") if unavailable.
    """
    if not which("mediainfo"):
        return "", ""

    # Ask for a JSON view and then scan a deterministic list of common keys.
    # This stays mechanical: fixed priority list, no guessing.
    rc, out, err = run_cmd(["mediainfo", "--Output=JSON", str(path)])
    if rc != 0:
        return "", ""

    try:
        data = json.loads(out)
    except Exception:
        return "", ""

    tracks = (((data.get("media") or {}).get("track")) or [])
    if not isinstance(tracks, list):
        return "", ""

    # Look across tracks for common date fields in a fixed order.
    # We use the first value encountered in this priority list.
    priority_keys = [
        "Recorded_Date",
        "Encoded_Date",
        "Tagged_Date",
        "Mastered_Date",
        "File_Created_Date",
        "File_Created_Date_Local",
    ]

    raw_val = ""
    raw_key = ""
    for key in priority_keys:
        for t in tracks:
            if isinstance(t, dict) and key in t and t[key]:
                raw_val = str(t[key]).strip()
                raw_key = key
                break
        if raw_val:
            break

    if not raw_val:
        return "", ""

    # Attempt to parse common mediainfo patterns (deterministic parsing attempts).
    # Examples may include:
    # "UTC 2020-01-02 03:04:05"
    # "2020-01-02 03:04:05"
    # "2020-01-02T03:04:05Z"
    candidate = raw_val.replace("UTC", "").strip()

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            dt = datetime.strptime(candidate, fmt)
            return dt.strftime("%Y.%m.%d %H%M"), f"MEDIAINFO_{raw_key}"
        except Exception:
            continue

    # If we can't parse it, leave blank (mechanical: no heuristics)
    return "", ""


def ffprobe_creation_time(ff: dict) -> Tuple[str, str]:
    """
    Attempts to pull creation_time from ffprobe format tags.
    Returns (recorded_date_YYYY.MM.DD_HHMM, source_label) or ("","").
    """
    fmt = ff.get("format") or {}
    tags = fmt.get("tags") or {}
    ct = tags.get("creation_time")
    if not ct:
        return "", ""

    # Common: "2022-01-02T20:04:05.000000Z"
    s = str(ct).strip()
    # deterministic parse attempts
    for fmtstr in (
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(s, fmtstr)
            return dt.strftime("%Y.%m.%d %H%M"), "FFPROBE_creation_time"
        except Exception:
            continue

    return "", ""


def audit_one_file(path: Path) -> Row:
    filename = path.name
    file_path = str(path.resolve())
    file_modified = safe_mtime_str(path)

    ff, ff_err = ffprobe_file(path)
    if ff is None:
        return Row(
            filename=filename,
            file_path=file_path,
            video_stream_count=0,
            video_codec="",
            width="",
            height="",
            rotation="",
            effective_width="",
            effective_height="",
            orientation="",
            resolution_class="",
            resolution_label="",
            recorded_date="",
            recorded_date_source="",
            file_modified=file_modified,
            status="ERROR",
            notes=ff_err,
        )

    streams = ff.get("streams") or []
    video_streams = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"]

    if not video_streams:
        return Row(
            filename=filename,
            file_path=file_path,
            video_stream_count=0,
            video_codec="",
            width="",
            height="",
            rotation="",
            effective_width="",
            effective_height="",
            orientation="",
            resolution_class="",
            resolution_label="",
            recorded_date="",
            recorded_date_source="",
            file_modified=file_modified,
            status="NO_VIDEO",
            notes="",
        )

    # Video stream count and codecs
    codecs = []
    for vs in video_streams:
        c = vs.get("codec_name") or ""
        if c:
            codecs.append(str(c).strip())
    codec_str = ";".join(sorted(set(codecs))) if codecs else ""

    # Use first video stream for width/height/rotation (deterministic)
    vs0 = video_streams[0]
    w = vs0.get("width")
    h = vs0.get("height")

    width = str(w) if w is not None else ""
    height = str(h) if h is not None else ""

    rot = parse_ffprobe_rotation(vs0)
    rotation = str(rot) if rot is not None else ""

    eff_w: Optional[int] = None
    eff_h: Optional[int] = None
    if isinstance(w, int) and isinstance(h, int):
        if rot in (90, 270, -90):
            eff_w, eff_h = h, w
        else:
            eff_w, eff_h = w, h

    effective_width = str(eff_w) if eff_w is not None else ""
    effective_height = str(eff_h) if eff_h is not None else ""

    orientation, res_class, res_label = classify_resolution(eff_w, eff_h)

    # Recorded date: ffprobe first, then mediainfo, then FS modified
    recorded_date, recorded_source = ffprobe_creation_time(ff)

    if not recorded_date:
        mi_date, mi_source = mediainfo_creation_time(path)
        if mi_date:
            recorded_date, recorded_source = mi_date, mi_source

    if not recorded_date and file_modified:
        recorded_date = file_modified
        recorded_source = "FS_MODIFIED"

    if not recorded_date:
        recorded_source = "NONE"

    return Row(
        filename=filename,
        file_path=file_path,
        video_stream_count=len(video_streams),
        video_codec=codec_str,
        width=width,
        height=height,
        rotation=rotation,
        effective_width=effective_width,
        effective_height=effective_height,
        orientation=orientation,
        resolution_class=res_class,
        resolution_label=res_label,
        recorded_date=recorded_date,
        recorded_date_source=recorded_source,
        file_modified=file_modified,
        status="OK",
        notes="",
    )


def iter_all_files(root: Path, script_path: Path, output_csv: Path):
    for p in root.rglob("*"):
        if not p.is_file():
            continue

        if p.name in SKIP_FILENAMES:
            continue

        # Skip special dirs anywhere in path
        if any(part in SKIP_DIRNAMES for part in p.parts):
            continue

        # Skip the script itself and the output CSV
        try:
            if p.resolve() == script_path.resolve():
                continue
        except Exception:
            pass

        try:
            if p.resolve() == output_csv.resolve():
                continue
        except Exception:
            pass

        yield p


def main() -> None:
    root = Path.cwd()
    script_path = Path(__file__)
    output_csv = (root / OUTPUT_CSV_NAME).resolve()

    rows: list[Row] = []

    for file_path in iter_all_files(root, script_path, output_csv):
        rows.append(audit_one_file(file_path))

    # Write CSV
    with output_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "Filename",
            "File Path",
            "Video Stream Count",
            "Video Codec",
            "Width",
            "Height",
            "Rotation",
            "Effective Width",
            "Effective Height",
            "Orientation",
            "Resolution Class",
            "Resolution Label",
            "Recorded Date",
            "Recorded Date Source",
            "File Modified",
            "Status",
            "Notes",
        ])
        for r in rows:
            w.writerow([
                r.filename,
                r.file_path,
                r.video_stream_count,
                r.video_codec,
                r.width,
                r.height,
                r.rotation,
                r.effective_width,
                r.effective_height,
                r.orientation,
                r.resolution_class,
                r.resolution_label,
                r.recorded_date,
                r.recorded_date_source,
                r.file_modified,
                r.status,
                r.notes,
            ])

    # Basic summary
    ok = sum(1 for r in rows if r.status == "OK")
    no_video = sum(1 for r in rows if r.status == "NO_VIDEO")
    err = sum(1 for r in rows if r.status == "ERROR")

    print("Done.")
    print(f"Root: {root}")
    print(f"Output: {output_csv}")
    print(f"Files scanned: {len(rows)} | OK: {ok} | NO_VIDEO: {no_video} | ERROR: {err}")
    if not which("mediainfo"):
        print("Note: mediainfo not found; fallback metadata filling is disabled.")


if __name__ == "__main__":
    main()

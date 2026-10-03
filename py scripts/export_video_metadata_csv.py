#!/usr/bin/env python3
"""
export_video_metadata_csv.py — Export ffprobe metadata for all files under a root to ONE CSV.

Goal:
- Walk a folder tree (all filetypes; excluding this script)
- Run ffprobe per file (with timeout)
- Detect whether a file has a video stream
- Export useful container + stream metadata + key iPhone QuickTime tags to a CSV
- Record counts of video/audio/data/subtitle/unknown tracks to support later remux decisions

Notes:
- This is "metadata first" so you can later remux MOV -> MP4 and drop data tracks confidently.
- ffprobe is the source of truth for what's inside the file.

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: pip: tqdm; programs: ffprobe; external drive: NewSpare
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

try:
    from tqdm import tqdm
except Exception:
    tqdm = None  # optional


DEFAULT_ROOT = paths.NEWSPARE / "Videos"
DEFAULT_FFPROBE = "/Applications/ffmpegstuff/ffprobe"
DEFAULT_TIMEOUT = 60  # seconds


# ----------------------
# Helpers
# ----------------------

def iter_files(root: Path, exclude_names: set[str]) -> Iterable[Path]:
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.name in exclude_names:
            continue
        # Skip macOS metadata files
        if p.name in {".DS_Store"}:
            continue
        yield p


def run_ffprobe_json(ffprobe_bin: str, path: Path, timeout: int) -> Tuple[Optional[dict], Optional[str]]:
    """
    Returns (json_dict, error_string).
    """
    args = [
        ffprobe_bin,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        "-show_chapters",
        str(path),
    ]
    try:
        p = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None, f"TIMEOUT({timeout}s)"
    except FileNotFoundError:
        return None, f"FFPROBE_NOT_FOUND({ffprobe_bin})"
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"

    if p.returncode != 0:
        err = (p.stderr or "").strip()
        if not err:
            err = f"ffprobe returncode={p.returncode}"
        return None, err

    out = (p.stdout or "").strip()
    if not out:
        return None, "EMPTY_FFPROBE_OUTPUT"

    try:
        return json.loads(out), None
    except json.JSONDecodeError as e:
        return None, f"JSON_DECODE_ERROR: {e}"


def safe_get(d: Optional[dict], *keys: str) -> Optional[str]:
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    if cur is None:
        return None
    return str(cur)


def first_stream(streams: List[dict], codec_type: str) -> Optional[dict]:
    for s in streams:
        if s.get("codec_type") == codec_type:
            return s
    return None


def parse_rotation(stream: dict) -> Optional[str]:
    # ffprobe sometimes reports rotation as:
    # stream["tags"]["rotate"] or in side_data_list displaymatrix
    tags = stream.get("tags") or {}
    if isinstance(tags, dict) and "rotate" in tags:
        return str(tags.get("rotate"))

    side = stream.get("side_data_list") or []
    if isinstance(side, list):
        for item in side:
            if not isinstance(item, dict):
                continue
            # There are different keys across ffprobe versions
            if "rotation" in item:
                return str(item.get("rotation"))
            if item.get("side_data_type") == "Display Matrix" and "rotation" in item:
                return str(item.get("rotation"))
            # Your ffprobe output shows: displaymatrix: rotation of -180.00 degrees
            # In JSON, it often ends up as {"side_data_type":"Display Matrix","rotation":-180}
    return None


def detect_dolby_vision(stream: dict) -> Optional[str]:
    # ffprobe sometimes exposes Dolby Vision info in side_data_list.
    side = stream.get("side_data_list") or []
    if not isinstance(side, list):
        return None
    for item in side:
        if not isinstance(item, dict):
            continue
        sdt = str(item.get("side_data_type", "")).lower()
        if "dovi" in sdt or "dolby vision" in sdt:
            # return a compact-ish representation
            # (don’t dump huge blobs into CSV)
            keys = ["dv_profile", "profile", "level", "rpu_present_flag", "el_present_flag", "bl_present_flag"]
            parts = []
            for k in keys:
                if k in item:
                    parts.append(f"{k}={item[k]}")
            return "DolbyVision" + (":" + ",".join(parts) if parts else "")
        # some builds label it "DOVI configuration record"
        if "dovi configuration record" in sdt:
            return "DolbyVision"
    return None


def join_list(values: List[str]) -> str:
    return ";".join([v for v in values if v])


def stream_counts(streams: List[dict]) -> dict:
    counts = {
        "video": 0,
        "audio": 0,
        "subtitle": 0,
        "data": 0,
        "attachment": 0,
        "unknown": 0,
        "codec_none": 0,
    }
    for s in streams:
        ct = s.get("codec_type")
        codec_name = s.get("codec_name")
        if codec_name in (None, "none"):
            counts["codec_none"] += 1

        if ct == "video":
            counts["video"] += 1
        elif ct == "audio":
            counts["audio"] += 1
        elif ct == "subtitle":
            counts["subtitle"] += 1
        elif ct == "data":
            counts["data"] += 1
        elif ct == "attachment":
            counts["attachment"] += 1
        else:
            counts["unknown"] += 1
    return counts


def audio_stream_summary(streams: List[dict]) -> Tuple[str, str, str, str]:
    """
    Returns semicolon-delimited summaries:
    - audio_codecs
    - audio_channels
    - audio_sample_rates
    - audio_bit_rates
    """
    codecs: List[str] = []
    chans: List[str] = []
    rates: List[str] = []
    brs: List[str] = []

    for s in streams:
        if s.get("codec_type") != "audio":
            continue
        codecs.append(str(s.get("codec_name") or s.get("codec_tag_string") or ""))
        chans.append(str(s.get("channels") or ""))
        rates.append(str(s.get("sample_rate") or ""))
        brs.append(str(s.get("bit_rate") or ""))

    return join_list(codecs), join_list(chans), join_list(rates), join_list(brs)


@dataclass
class Row:
    status: str
    error: str
    file_path: str
    file_name: str
    ext: str
    file_size_bytes: str
    mtime_local: str

    # container/format
    format_name: str
    duration_s: str
    overall_bit_rate: str

    # key tags (QuickTime / iPhone)
    creation_time: str
    qt_creationdate: str
    make: str
    model: str
    software: str
    location_iso6709: str
    location_accuracy_m: str

    # primary video
    video_codec: str
    video_profile: str
    pix_fmt: str
    color_primaries: str
    color_transfer: str
    color_space: str
    width: str
    height: str
    fps: str
    rotation: str
    dolby_vision: str

    # audio summary
    audio_codecs: str
    audio_channels: str
    audio_sample_rates: str
    audio_bit_rates: str

    # stream counts
    stream_count_total: str
    stream_video: str
    stream_audio: str
    stream_subtitle: str
    stream_data: str
    stream_attachment: str
    stream_unknown: str
    stream_codec_none: str


def build_row(path: Path, ffj: Optional[dict], err: Optional[str]) -> Row:
    st = "OK" if ffj and not err else "ERR"
    error = err or ""

    try:
        size = path.stat().st_size
        mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        size = 0
        mtime = ""

    fmt = (ffj or {}).get("format") or {}
    streams = (ffj or {}).get("streams") or []
    if not isinstance(streams, list):
        streams = []

    tags = fmt.get("tags") or {}
    if not isinstance(tags, dict):
        tags = {}

    v0 = first_stream(streams, "video") or {}
    vtags = v0.get("tags") or {}
    if not isinstance(vtags, dict):
        vtags = {}

    rot = parse_rotation(v0) if v0 else None
    dv = detect_dolby_vision(v0) if v0 else None

    # fps: prefer avg_frame_rate; fallback r_frame_rate
    fps = ""
    afr = v0.get("avg_frame_rate")
    rfr = v0.get("r_frame_rate")
    if isinstance(afr, str) and afr != "0/0":
        fps = afr
    elif isinstance(rfr, str) and rfr != "0/0":
        fps = rfr

    counts = stream_counts(streams)
    audio_codecs, audio_channels, audio_sample_rates, audio_bit_rates = audio_stream_summary(streams)

    return Row(
        status=st,
        error=error,

        file_path=str(path),
        file_name=path.name,
        ext=path.suffix.lower(),
        file_size_bytes=str(size),
        mtime_local=mtime,

        format_name=str(fmt.get("format_name") or ""),
        duration_s=str(fmt.get("duration") or ""),
        overall_bit_rate=str(fmt.get("bit_rate") or ""),

        creation_time=str(tags.get("creation_time") or ""),
        qt_creationdate=str(tags.get("com.apple.quicktime.creationdate") or ""),
        make=str(tags.get("com.apple.quicktime.make") or ""),
        model=str(tags.get("com.apple.quicktime.model") or ""),
        software=str(tags.get("com.apple.quicktime.software") or ""),
        location_iso6709=str(tags.get("com.apple.quicktime.location.ISO6709") or ""),
        location_accuracy_m=str(tags.get("com.apple.quicktime.location.accuracy.horizontal") or ""),

        video_codec=str(v0.get("codec_name") or ""),
        video_profile=str(v0.get("profile") or ""),
        pix_fmt=str(v0.get("pix_fmt") or ""),
        color_primaries=str(v0.get("color_primaries") or ""),
        color_transfer=str(v0.get("color_transfer") or ""),
        color_space=str(v0.get("color_space") or ""),
        width=str(v0.get("width") or ""),
        height=str(v0.get("height") or ""),
        fps=str(fps or ""),
        rotation=str(rot or ""),
        dolby_vision=str(dv or ""),

        audio_codecs=audio_codecs,
        audio_channels=audio_channels,
        audio_sample_rates=audio_sample_rates,
        audio_bit_rates=audio_bit_rates,

        stream_count_total=str(len(streams)),
        stream_video=str(counts["video"]),
        stream_audio=str(counts["audio"]),
        stream_subtitle=str(counts["subtitle"]),
        stream_data=str(counts["data"]),
        stream_attachment=str(counts["attachment"]),
        stream_unknown=str(counts["unknown"]),
        stream_codec_none=str(counts["codec_none"]),
    )


def write_csv(rows: List[Row], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fields = list(Row.__annotations__.keys())
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r.__dict__)


# ----------------------
# Main
# ----------------------

def main() -> None:
    parser = argparse.ArgumentParser(prog="export_video_metadata_csv")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Root folder to scan")
    parser.add_argument("--ffprobe", type=str, default=DEFAULT_FFPROBE, help="Path to ffprobe binary")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="ffprobe timeout seconds per file")
    parser.add_argument("--out", type=Path, default=None, help="Output CSV path (default: <root>/Video_Metadata_Export.csv)")
    parser.add_argument("--include-nonvideo", action="store_true",
                        help="If set, include files even if no video stream detected (still records counts).")
    args = parser.parse_args()

    root = args.root.resolve()
    if args.out is None:
        out_csv = root / "Video_Metadata_Export.csv"
    else:
        out_csv = args.out.resolve()

    exclude = {Path(__file__).name}

    files = sorted(iter_files(root, exclude_names=exclude))
    total = len(files)

    rows: List[Row] = []

    iterator = files
    if tqdm is not None:
        iterator = tqdm(files, total=total, unit="file", desc="Probing")

    for p in iterator:
        ffj, err = run_ffprobe_json(args.ffprobe, p, args.timeout)
        row = build_row(p, ffj, err)

        # If not including non-video, require at least 1 video stream
        if not args.include_nonvideo:
            try:
                if int(row.stream_video or "0") <= 0:
                    continue
            except Exception:
                # if parsing fails, keep it (better to be safe)
                pass

        rows.append(row)

    write_csv(rows, out_csv)

    # Summary to stdout
    ok = sum(1 for r in rows if r.status == "OK")
    errc = sum(1 for r in rows if r.status != "OK")
    print("\nDone.")
    print(f"Root: {root}")
    print(f"CSV:  {out_csv}")
    print(f"Rows written: {len(rows)} (OK={ok}, ERR={errc})")
    if tqdm is None:
        print("Tip: pip install tqdm for a progress bar.")


if __name__ == "__main__":
    main()

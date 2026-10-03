"""
mediainfo.py — Recorded/creation date extraction via mediainfo, xattr helpers.

Covers the patterns used across:
  rename_by_recorded_date.sh / _v2.sh  (mediainfo Recorded_Date)
  rename_by_created_date.sh            (ffprobe creation_time)
  move_photo_archive_v1.sh             (xattr original filename preservation)

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: programs: ffprobe, mediainfo, xattr
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple


# ---------------------------------------------------------------------------
# mediainfo helpers
# ---------------------------------------------------------------------------

def mediainfo_recorded_date(path: Path) -> Tuple[str, str]:
    """
    Extract Recorded_Date from a media file via mediainfo.
    Returns (formatted_date, source_key) where formatted_date is "YYYY.MM.DD HHMM"
    or ("", "") if unavailable.

    Strips leading "UTC " prefix that mediainfo sometimes emits.
    Falls back through Encoded_Date, Tagged_Date, File_Created_Date.
    """
    try:
        result = subprocess.run(
            ["mediainfo", "--Output=JSON", str(path)],
            capture_output=True, text=True, check=False,
        )
    except FileNotFoundError:
        return "", ""

    if result.returncode != 0:
        return "", ""

    try:
        data = json.loads(result.stdout)
    except Exception:
        return "", ""

    tracks = ((data.get("media") or {}).get("track")) or []
    if not isinstance(tracks, list):
        return "", ""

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

    return _parse_date_to_audit_fmt(raw_val, raw_key)


def mediainfo_creation_time(path: Path) -> Tuple[str, str]:
    """Alias for mediainfo_recorded_date — used by media_audit.py style callers."""
    return mediainfo_recorded_date(path)


# ---------------------------------------------------------------------------
# ffprobe creation_time (used by rename_by_created_date.sh)
# ---------------------------------------------------------------------------

def ffprobe_creation_time_str(
    path: Path,
    ffprobe_bin: str = "/Applications/ffmpegstuff/ffprobe",
) -> Tuple[str, str]:
    """
    Extract creation_time from ffprobe format tags.
    Returns ("YYYY.MM.DD HHMM", "FFPROBE_creation_time") or ("", "").
    """
    try:
        result = subprocess.run(
            [
                ffprobe_bin,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "format_tags=creation_time",
                "-of", "default=nw=1:nk=1",
                str(path),
            ],
            capture_output=True, text=True, check=False,
        )
    except FileNotFoundError:
        return "", ""

    ct = (result.stdout or "").strip().split("\n")[0].strip()
    if not ct:
        return "", ""

    return _parse_date_to_audit_fmt(ct, "FFPROBE_creation_time")


# ---------------------------------------------------------------------------
# Rename helpers  (mirrors rename_by_recorded_date logic)
# ---------------------------------------------------------------------------

def date_based_filename(date_str: str, original_path: Path) -> Path:
    """
    Given a formatted date string "YYYY.MM.DD HHMM" and the original file path,
    return a new Path with the date as the stem in the same directory.
    Handles collisions by appending _1, _2, … (matching shell script behaviour).
    """
    ext = original_path.suffix
    parent = original_path.parent
    base = parent / f"{date_str}{ext}"

    if not base.exists() or base == original_path:
        return base

    i = 1
    while True:
        candidate = parent / f"{date_str}_{i}{ext}"
        if not candidate.exists() or candidate == original_path:
            return candidate
        i += 1


# ---------------------------------------------------------------------------
# xattr helpers  (mirrors rename_by_recorded_date_v2.sh)
# ---------------------------------------------------------------------------

XATTR_ORIGINAL_FILENAME = "com.cdeleon.original_filename"


def xattr_get(path: Path, key: str) -> Optional[str]:
    """Read an extended attribute. Returns None if not set or xattr unavailable."""
    try:
        result = subprocess.run(
            ["xattr", "-p", key, str(path)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode == 0:
            return result.stdout.strip() or None
    except FileNotFoundError:
        pass
    return None


def xattr_set(path: Path, key: str, value: str) -> bool:
    """Write an extended attribute. Returns True on success."""
    try:
        result = subprocess.run(
            ["xattr", "-w", key, value, str(path)],
            capture_output=True, check=False,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False


def preserve_original_filename(path: Path, key: str = XATTR_ORIGINAL_FILENAME) -> bool:
    """
    Store path.name in an xattr if not already set.
    Mirrors the pattern in rename_by_recorded_date_v2.sh.
    Returns True if the attribute was written (False if already set or error).
    """
    if xattr_get(path, key) is not None:
        return False
    return xattr_set(path, key, path.name)


# ---------------------------------------------------------------------------
# Shared date parser
# ---------------------------------------------------------------------------

def _parse_date_to_audit_fmt(raw: str, source_key: str) -> Tuple[str, str]:
    """
    Try to parse a date string to "YYYY.MM.DD HHMM" format.
    Strips leading "UTC " prefix.
    Returns ("", "") if parsing fails.
    """
    candidate = raw.replace("UTC", "").strip()

    for fmt in (
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S %z",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            # strip trailing timezone offset for formats that don't use %z
            c = candidate
            if fmt not in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S %z"):
                c = candidate.split("+")[0].split("-")[0] if fmt in ("%Y-%m-%d %H:%M:%S",) else candidate
            dt = datetime.strptime(c, fmt)
            return dt.strftime("%Y.%m.%d %H%M"), source_key
        except Exception:
            continue

    return "", ""

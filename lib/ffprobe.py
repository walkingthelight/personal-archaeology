"""
ffprobe.py — Video probing via ffprobe (JSON output), stream parsing, metadata extraction.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: programs: ffprobe
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .shell import run_cmd, which_exists

DEFAULT_FFPROBE = "/Applications/ffmpegstuff/ffprobe"
DEFAULT_TIMEOUT = 120


def run_ffprobe(
    path: Path,
    *,
    ffprobe_bin: str = DEFAULT_FFPROBE,
    timeout: int = DEFAULT_TIMEOUT,
    extra_flags: List[str] | None = None,
) -> Tuple[Optional[Dict], Optional[str]]:
    """
    Run ffprobe on path with full JSON output.
    Returns (parsed_json, error_string). One of the two is always None.
    """
    # fall back to PATH if explicit bin not found
    from .shell import resolve_tool
    try:
        bin_ = resolve_tool(ffprobe_bin)
    except SystemExit:
        bin_ = "ffprobe"

    args = [
        bin_,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        *(extra_flags or []),
        str(path),
    ]
    rc, out, err, timed_out = run_cmd(args, timeout=timeout)

    if timed_out:
        return None, f"FFPROBE_TIMEOUT({timeout}s)"
    if rc != 0:
        return None, (err.strip() or f"ffprobe failed (rc={rc})")

    out = (out or "").strip()
    if not out:
        return None, "EMPTY_FFPROBE_OUTPUT"

    try:
        return json.loads(out), None
    except Exception as e:
        return None, f"JSON_DECODE_ERROR: {e}"


def video_codec(ffj: Dict) -> Tuple[Optional[str], str]:
    """Return (codec_name, error) for the first video stream (v:0)."""
    streams = ffj.get("streams") or []
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    if not vstreams:
        return None, "NO_VIDEO_STREAM"
    codec = vstreams[0].get("codec_name")
    if not codec:
        return None, "NO_CODEC_NAME"
    return str(codec).strip(), ""


def safe_get(d: Optional[Dict], *keys: str) -> Optional[str]:
    """Drill into nested dict, returning str or None."""
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return str(cur) if cur is not None else None


def first_stream(streams: List[Dict], codec_type: str) -> Optional[Dict]:
    for s in streams:
        if s.get("codec_type") == codec_type:
            return s
    return None


def parse_rotation(stream: Dict) -> Optional[str]:
    """Extract rotation from tags or side_data_list."""
    tags = stream.get("tags") or {}
    if isinstance(tags, dict) and "rotate" in tags:
        return str(tags["rotate"])
    for item in (stream.get("side_data_list") or []):
        if isinstance(item, dict) and "rotation" in item:
            return str(item["rotation"])
    return None


def parse_rotation_int(stream: Dict) -> Optional[int]:
    """Same as parse_rotation but returns int (or None)."""
    raw = parse_rotation(stream)
    if raw is None:
        return None
    try:
        return int(raw.strip())
    except Exception:
        return None


def detect_dolby_vision(stream: Dict) -> Optional[str]:
    side = stream.get("side_data_list") or []
    if not isinstance(side, list):
        return None
    for item in side:
        if not isinstance(item, dict):
            continue
        sdt = str(item.get("side_data_type", "")).lower()
        if "dovi" in sdt or "dolby vision" in sdt or "dovi configuration record" in sdt:
            keys = ["dv_profile", "profile", "level", "rpu_present_flag", "el_present_flag", "bl_present_flag"]
            parts = [f"{k}={item[k]}" for k in keys if k in item]
            return "DolbyVision" + (":" + ",".join(parts) if parts else "")
    return None


def stream_counts(streams: List[Dict]) -> Dict[str, int]:
    counts = {"video": 0, "audio": 0, "subtitle": 0, "data": 0, "attachment": 0, "unknown": 0, "codec_none": 0}
    for s in streams:
        ct = s.get("codec_type")
        if s.get("codec_name") in (None, "none"):
            counts["codec_none"] += 1
        counts[ct if ct in counts else "unknown"] += 1
    return counts


def audio_stream_summary(streams: List[Dict]) -> Tuple[str, str, str, str]:
    """Returns (codecs, channels, sample_rates, bit_rates) as semicolon-joined strings."""
    codecs, chans, rates, brs = [], [], [], []
    for s in streams:
        if s.get("codec_type") != "audio":
            continue
        codecs.append(str(s.get("codec_name") or s.get("codec_tag_string") or ""))
        chans.append(str(s.get("channels") or ""))
        rates.append(str(s.get("sample_rate") or ""))
        brs.append(str(s.get("bit_rate") or ""))
    join = lambda lst: ";".join(v for v in lst if v)
    return join(codecs), join(chans), join(rates), join(brs)


def classify_resolution(
    eff_w: Optional[int],
    eff_h: Optional[int],
) -> Tuple[str, str, str]:
    """
    Returns (orientation, resolution_class, resolution_label).
    orientation: Portrait / Landscape / Square
    resolution_class: SD / HD / 4K / 5K / 6K / 8K
    resolution_label: e.g. "1080p"
    """
    if eff_w is None or eff_h is None:
        return "", "", ""
    if eff_w == eff_h:
        orient = "Square"
    elif eff_h > eff_w:
        orient = "Portrait"
    else:
        orient = "Landscape"
    label = f"{eff_h}p"
    if eff_h < 720:
        cls = "SD"
    elif eff_h < 1080:
        cls = "HD"
    elif eff_h < 2160:
        cls = "HD"
    elif eff_h < 2880:
        cls = "4K"
    elif eff_h < 3000:
        cls = "5K"
    elif eff_h < 4320:
        cls = "6K"
    else:
        cls = "8K"
    return orient, cls, label


def creation_time_from_ffprobe(ffj: Dict) -> Tuple[str, str]:
    """
    Pull creation_time from ffprobe format tags.
    Returns (datetime_str "YYYY.MM.DD HHMM", source_label) or ("", "").
    """
    fmt = ffj.get("format") or {}
    tags = fmt.get("tags") or {}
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


def select_audio_stream_indices(
    ffj: Dict,
    allowed_codecs: set[str],
) -> Tuple[List[int], List[str]]:
    """
    Return (selected_indices, notes) for audio streams with allowed codecs.
    Rejects streams with missing, 'none', or 'unknown' codec names.
    """
    streams = ffj.get("streams") or []
    selected: List[int] = []
    notes: List[str] = []
    for s in streams:
        if s.get("codec_type") != "audio":
            continue
        idx = s.get("index")
        codec = (s.get("codec_name") or "").strip().lower()
        if idx is None:
            continue
        if not codec or codec in {"none", "unknown"}:
            notes.append(f"skip audio index {idx}: codec={codec or 'none'}")
            continue
        if codec in allowed_codecs:
            selected.append(int(idx))
        else:
            notes.append(f"skip audio index {idx}: codec={codec} (unsupported)")
    return selected, notes

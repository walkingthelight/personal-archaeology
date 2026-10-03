"""
transcode.py — FFmpeg encode / remux operations, progress display.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: programs: ffmpeg
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .shell import run_cmd

DEFAULT_FFMPEG = "/Applications/ffmpegstuff/ffmpeg"
CONVERTED_DIRNAME = "_Converted"


# ---------------------------------------------------------------------------
# Output path helpers
# ---------------------------------------------------------------------------

def output_path_transcode(src: Path, suffix: str = "_h265") -> Path:
    """Place transcoded file in a _Converted folder next to the source."""
    return src.parent / CONVERTED_DIRNAME / f"{src.stem}{suffix}{src.suffix}"


def output_path_remux_inplace(src: Path) -> Path:
    """Same directory as source, .mp4 extension."""
    return src.with_suffix(".mp4")


# ---------------------------------------------------------------------------
# Encode / remux
# ---------------------------------------------------------------------------

def transcode_h264_to_hevc(
    src: Path,
    dst: Path,
    *,
    ffmpeg_bin: str = DEFAULT_FFMPEG,
    use_hw: bool = True,
    hw_qv: int = 58,
    crf: int = 25,
    preset: str = "fast",
    threads: int = 16,
    x265_params: str = "me=hex:qcomp=0.5:scenecut=40:bframes=4:min-keyint=60:keyint=600",
    overwrite: bool = False,
) -> Tuple[bool, str]:
    """H.264 -> HEVC transcode. Returns (ok, detail)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    args = [
        ffmpeg_bin, "-probesize", "50M", "-analyzeduration", "100M",
        "-i", str(src),
        "-map", "0:v:0", "-map", "0:a?",
        "-c:a", "copy", "-tag:v", "hvc1", "-sn",
    ]
    if use_hw:
        args += ["-c:v", "hevc_videotoolbox", "-q:v", str(hw_qv)]
    else:
        args += ["-c:v", "libx265", "-crf", str(crf), "-preset", preset, "-x265-params", x265_params]
        if threads > 0:
            args += ["-threads", str(threads)]
    args += ["-y" if overwrite else "-n", str(dst)]
    rc, _, err, _ = run_cmd(args)
    return (rc == 0), ("OK" if rc == 0 else err.strip() or f"ffmpeg failed (rc={rc})")


def remux_mov_to_mp4(
    src: Path,
    dst: Path,
    *,
    ffmpeg_bin: str = DEFAULT_FFMPEG,
    audio_stream_indices: Optional[List[int]] = None,
    overwrite: bool = False,
) -> Tuple[bool, str]:
    """
    Lossless remux: HEVC MOV -> MP4 (stream copy).
    If audio_stream_indices is given, only those streams are mapped;
    otherwise all streams are mapped (-map 0).
    Returns (ok, detail).
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    args = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-i", str(src)]

    if audio_stream_indices is not None:
        args += ["-map", "0:v:0"]
        for idx in audio_stream_indices:
            args += ["-map", f"0:{idx}"]
        args += ["-dn", "-sn"]
    else:
        args += ["-map", "0"]

    args += ["-c", "copy", "-tag:v", "hvc1", "-movflags", "+faststart",
             "-y" if overwrite else "-n", str(dst)]

    rc, _, err, _ = run_cmd(args)
    return (rc == 0), ("REMUX_OK" if rc == 0 else err.strip() or f"ffmpeg remux failed (rc={rc})")


def safe_nonzero(path: Path) -> bool:
    try:
        return path.exists() and path.is_file() and path.stat().st_size > 0
    except Exception:
        return False


def chunked(items: List[Path], n: int) -> List[List[Path]]:
    return [items[i:i + n] for i in range(0, len(items), n)]


# ---------------------------------------------------------------------------
# CLI progress display
# ---------------------------------------------------------------------------

def shorten_path(p: Path, max_len: int = 100) -> str:
    s = str(p)
    return s if len(s) <= max_len else "…" + s[-(max_len - 1):]


def print_status(msg: str) -> None:
    sys.stdout.write("\r" + msg + " " * 10)
    sys.stdout.flush()


def print_progress(
    idx: int,
    total: int,
    current_file: Path,
    counts: Dict[str, int],
    stage: str,
    *,
    final: bool = False,
    count_keys: Optional[List[str]] = None,
) -> None:
    pct = (idx / total * 100.0) if total else 100.0
    name = shorten_path(current_file, 90)
    keys = count_keys or list(counts.keys())
    counts_str = " ".join(f"{k}:{counts.get(k, 0)}" for k in keys)
    line = f"[{idx:>6}/{total:<6}] {pct:6.2f}% | {stage:<14} | {counts_str} | {name}"
    if final:
        sys.stdout.write("\r" + line + " " * 10 + "\n")
        sys.stdout.flush()
    else:
        print_status(line)

#!/usr/bin/env python3
"""
h264_to_h265.py

Batch video maintenance tool (mechanical, no judgment calls):

A) Transcode H.264 (AVC) -> H.265 (HEVC)
   - Detects first video stream codec via ffprobe (v:0)
   - If codec is h264/avc1:
       * Transcode video to HEVC
         - DEFAULT: hardware encoder on macOS via VideoToolbox (hevc_videotoolbox)
         - Optional: software x265 (libx265) via --sw
       * Copy audio streams (-c:a copy)
       * Preserve source properties by NOT forcing fps/size/aspect
       * Writes output into a "_Converted" folder alongside the source file
         output name: <stem><suffix><original_ext>

B) Remux HEVC MOV -> MP4 (no re-encode)
   - If file extension is .mov AND codec is hevc/h265:
       * Remux (stream copy) to MP4 in the SAME folder: input.mov -> input.mp4
       * Optionally delete original .mov after successful remux (--delete-original-mov)

C) Everything else:
   - Skipped (including non-video files), but still logged

Responsiveness + robustness:
- Pre-probe progress (shows activity before each ffprobe call)
- ffprobe timeout (skip pathological probes instead of stalling)
- Tool resolution + validation (fail fast if ffmpeg/ffprobe not found)

Notes:
- Scans ALL files under --root (all extensions), except:
  - anything under a "_Converted" folder
  - this script file itself
  - the log CSV file

Defaults:
- ffmpeg: /Applications/ffmpegstuff/ffmpeg (per your machine)
- ffprobe: /Applications/ffmpegstuff/ffprobe recommended (set below)
- Hardware HEVC: ON by default (VideoToolbox), quality controlled by --hw-qv (default 60)

Usage examples:

1) Hardware encode + remux MOV->MP4, overwrite outputs:
   python3 h264_to_h265.py --root "/Volumes/NewSpare/Videos" --overwrite --delete-original-mov --ffprobe-timeout 120 --hw

2) Software encode (x265) instead:
   python3 h264_to_h265.py --root "/Volumes/NewSpare/Videos" --overwrite --sw --crf 25 --preset fast

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: programs: ffmpeg, ffprobe
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, List


# ---------- Defaults / recommendations ----------
CONVERTED_DIRNAME = "_Converted"
DEFAULT_SUFFIX = "_h265"
DEFAULT_LOG_NAME = "Transcode_H264_to_H265_RunLog.csv"

# Per your New-Lightshield setup
DEFAULT_FFMPEG = "/Applications/ffmpegstuff/ffmpeg"
DEFAULT_FFPROBE = "/Applications/ffmpegstuff/ffprobe"  # recommended: explicit absolute path

DEFAULT_FFPROBE_TIMEOUT_SEC = 120

# Hardware HEVC recommended default behavior (macOS VideoToolbox)
DEFAULT_USE_HW = True
DEFAULT_HW_QV = 58  # typical range ~50–65; higher = higher quality, larger files

# Software x265 defaults (only used if --sw)
DEFAULT_CRF = 25
DEFAULT_PRESET = "fast"
DEFAULT_THREADS = 16
DEFAULT_X265_PARAMS = "me=hex:qcomp=0.5:scenecut=40:bframes=4:min-keyint=60:keyint=600"


@dataclass
class Result:
    status: str
    input_path: str
    output_path: str
    video_codec: str
    detail: str


def run_cmd(args: List[str], timeout: Optional[int] = None) -> Tuple[int, str, str, bool]:
    """Return (rc, stdout, stderr, timed_out)."""
    try:
        p = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        return p.returncode, p.stdout, p.stderr, False
    except subprocess.TimeoutExpired as e:
        out = e.stdout if isinstance(e.stdout, str) else ""
        err = e.stderr if isinstance(e.stderr, str) else ""
        return 124, out, err, True


def resolve_tool(explicit: str) -> str:
    """
    Resolve a tool binary path:
    - If explicit path exists, use it.
    - Else try PATH lookup.
    - Else fail fast with a clear error.
    """
    p = Path(explicit).expanduser()
    if p.exists() and p.is_file():
        return str(p)

    found = shutil.which(explicit)
    if found:
        return found

    raise SystemExit(
        f"Tool not found: {explicit}\n"
        f"Fix: set DEFAULT_* to the correct path or pass --ffmpeg/--ffprobe explicitly."
    )


def ffprobe_video_codec(ffprobe_bin: str, path: Path, timeout_sec: int) -> Tuple[Optional[str], str]:
    """
    Returns (codec_name, error_message).
    - codec_name is codec_name of first video stream (v:0), if present
    - returns (None, "NO_VIDEO_STREAM") if no video stream exists
    - returns (None, "FFPROBE_TIMEOUT") if probe exceeds timeout_sec
    """
    args = [
        ffprobe_bin,
        "-v", "error",
        "-print_format", "json",
        "-show_streams",
        "-select_streams", "v:0",
        str(path),
    ]
    rc, out, err, timed_out = run_cmd(args, timeout=timeout_sec)
    if timed_out:
        return None, "FFPROBE_TIMEOUT"
    if rc != 0:
        return None, (err.strip() or f"ffprobe failed (rc={rc})")

    try:
        data = json.loads(out)
        streams = data.get("streams") or []
        if not streams:
            return None, "NO_VIDEO_STREAM"
        codec = streams[0].get("codec_name")
        if not codec:
            return None, "NO_CODEC_NAME"
        return str(codec).strip(), ""
    except Exception as e:
        return None, f"ffprobe JSON parse error: {type(e).__name__}: {e}"


def output_path_for_transcode(src: Path, suffix: str) -> Path:
    converted_dir = src.parent / CONVERTED_DIRNAME
    return converted_dir / f"{src.stem}{suffix}{src.suffix}"


def output_path_for_remux_inplace(src: Path) -> Path:
    return src.with_suffix(".mp4")


def transcode_preserve(
    ffmpeg_bin: str,
    src: Path,
    dst: Path,
    overwrite: bool,
    use_hw: bool,
    hw_qv: int,
    crf: int,
    preset: str,
    threads: int,
    x265_params: str,
) -> Tuple[bool, str]:
    """
    H.264 -> HEVC transcode preserving source properties by NOT forcing fps/size/aspect.

    - Hardware path (macOS):
        -c:v hevc_videotoolbox -q:v <hw_qv>
      Note: CRF/x265 params do not apply.

    - Software path:
        -c:v libx265 -crf <crf> -preset <preset> -x265-params <...>
    """
    dst.parent.mkdir(parents=True, exist_ok=True)

    args = [
        ffmpeg_bin,
        "-probesize", "50M",
        "-analyzeduration", "100M",
        "-i", str(src),

        "-map", "0:v:0",
        "-map", "0:a?",

        "-c:a", "copy",
        "-tag:v", "hvc1",
        "-sn",
    ]

    if use_hw:
        args += [
            "-c:v", "hevc_videotoolbox",
            "-q:v", str(hw_qv),
        ]
    else:
        args += [
            "-c:v", "libx265",
            "-crf", str(crf),
            "-preset", preset,
            "-x265-params", x265_params,
        ]
        if threads and threads > 0:
            args += ["-threads", str(threads)]

    args += ["-y" if overwrite else "-n", str(dst)]

    rc, out, err, _ = run_cmd(args, timeout=None)
    if rc != 0:
        return False, (err.strip() or f"ffmpeg failed (rc={rc})")
    return True, "OK"


def remux_mov_hevc_to_mp4(
    ffmpeg_bin: str,
    src: Path,
    dst: Path,
    overwrite: bool,
) -> Tuple[bool, str]:
    """
    Lossless remux: HEVC MOV -> MP4 (no re-encode), preserving all streams.
    """
    args = [
        ffmpeg_bin,
        "-i", str(src),
        "-map", "0",
        "-c", "copy",
        "-tag:v", "hvc1",
        "-movflags", "+faststart",
        "-sn",
        "-y" if overwrite else "-n",
        str(dst),
    ]

    rc, out, err, _ = run_cmd(args, timeout=None)
    if rc != 0:
        return False, (err.strip() or f"ffmpeg remux failed (rc={rc})")
    return True, "REMUX_OK"


def iter_all_files(root: Path, script_path: Path, log_path: Path) -> List[Path]:
    files: List[Path] = []
    root = root.resolve()

    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if CONVERTED_DIRNAME in p.parts:
            continue

        try:
            if p.resolve() == script_path.resolve():
                continue
        except Exception:
            pass
        try:
            if p.resolve() == log_path.resolve():
                continue
        except Exception:
            pass

        files.append(p)

    return files


def _shorten_path(p: Path, max_len: int = 100) -> str:
    s = str(p)
    if len(s) <= max_len:
        return s
    return "…" + s[-(max_len - 1):]


def print_status_line(msg: str) -> None:
    sys.stdout.write("\r" + msg + " " * 10)
    sys.stdout.flush()


def print_progress(
    idx: int,
    total: int,
    current_file: Path,
    counts: dict[str, int],
    stage: str,
    final: bool = False,
) -> None:
    pct = (idx / total * 100.0) if total else 100.0
    name = _shorten_path(current_file, 90)

    line = (
        f"[{idx:>6}/{total:<6}] {pct:6.2f}% | {stage:<12} | "
        f"OK:{counts.get('OK',0)} "
        f"REMUX_OK:{counts.get('REMUX_OK',0)} "
        f"SKIP_NOT_TARGET:{counts.get('SKIP_NOT_TARGET',0)} "
        f"SKIP_EXISTS:{counts.get('SKIP_EXISTS',0)} "
        f"SKIP_NO_VIDEO:{counts.get('SKIP_NO_VIDEO',0)} "
        f"SKIP_TIMEOUT:{counts.get('SKIP_TIMEOUT',0)} "
        f"ERR_PROBE:{counts.get('ERROR_PROBE',0)} "
        f"ERR_FFMPEG:{counts.get('ERROR_FFMPEG',0)} "
        f"ERR_CLEANUP:{counts.get('ERROR_CLEANUP',0)} | "
        f"{name}"
    )

    if final:
        sys.stdout.write("\r" + line + " " * 10 + "\n")
        sys.stdout.flush()
    else:
        print_status_line(line)


def main() -> None:
    ap = argparse.ArgumentParser(prog="h264_to_h265")

    ap.add_argument("--root", type=Path, default=Path.cwd(), help="Root folder to scan (default: cwd)")
    ap.add_argument("--ffmpeg", type=str, default=DEFAULT_FFMPEG, help="ffmpeg binary path or name")
    ap.add_argument("--ffprobe", type=str, default=DEFAULT_FFPROBE, help="ffprobe binary path or name")

    ap.add_argument("--ffprobe-timeout", type=int, default=DEFAULT_FFPROBE_TIMEOUT_SEC, help="Seconds before ffprobe is skipped")

    ap.add_argument("--suffix", type=str, default=DEFAULT_SUFFIX, help="Suffix appended for transcoded outputs")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite output files if they exist")
    ap.add_argument("--delete-original-mov", action="store_true", help="Delete original .mov after successful remux to mp4")
    ap.add_argument("--dry-run", action="store_true", help="Log actions only; do not run ffmpeg")

    # Encoder selection (recommendation #1)
    ap.add_argument("--hw", action="store_true", help="Force hardware HEVC (hevc_videotoolbox)")
    ap.add_argument("--sw", action="store_true", help="Force software x265 (libx265)")
    ap.add_argument("--hw-qv", type=int, default=DEFAULT_HW_QV, help="VideoToolbox quality value (approx 0–100)")

    # Software x265 controls (only if --sw)
    ap.add_argument("--crf", type=int, default=DEFAULT_CRF, help="x265 CRF (software only)")
    ap.add_argument("--preset", type=str, default=DEFAULT_PRESET, help="x265 preset (software only)")
    ap.add_argument("--threads", type=int, default=DEFAULT_THREADS, help="ffmpeg threads (software only)")
    ap.add_argument("--x265-params", type=str, default=DEFAULT_X265_PARAMS, help="x265 params (software only)")

    ap.add_argument("--log", type=Path, default=Path.cwd() / DEFAULT_LOG_NAME, help="CSV log path")
    args = ap.parse_args()

    # Resolve tools (recommendation #3)
    ffmpeg_bin = resolve_tool(args.ffmpeg)
    ffprobe_bin = resolve_tool(args.ffprobe)

    print(f"Using ffmpeg:  {ffmpeg_bin}")
    print(f"Using ffprobe: {ffprobe_bin}")

    # Determine encoder mode (recommendation #1)
    use_hw = DEFAULT_USE_HW
    if args.hw and args.sw:
        raise SystemExit("Choose only one: --hw or --sw")
    if args.hw:
        use_hw = True
    if args.sw:
        use_hw = False

    root = args.root.resolve()
    log_path = args.log.resolve()
    script_path = Path(__file__).resolve()

    files = iter_all_files(root, script_path, log_path)
    total = len(files)
    if total == 0:
        print("No files found.")
        return

    results: List[Result] = []
    counts: dict[str, int] = {}

    def bump(status: str) -> None:
        counts[status] = counts.get(status, 0) + 1

    for i, f in enumerate(files, start=1):
        # Pre-probe progress (recommendation #2)
        print_progress(i - 1, total, f, counts, stage="PROBING")

        codec, perr = ffprobe_video_codec(ffprobe_bin, f, timeout_sec=args.ffprobe_timeout)
        if codec is None:
            if perr == "NO_VIDEO_STREAM":
                bump("SKIP_NO_VIDEO")
                results.append(Result("SKIP_NO_VIDEO", str(f), "", "", perr))
            elif perr == "FFPROBE_TIMEOUT":
                bump("SKIP_TIMEOUT")
                results.append(Result("SKIP_TIMEOUT", str(f), "", "", perr))
            else:
                bump("ERROR_PROBE")
                results.append(Result("ERROR_PROBE", str(f), "", "", perr))

            print_progress(i, total, f, counts, stage="PROBED")
            continue

        c = codec.lower()
        ext = f.suffix.lower()

        # A) H.264 -> HEVC transcode into _Converted
        if c in ("h264", "avc1"):
            out_path = output_path_for_transcode(f, args.suffix)

            if out_path.exists() and not args.overwrite:
                bump("SKIP_EXISTS")
                results.append(Result("SKIP_EXISTS", str(f), str(out_path), codec, "Output exists"))
                print_progress(i, total, f, counts, stage="SKIPPED")
                continue

            if args.dry_run:
                bump("DRY_RUN")
                results.append(Result("DRY_RUN", str(f), str(out_path), codec, f"Would transcode ({'HW' if use_hw else 'SW'})"))
                print_progress(i, total, f, counts, stage="DRY_RUN")
                continue

            print_progress(i - 1, total, f, counts, stage="ENCODING")

            ok, detail = transcode_preserve(
                ffmpeg_bin=ffmpeg_bin,
                src=f,
                dst=out_path,
                overwrite=args.overwrite,
                use_hw=use_hw,
                hw_qv=args.hw_qv,
                crf=args.crf,
                preset=args.preset,
                threads=args.threads,
                x265_params=args.x265_params,
            )

            if ok:
                bump("OK")
                results.append(Result("OK", str(f), str(out_path), codec, f"Transcoded ({'HW' if use_hw else 'SW'})"))
                print_progress(i, total, f, counts, stage="DONE")
            else:
                bump("ERROR_FFMPEG")
                results.append(Result("ERROR_FFMPEG", str(f), str(out_path), codec, detail))
                print_progress(i, total, f, counts, stage="FFMPEG_ERR")

            continue

        # B) HEVC MOV -> MP4 remux in place
        if ext == ".mov" and c in ("hevc", "h265"):
            out_path = output_path_for_remux_inplace(f)

            if out_path.exists() and not args.overwrite:
                bump("SKIP_EXISTS")
                results.append(Result("SKIP_EXISTS", str(f), str(out_path), codec, "Target MP4 exists"))
                print_progress(i, total, f, counts, stage="SKIPPED")
                continue

            if args.dry_run:
                bump("DRY_RUN")
                results.append(Result("DRY_RUN", str(f), str(out_path), codec, "Would remux MOV -> MP4 (in place)"))
                print_progress(i, total, f, counts, stage="DRY_RUN")
                continue

            print_progress(i - 1, total, f, counts, stage="REMUXING")
            ok, detail = remux_mov_hevc_to_mp4(
                ffmpeg_bin=ffmpeg_bin,
                src=f,
                dst=out_path,
                overwrite=args.overwrite,
            )

            if ok:
                bump("REMUX_OK")
                results.append(Result("REMUX_OK", str(f), str(out_path), codec, "Remuxed MOV -> MP4"))
                print_progress(i, total, f, counts, stage="DONE")

                if args.delete_original_mov:
                    try:
                        f.unlink()
                    except Exception as e:
                        bump("ERROR_CLEANUP")
                        results.append(Result("ERROR_CLEANUP", str(f), str(out_path), codec, f"Remux OK, delete failed: {e}"))
                        print_progress(i, total, f, counts, stage="WARN")
            else:
                bump("ERROR_FFMPEG")
                results.append(Result("ERROR_FFMPEG", str(f), str(out_path), codec, detail))
                print_progress(i, total, f, counts, stage="FFMPEG_ERR")

            continue

        # C) Everything else
        bump("SKIP_NOT_TARGET")
        results.append(Result("SKIP_NOT_TARGET", str(f), "", codec, "Not H.264 or HEVC/MOV"))
        print_progress(i, total, f, counts, stage="SKIPPED")

    # Finish with newline
    print_progress(total, total, files[-1], counts, stage="COMPLETE", final=True)

    # Write log (append)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_is_empty = (not log_path.exists()) or (log_path.exists() and log_path.stat().st_size == 0)

    with log_path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if file_is_empty:
            w.writerow(["Timestamp", "Status", "Input Path", "Output Path", "Video Codec", "Detail"])
        for r in results:
            w.writerow([ts, r.status, r.input_path, r.output_path, r.video_codec, r.detail])

    print("Done.")
    print(f"Root: {root}")
    print(f"Log:  {log_path}")
    print(f"Total files scanned: {total}")
    print(f"Transcoded OK:       {counts.get('OK',0)}")
    print(f"Remux OK:            {counts.get('REMUX_OK',0)}")
    print(f"Skipped (not target):{counts.get('SKIP_NOT_TARGET',0)}")
    print(f"Skipped (exists):    {counts.get('SKIP_EXISTS',0)}")
    print(f"Skipped (no video):  {counts.get('SKIP_NO_VIDEO',0)}")
    print(f"Skipped (timeout):   {counts.get('SKIP_TIMEOUT',0)}")
    print(f"Probe errors:        {counts.get('ERROR_PROBE',0)}")
    print(f"FFmpeg errors:       {counts.get('ERROR_FFMPEG',0)}")
    print(f"Cleanup errors:      {counts.get('ERROR_CLEANUP',0)}")


if __name__ == "__main__":
    main()

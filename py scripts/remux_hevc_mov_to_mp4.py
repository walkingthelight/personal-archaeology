#!/usr/bin/env python3
"""
remux_hevc_mov_to_mp4.py

Purpose:
- Remux HEVC/H.265 .MOV files to .MP4 without re-encoding (stream copy)
- Map ONLY supported streams:
  - Video: 0:v:0
  - Audio: only streams with supported codecs (e.g., aac, alac, mp3)
  - Never map 'data' tracks (mebx) or audio streams with codec_name 'none' / unknown (e.g., apac shows up as unknown)

Workflow (SSD batching, N at a time; default 5):
For each batch of N files:
1) MOVE the .mov from HDD -> SSD temp folder
2) Remux on SSD -> produce samebasename.mp4 in SSD temp folder
3) Verify MP4 is non-zero bytes (on SSD)
4) MOVE MP4 back to HDD next to original location (samebasename.mp4)
5) Verify MP4 is non-zero bytes (on HDD)
6) DELETE original MOV (which is currently on SSD) ONLY after MP4 is safely back on HDD

Notes:
- Cross-volume moves (HDD <-> SSD) use shutil.move() (safe across devices).
- We keep per-batch folders under temp-root. Empty ones get removed; non-empty are left for inspection.

Defaults:
- ffmpeg:  /Applications/ffmpegstuff/ffmpeg
- ffprobe: /Applications/ffmpegstuff/ffprobe
- temp:    /Volumes/M2_01/_processingtemp
- batch:   5

Example:
  python3 remux_hevc_mov_to_mp4.py --root "/Volumes/NewSpare/Videos" --overwrite --delete-original-mov \
    --temp-root "/Volumes/M2_01/_processingtemp" --batch-size 5

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: programs: ffmpeg, ffprobe; external drive: M2_01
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
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402


DEFAULT_FFMPEG = "/Applications/ffmpegstuff/ffmpeg"
DEFAULT_FFPROBE = "/Applications/ffmpegstuff/ffprobe"
DEFAULT_LOG_NAME = "Remux_HEVC_MOV_to_MP4_RunLog.csv"
DEFAULT_FFPROBE_TIMEOUT_SEC = 120

DEFAULT_SUPPORTED_AUDIO_CODECS = {"aac", "alac", "mp3"}

DEFAULT_TEMP_ROOT = paths.M2_01 / "_processingtemp"
DEFAULT_BATCH_SIZE = 5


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
    p = Path(explicit).expanduser()
    if p.exists() and p.is_file():
        return str(p)
    found = shutil.which(explicit)
    if found:
        return found
    raise SystemExit(
        f"Tool not found: {explicit}\n"
        f"Fix: set DEFAULT_* to correct path or pass --ffmpeg/--ffprobe."
    )


def ffprobe_streams(ffprobe_bin: str, path: Path, timeout_sec: int) -> Tuple[Optional[dict], str]:
    """Returns (data, error_message). data is ffprobe JSON or None on failure."""
    args = [
        ffprobe_bin,
        "-v", "error",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        str(path),
    ]
    rc, out, err, timed_out = run_cmd(args, timeout=timeout_sec)
    if timed_out:
        return None, "FFPROBE_TIMEOUT"
    if rc != 0:
        return None, (err.strip() or f"ffprobe failed (rc={rc})")
    try:
        return json.loads(out), ""
    except Exception as e:
        return None, f"ffprobe JSON parse error: {type(e).__name__}: {e}"


def detect_video_codec_v0(ffj: dict) -> Tuple[Optional[str], str]:
    """Return codec_name of first video stream (v:0) or (None, reason)."""
    streams = ffj.get("streams") or []
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    if not vstreams:
        return None, "NO_VIDEO_STREAM"
    codec = vstreams[0].get("codec_name")
    if not codec:
        return None, "NO_CODEC_NAME"
    return str(codec).strip(), ""


def select_supported_audio_stream_indices(ffj: dict, allowed_codecs: Set[str]) -> Tuple[List[int], List[str]]:
    """
    Return ([stream_index...], [notes...]) for audio streams we will map.

    Accept:
    - codec_type == "audio"
    - codec_name in allowed_codecs
    Reject:
    - codec_name missing/empty/"none"/"unknown"
    - codec_name not in allowed_codecs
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


def output_path_for_remux_inplace(src: Path) -> Path:
    """samebasename.mp4 next to original .mov"""
    return src.with_suffix(".mp4")


def remux_mov_hevc_to_mp4_filtered(
    ffmpeg_bin: str,
    src: Path,
    dst: Path,
    overwrite: bool,
    audio_stream_indices: List[int],
) -> Tuple[bool, str]:
    """
    Remux MOV->MP4:
    - map only 0:v:0
    - map only selected audio streams by absolute input stream index
    - do NOT map data tracks
    """
    args = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(src),
        "-map", "0:v:0",
    ]

    for idx in audio_stream_indices:
        args += ["-map", f"0:{idx}"]

    args += [
        "-c", "copy",
        "-tag:v", "hvc1",
        # faststart is intentionally OFF for speed (if you later want it: add "-movflags", "+faststart")
        "-dn",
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

        # Skip this script and the log file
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

        if p.name == ".DS_Store":
            continue

        files.append(p)

    return files


def _shorten_path(p: Path, max_len: int = 110) -> str:
    s = str(p)
    return s if len(s) <= max_len else "…" + s[-(max_len - 1):]


def print_status_line(msg: str) -> None:
    sys.stdout.write("\r" + msg + " " * 10)
    sys.stdout.flush()


def print_progress(
    idx: int,
    total: int,
    current_file: Path,
    counts: Dict[str, int],
    stage: str,
    final: bool = False,
) -> None:
    pct = (idx / total * 100.0) if total else 100.0
    name = _shorten_path(current_file)

    line = (
        f"[{idx:>6}/{total:<6}] {pct:6.2f}% | {stage:<14} | "
        f"REMUX_OK:{counts.get('REMUX_OK',0)} "
        f"SKIP_NOT_TARGET:{counts.get('SKIP_NOT_TARGET',0)} "
        f"SKIP_EXISTS:{counts.get('SKIP_EXISTS',0)} "
        f"SKIP_NO_VIDEO:{counts.get('SKIP_NO_VIDEO',0)} "
        f"SKIP_TIMEOUT:{counts.get('SKIP_TIMEOUT',0)} "
        f"ERR_PROBE:{counts.get('ERROR_PROBE',0)} "
        f"ERR_FFMPEG:{counts.get('ERROR_FFMPEG',0)} "
        f"ERR_VERIFY:{counts.get('ERROR_VERIFY',0)} "
        f"ERR_MOVE:{counts.get('ERROR_MOVE',0)} "
        f"ERR_CLEANUP:{counts.get('ERROR_CLEANUP',0)} | {name}"
    )
    if final:
        sys.stdout.write("\r" + line + " " * 10 + "\n")
        sys.stdout.flush()
    else:
        print_status_line(line)


def chunked(items: List[Path], n: int) -> List[List[Path]]:
    return [items[i:i + n] for i in range(0, len(items), n)]


def safe_nonzero(path: Path) -> bool:
    try:
        return path.exists() and path.is_file() and path.stat().st_size > 0
    except Exception:
        return False


def move_cross_device(src: Path, dst: Path, overwrite: bool) -> None:
    """
    Move src -> dst safely across volumes.
    - If dst exists:
        - overwrite=False: raise
        - overwrite=True: remove dst first
    Uses shutil.move(), which handles cross-device moves (copy+delete).
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if not overwrite:
            raise FileExistsError(f"Target exists: {dst}")
        dst.unlink()
    shutil.move(str(src), str(dst))


def restore_mov_to_hdd(temp_mov: Path, orig_mov: Path) -> None:
    """Restore MOV from SSD temp back to original HDD path."""
    orig_mov.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(temp_mov), str(orig_mov))


def main() -> None:
    ap = argparse.ArgumentParser(prog="remux_hevc_mov_to_mp4")

    ap.add_argument("--root", type=Path, default=Path.cwd(), help="Root folder to scan (default: cwd)")
    ap.add_argument("--ffmpeg", type=str, default=DEFAULT_FFMPEG, help="ffmpeg binary path or name")
    ap.add_argument("--ffprobe", type=str, default=DEFAULT_FFPROBE, help="ffprobe binary path or name")
    ap.add_argument("--ffprobe-timeout", type=int, default=DEFAULT_FFPROBE_TIMEOUT_SEC, help="Seconds before ffprobe is skipped")

    ap.add_argument("--overwrite", action="store_true", help="Overwrite mp4 if it exists")
    ap.add_argument("--delete-original-mov", action="store_true", help="Delete original .mov after successful remux")
    ap.add_argument("--dry-run", action="store_true", help="Log actions only; do not run ffmpeg")

    ap.add_argument("--log", type=Path, default=Path.cwd() / DEFAULT_LOG_NAME, help="CSV log path")
    ap.add_argument(
        "--allow-audio-codecs",
        type=str,
        default=",".join(sorted(DEFAULT_SUPPORTED_AUDIO_CODECS)),
        help="Comma-separated audio codecs to copy into MP4 (default: aac,alac,mp3)",
    )

    ap.add_argument("--temp-root", type=Path, default=DEFAULT_TEMP_ROOT, help="SSD temp folder root")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="How many files to process per batch (default 5)")

    args = ap.parse_args()

    allowed_codecs = {c.strip().lower() for c in args.allow_audio_codecs.split(",") if c.strip()}
    if not allowed_codecs:
        raise SystemExit("--allow-audio-codecs cannot be empty.")

    if args.batch_size < 1:
        raise SystemExit("--batch-size must be >= 1")

    ffmpeg_bin = resolve_tool(args.ffmpeg)
    ffprobe_bin = resolve_tool(args.ffprobe)

    print(f"Using ffmpeg:    {ffmpeg_bin}")
    print(f"Using ffprobe:   {ffprobe_bin}")
    print(f"Audio copied:    {', '.join(sorted(allowed_codecs))}")
    print(f"Temp root:       {args.temp_root}")
    print(f"Batch size:      {args.batch_size}")

    root = args.root.resolve()
    log_path = args.log.resolve()
    script_path = Path(__file__).resolve()

    args.temp_root.mkdir(parents=True, exist_ok=True)

    all_files = iter_all_files(root, script_path, log_path)

    # Pre-filter to candidate MOVs only (reduces overhead)
    movs = [p for p in all_files if p.suffix.lower() == ".mov"]

    total = len(movs)
    if total == 0:
        print("No .mov files found.")
        return

    results: List[Result] = []
    counts: Dict[str, int] = {}

    def bump(status: str) -> None:
        counts[status] = counts.get(status, 0) + 1

    batches = chunked(movs, args.batch_size)
    processed = 0

    for batch_idx, batch in enumerate(batches, start=1):
        # Create a per-batch temp folder to keep things isolated
        batch_dir = (args.temp_root / f"batch_{batch_idx:05d}").resolve()
        batch_dir.mkdir(parents=True, exist_ok=True)

        # Map temp MOV path -> original MOV path
        temp_to_orig: Dict[Path, Path] = {}

        # Step 1: MOVE batch MOVs from HDD -> SSD temp
        for f in batch:
            processed += 1
            print_progress(processed - 1, total, f, counts, stage="MOVE_TO_SSD")

            try:
                temp_mov = batch_dir / f.name
                if temp_mov.exists():
                    temp_mov.unlink()

                if args.dry_run:
                    bump("DRY_RUN")
                    results.append(Result("DRY_RUN", str(f), str(output_path_for_remux_inplace(f)), "", "Would move to SSD"))
                    print_progress(processed, total, f, counts, stage="DRY_RUN")
                    continue

                move_cross_device(f, temp_mov, overwrite=True)
                temp_to_orig[temp_mov] = f
                print_progress(processed, total, f, counts, stage="ON_SSD")

            except Exception as e:
                bump("ERROR_MOVE")
                results.append(Result("ERROR_MOVE", str(f), "", "", f"Move to SSD failed: {type(e).__name__}: {e}"))
                print_progress(processed, total, f, counts, stage="ERR_MOVE")

        # Step 2-6: For MOVs that successfully made it to SSD, remux and finalize
        for temp_mov, orig_mov in list(temp_to_orig.items()):
            out_hdd = output_path_for_remux_inplace(orig_mov)
            out_ssd = batch_dir / out_hdd.name  # samebasename.mp4 on SSD

            print_progress(processed - 1, total, orig_mov, counts, stage="PROBING")

            ffj, perr = ffprobe_streams(ffprobe_bin, temp_mov, timeout_sec=args.ffprobe_timeout)
            if ffj is None:
                if perr == "FFPROBE_TIMEOUT":
                    bump("SKIP_TIMEOUT")
                    results.append(Result("SKIP_TIMEOUT", str(orig_mov), "", "", perr))
                else:
                    bump("ERROR_PROBE")
                    results.append(Result("ERROR_PROBE", str(orig_mov), "", "", perr))
                print_progress(processed, total, orig_mov, counts, stage="PROBED")
                # restore MOV back to HDD
                if not args.dry_run:
                    try:
                        restore_mov_to_hdd(temp_mov, orig_mov)
                    except Exception as e:
                        bump("ERROR_MOVE")
                        results.append(Result("ERROR_MOVE", str(orig_mov), "", "", f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            vcodec, vdetail = detect_video_codec_v0(ffj)
            if vcodec is None:
                bump("SKIP_NO_VIDEO")
                results.append(Result("SKIP_NO_VIDEO", str(orig_mov), "", "", vdetail))
                print_progress(processed, total, orig_mov, counts, stage="SKIPPED")
                if not args.dry_run:
                    try:
                        restore_mov_to_hdd(temp_mov, orig_mov)
                    except Exception as e:
                        bump("ERROR_MOVE")
                        results.append(Result("ERROR_MOVE", str(orig_mov), "", "", f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            if vcodec.lower() not in ("hevc", "h265"):
                bump("SKIP_NOT_TARGET")
                results.append(Result("SKIP_NOT_TARGET", str(orig_mov), "", vcodec, "Video not HEVC/H.265"))
                print_progress(processed, total, orig_mov, counts, stage="SKIPPED")
                if not args.dry_run:
                    try:
                        restore_mov_to_hdd(temp_mov, orig_mov)
                    except Exception as e:
                        bump("ERROR_MOVE")
                        results.append(Result("ERROR_MOVE", str(orig_mov), "", vcodec, f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            # If target exists on HDD and not overwrite: skip; also restore MOV back to HDD
            if out_hdd.exists() and not args.overwrite:
                bump("SKIP_EXISTS")
                results.append(Result("SKIP_EXISTS", str(orig_mov), str(out_hdd), vcodec, "Target MP4 exists (no overwrite)"))
                print_progress(processed, total, orig_mov, counts, stage="SKIPPED")
                if not args.dry_run:
                    try:
                        restore_mov_to_hdd(temp_mov, orig_mov)
                    except Exception as e:
                        bump("ERROR_MOVE")
                        results.append(Result("ERROR_MOVE", str(orig_mov), "", vcodec, f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            audio_idxs, notes = select_supported_audio_stream_indices(ffj, allowed_codecs=allowed_codecs)
            note_txt = " | ".join(notes) if notes else "audio ok"

            if args.dry_run:
                bump("DRY_RUN")
                results.append(Result("DRY_RUN", str(orig_mov), str(out_hdd), vcodec, f"Would remux (audio idx: {audio_idxs}) [{note_txt}]"))
                print_progress(processed, total, orig_mov, counts, stage="DRY_RUN")
                continue

            # Step 2: remux on SSD
            print_progress(processed - 1, total, orig_mov, counts, stage="REMUX_SSD")
            ok, detail = remux_mov_hevc_to_mp4_filtered(
                ffmpeg_bin=ffmpeg_bin,
                src=temp_mov,
                dst=out_ssd,
                overwrite=True,  # always overwrite temp output if present
                audio_stream_indices=audio_idxs,
            )

            if not ok:
                bump("ERROR_FFMPEG")
                results.append(Result("ERROR_FFMPEG", str(orig_mov), str(out_hdd), vcodec, detail))
                print_progress(processed, total, orig_mov, counts, stage="FFMPEG_ERR")
                # restore MOV back to HDD on failure
                try:
                    restore_mov_to_hdd(temp_mov, orig_mov)
                except Exception as e:
                    bump("ERROR_MOVE")
                    results.append(Result("ERROR_MOVE", str(orig_mov), "", vcodec, f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            # Step 3: verify mp4 non-zero on SSD
            if not safe_nonzero(out_ssd):
                bump("ERROR_VERIFY")
                results.append(Result("ERROR_VERIFY", str(orig_mov), str(out_hdd), vcodec, "MP4 verify failed: zero bytes or missing on SSD"))
                print_progress(processed, total, orig_mov, counts, stage="VERIFY_ERR")
                try:
                    restore_mov_to_hdd(temp_mov, orig_mov)
                except Exception as e:
                    bump("ERROR_MOVE")
                    results.append(Result("ERROR_MOVE", str(orig_mov), "", vcodec, f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            # Step 4: move MP4 back to HDD
            print_progress(processed - 1, total, orig_mov, counts, stage="MOVE_MP4_HDD")
            try:
                move_cross_device(out_ssd, out_hdd, overwrite=args.overwrite)
            except Exception as e:
                bump("ERROR_MOVE")
                results.append(Result("ERROR_MOVE", str(orig_mov), str(out_hdd), vcodec, f"Move MP4 to HDD failed: {type(e).__name__}: {e}"))
                print_progress(processed, total, orig_mov, counts, stage="ERR_MOVE")
                # Attempt to restore MOV back to HDD
                try:
                    restore_mov_to_hdd(temp_mov, orig_mov)
                except Exception as e2:
                    bump("ERROR_MOVE")
                    results.append(Result("ERROR_MOVE", str(orig_mov), "", vcodec, f"Restore MOV failed: {type(e2).__name__}: {e2}"))
                continue

            # Step 5: verify MP4 non-zero on HDD after move
            if not safe_nonzero(out_hdd):
                bump("ERROR_VERIFY")
                results.append(Result("ERROR_VERIFY", str(orig_mov), str(out_hdd), vcodec, "MP4 verify failed on HDD after move"))
                print_progress(processed, total, orig_mov, counts, stage="VERIFY_ERR")
                # Attempt to restore MOV back to HDD (and leave MP4 for inspection)
                try:
                    restore_mov_to_hdd(temp_mov, orig_mov)
                except Exception as e:
                    bump("ERROR_MOVE")
                    results.append(Result("ERROR_MOVE", str(orig_mov), "", vcodec, f"Restore MOV failed: {type(e).__name__}: {e}"))
                continue

            # Step 6: delete original MOV (currently on SSD temp)
            if args.delete_original_mov:
                print_progress(processed - 1, total, orig_mov, counts, stage="DELETE_MOV")
                try:
                    temp_mov.unlink()
                except Exception as e:
                    bump("ERROR_CLEANUP")
                    results.append(Result("ERROR_CLEANUP", str(orig_mov), str(out_hdd), vcodec, f"Delete MOV failed: {type(e).__name__}: {e}"))
                    print_progress(processed, total, orig_mov, counts, stage="WARN")
            else:
                # If not deleting, restore MOV back to HDD
                try:
                    restore_mov_to_hdd(temp_mov, orig_mov)
                except Exception as e:
                    bump("ERROR_MOVE")
                    results.append(Result("ERROR_MOVE", str(orig_mov), str(out_hdd), vcodec, f"Restore MOV failed: {type(e).__name__}: {e}"))

            bump("REMUX_OK")
            results.append(Result("REMUX_OK", str(orig_mov), str(out_hdd), vcodec, f"Remuxed (audio idx: {audio_idxs}) [{note_txt}]"))
            print_progress(processed, total, orig_mov, counts, stage="DONE")

        # Cleanup batch dir if empty (or just remove it if truly empty)
        try:
            if batch_dir.exists() and batch_dir.is_dir():
                leftovers = list(batch_dir.iterdir())
                if not leftovers:
                    batch_dir.rmdir()
        except Exception:
            pass

    print_progress(total, total, movs[-1], counts, stage="COMPLETE", final=True)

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
    print(f"Total MOV files considered: {total}")
    print(f"Remux OK:              {counts.get('REMUX_OK',0)}")
    print(f"Skipped (not target):  {counts.get('SKIP_NOT_TARGET',0)}")
    print(f"Skipped (exists):      {counts.get('SKIP_EXISTS',0)}")
    print(f"Skipped (no video):    {counts.get('SKIP_NO_VIDEO',0)}")
    print(f"Skipped (timeout):     {counts.get('SKIP_TIMEOUT',0)}")
    print(f"Probe errors:          {counts.get('ERROR_PROBE',0)}")
    print(f"FFmpeg errors:         {counts.get('ERROR_FFMPEG',0)}")
    print(f"Verify errors:         {counts.get('ERROR_VERIFY',0)}")
    print(f"Move errors:           {counts.get('ERROR_MOVE',0)}")
    print(f"Cleanup errors:        {counts.get('ERROR_CLEANUP',0)}")


if __name__ == "__main__":
    main()

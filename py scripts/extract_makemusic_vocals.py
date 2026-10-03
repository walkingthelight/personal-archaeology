#!/usr/bin/env python3
"""
extract_makemusic_vocals.py

Batch vocal isolation for the MakeMusic melody-transcription pipeline, using
Demucs (htdemucs_ft — the fine-tuned, higher-quality but ~4x slower model).

Behavior:
- Recursively scans the source root for audio files (mp3/wav/flac/m4a/aac/
  ogg/wma), including files nested in volume subfolders.
- Runs Demucs in two-stems mode (vocals vs. everything else) on Apple GPU
  (MPS) if available, else CPU.
- Writes exactly two files per track:
    Vocals folder:  vocals_<track name>.wav
    Others folder:  instrumental_<track name>.wav
- Skips a track if both output files already exist, so the batch can be
  re-run after adding new source files without redoing finished ones.
- Logs failures and continues; prints a summary at the end.

Requirements:
- venv: /Users/carlosdeleon/_Python Working Folder/VirtualEnviron/vocal_extract
  (torch + demucs + numpy already installed there)
- ffmpeg in PATH (brew install ffmpeg)
- First run downloads the htdemucs_ft model weights (~a few hundred MB).

Usage:
  "/Users/carlosdeleon/_Python Working Folder/VirtualEnviron/vocal_extract/bin/python" \\
      extract_makemusic_vocals.py [--dry-run] [--device mps|cpu]

  Defaults to the MakeMusic project paths below; override with --input/
  --vocals-out/--others-out if needed.

Project: MakeMusic vocal stems
Status: active
Needs: pip: torch; programs: demucs
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

MAKEMUSIC_ROOT = paths.WORKING_FOLDER / "projects in work" / "MakeMusic"
DEFAULT_SOURCE_ROOT = MAKEMUSIC_ROOT / "Lyrics + AI"
DEFAULT_VOCALS_OUT = MAKEMUSIC_ROOT / "Stems" / "Vocals"
DEFAULT_OTHERS_OUT = MAKEMUSIC_ROOT / "Stems" / "Others"

AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".wma"}
MODEL_NAME = "htdemucs_ft"
VOCALS_PREFIX = "vocals"
OTHERS_PREFIX = "instrumental"


def find_audio_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
    )


def already_done(track: Path, vocals_out: Path, others_out: Path) -> bool:
    return (vocals_out / f"{VOCALS_PREFIX}_{track.stem}.wav").exists() and \
           (others_out / f"{OTHERS_PREFIX}_{track.stem}.wav").exists()


def has_mps() -> bool:
    try:
        import torch
        return torch.backends.mps.is_available()
    except ImportError:
        return False


def run_demucs(track: Path, raw_out: Path, device: str) -> tuple[bool, str]:
    cmd = [
        sys.executable, "-m", "demucs",
        "-n", MODEL_NAME,
        "-d", device,
        "--two-stems", "vocals",
        "-o", str(raw_out),
        str(track),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return False, result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "unknown error"
    return True, ""


def place_outputs(track: Path, raw_out: Path, vocals_out: Path, others_out: Path) -> None:
    track_dir = raw_out / MODEL_NAME / track.stem
    vocals_src = track_dir / "vocals.wav"
    others_src = track_dir / "no_vocals.wav"

    vocals_dst = vocals_out / f"{VOCALS_PREFIX}_{track.stem}.wav"
    others_dst = others_out / f"{OTHERS_PREFIX}_{track.stem}.wav"

    shutil.move(str(vocals_src), str(vocals_dst))
    shutil.move(str(others_src), str(others_dst))
    shutil.rmtree(track_dir, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch vocal isolation for MakeMusic (Demucs htdemucs_ft)")
    parser.add_argument("--input", type=Path, default=DEFAULT_SOURCE_ROOT, help="Source folder (scanned recursively)")
    parser.add_argument("--vocals-out", type=Path, default=DEFAULT_VOCALS_OUT, help="Folder for isolated vocal tracks")
    parser.add_argument("--others-out", type=Path, default=DEFAULT_OTHERS_OUT, help="Folder for instrumental tracks")
    parser.add_argument("--device", choices=["mps", "cpu"], default=None, help="Override device selection")
    parser.add_argument("--dry-run", action="store_true", help="List files that would be processed and exit")
    args = parser.parse_args()

    if not args.input.is_dir():
        print(f"Source folder not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    device = args.device or ("mps" if has_mps() else "cpu")

    files = find_audio_files(args.input)
    if not files:
        print(f"No audio files found under {args.input}")
        return

    args.vocals_out.mkdir(parents=True, exist_ok=True)
    args.others_out.mkdir(parents=True, exist_ok=True)

    pending = [f for f in files if not already_done(f, args.vocals_out, args.others_out)]
    skipped = len(files) - len(pending)

    print(f"Found {len(files)} audio file(s); {skipped} already done, {len(pending)} to process.")
    print(f"Model: {MODEL_NAME} | Device: {device}")

    if args.dry_run:
        for f in pending:
            print(f"  would process: {f.relative_to(args.input)}")
        return

    failures: list[tuple[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="demucs_raw_") as raw_out_str:
        raw_out = Path(raw_out_str)
        for i, track in enumerate(pending, 1):
            print(f"[{i}/{len(pending)}] {track.name} ...", flush=True)
            ok, err = run_demucs(track, raw_out, device)
            if not ok:
                print(f"  FAILED: {err}")
                failures.append((track.name, err))
                continue
            place_outputs(track, raw_out, args.vocals_out, args.others_out)
            print("  done.")

    print()
    print(f"Summary: {len(pending) - len(failures)} succeeded, {len(failures)} failed, {skipped} skipped (already done).")
    if failures:
        print("Failures:")
        for name, err in failures:
            print(f"  {name}: {err}")


if __name__ == "__main__":
    main()

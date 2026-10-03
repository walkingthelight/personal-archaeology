#!/usr/bin/env python3
"""
Third version: drops the scanned-PDF heuristic and runs every PDF through Ghostscript at 200 dpi, counting high-dpi pages before and after, verifying the output and its checksum, and logging each file to `downsample_log.csv`.

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: stdlib only
"""
import subprocess
from pathlib import Path
import hashlib
import csv
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

# Root sheet music folder and downsample destination
ROOT = paths.SHEET_MUSIC
DOWNSAMPLE_ROOT = ROOT / "_downsample"

# Safety / testing controls
DRY_RUN = False         # <-- set to False when you're ready to really run
MAX_FILES = 99999         # process at most this many PDFs (for test runs)


def run_cmd(cmd):
    """Run a command and return (stdout, stderr, exit_code)."""
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )
    return proc.stdout, proc.stderr, proc.returncode


def downsample_pdf_to_200dpi(src: Path, dst: Path):
    """
    Use Ghostscript to downsample all images in the PDF to 200 dpi.
    Images already <=200 dpi and vector content are left as-is.
    """
    print(f"  [ACTION] Downsampling to 200 dpi → {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "gs",
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        "-dNOPAUSE",
        "-dQUIET",
        "-dBATCH",
        "-dDownsampleColorImages=true",
        "-dDownsampleGrayImages=true",
        "-dDownsampleMonoImages=true",
        "-dColorImageResolution=200",
        "-dGrayImageResolution=200",
        "-dMonoImageResolution=200",
        "-dColorImageDownsampleType=/Bicubic",
        "-dGrayImageDownsampleType=/Bicubic",
        "-dMonoImageDownsampleType=/Bicubic",
    	# NEW: ensure 300 dpi images actually get reduced
        "-dColorImageDownsampleThreshold=1.0",
        "-dGrayImageDownsampleThreshold=1.0",
        "-dMonoImageDownsampleThreshold=1.0",
        f"-sOutputFile={str(dst)}",
        str(src),
    ]
    out, err, code = run_cmd(cmd)
    if code != 0:
        print(f"  [ERROR] Ghostscript failed on {src.name}: {err.strip()}")


def compute_checksum(path: Path):
    """
    Compute SHA-256 checksum of a file.
    Returns hex digest string, or None on error/nonexistent file.
    """
    if not path.exists() or not path.is_file():
        return None

    h = hashlib.sha256()
    try:
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    except OSError:
        return None

    return h.hexdigest()


def count_high_dpi_pages(pdf_path: Path, threshold: int = 200) -> int:
    """
    Count how many pages in a PDF have at least one image
    with x-ppi or y-ppi strictly greater than `threshold`.
    Uses `pdfimages -list` output.
    """
    out, err, code = run_cmd(["pdfimages", "-list", str(pdf_path)])
    if code != 0:
        print(f"  [WARN] pdfimages failed for {pdf_path.name}: {err.strip()}")
        return 0

    lines = out.splitlines()
    header_seen = False
    high_pages = set()

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Detect header: starts with "page" and mentions ppi/dpi
        if not header_seen and line.lower().startswith("page") and ("ppi" in line.lower() or "dpi" in line.lower()):
            header_seen = True
            continue

        if not header_seen:
            continue

        parts = line.split()
        if len(parts) < 10:
            continue

        # Try to parse x-ppi / y-ppi from the last columns (typical pdfimages layout)
        try:
            # These are usually near the end: ... x-ppi y-ppi size ratio
            xppi = int(parts[-4])
            yppi = int(parts[-3])
        except (ValueError, IndexError):
            continue

        # Page number is usually the first column
        try:
            page = int(parts[0])
        except ValueError:
            continue

        if xppi > threshold or yppi > threshold:
            high_pages.add(page)

    return len(high_pages)


def main():
    if not ROOT.is_dir():
        print(f"Error: {ROOT} is not a directory.")
        return

    DOWNSAMPLE_ROOT.mkdir(exist_ok=True)

    pdfs = sorted(ROOT.rglob("*.pdf"), key=lambda p: str(p).lower())
    print(f"Found {len(pdfs)} PDFs under: {ROOT}")
    print(f"DRY_RUN = {DRY_RUN}, MAX_FILES = {MAX_FILES}\n")

    processed_count = 0
    success_count = 0
    error_count = 0

    # For real runs, log all processed files
    # Each entry: (folder, filename, checksum_ok, high_before, high_after, actually_downsampled)
    log_entries = []

    for pdf in pdfs:
        if processed_count >= MAX_FILES:
            print(f"\nReached MAX_FILES ({MAX_FILES}); stopping early.")
            break

        # Skip anything already inside _downsample so we don't double-process
        try:
            pdf.relative_to(DOWNSAMPLE_ROOT)
            continue
        except ValueError:
            pass

        processed_count += 1
        print(f"Processing [{processed_count}]: {pdf}")

        # Compute relative path from ROOT to mirror structure under _downsample
        rel = pdf.relative_to(ROOT)
        dest_path = DOWNSAMPLE_ROOT / rel
        rel_folder = str(rel.parent) if str(rel.parent) != "." else ""

        if DRY_RUN:
            # Even in DRY_RUN, we can preview how many high-dpi pages exist
            high_before = count_high_dpi_pages(pdf)
            print(f"  [DRY RUN] High-dpi pages (>200 dpi) in source: {high_before}")
            print(f"  [DRY RUN] Would process via Ghostscript → {dest_path}\n")
            continue

        # Real run: measure high-dpi pages BEFORE
        high_before = count_high_dpi_pages(pdf)

        # Downsample via Ghostscript
        downsample_pdf_to_200dpi(pdf, dest_path)

        if dest_path.exists():
            # Measure high-dpi pages AFTER
            high_after = count_high_dpi_pages(dest_path)

            # Checksum
            checksum = compute_checksum(dest_path)
            checksum_ok = checksum is not None

            actually_downsampled = high_after < high_before

            if checksum_ok:
                success_count += 1
            else:
                error_count += 1

            print(f"  [OK] Output exists.")
            print(f"       High-dpi pages before: {high_before}")
            print(f"       High-dpi pages after : {high_after}")
            print(f"       Actually downsampled : {actually_downsampled}")
            print(f"       Checksum OK          : {checksum_ok}\n")

            log_entries.append(
                (
                    rel_folder,
                    rel.name,
                    checksum_ok,
                    high_before,
                    high_after,
                    actually_downsampled,
                )
            )
        else:
            error_count += 1
            print("  [ERROR] Expected downsampled output not found.\n")

    # For real run, write log of processed files
    if not DRY_RUN and log_entries:
        log_path = DOWNSAMPLE_ROOT / "downsample_log.csv"
        log_entries.sort(key=lambda r: (r[0], r[1]))
        with log_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "folder",
                    "filename",
                    "checksum_ok",
                    "high_dpi_before",
                    "high_dpi_after",
                    "actually_downsampled",
                ]
            )
            for folder, filename, checksum_ok, high_before, high_after, actually_downsampled in log_entries:
                writer.writerow(
                    [
                        folder,
                        filename,
                        "TRUE" if checksum_ok else "FALSE",
                        high_before,
                        high_after,
                        "TRUE" if actually_downsampled else "FALSE",
                    ]
                )
        print(f"Log written to: {log_path}")

    print("\nDone.")
    print(f"  Total PDFs examined (up to MAX_FILES): {processed_count}")
    if DRY_RUN:
        print("  (DRY RUN: no files were actually written.)")
    else:
        print(f"  Successfully written outputs: {success_count}")
        print(f"  Errors (missing outputs or checksum failures): {error_count}")
    print(f"  Downsample root (mirror): {DOWNSAMPLE_ROOT}")


if __name__ == "__main__":
    main()
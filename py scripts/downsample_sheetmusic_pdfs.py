#!/usr/bin/env python3
"""
Finds scanned sheet-music PDFs (250+ dpi images on at least half the pages) and writes a 200 dpi Ghostscript copy of each into `_downsample/`, moving non-scanned PDFs there unchanged; logs checksums; DRY_RUN and MAX_FILES (30 here) are set in the file.

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: programs: pdfinfo
"""
import subprocess
from pathlib import Path
import shutil
import hashlib
import csv
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

# Root sheet music folder and downsample destination
ROOT = paths.SHEET_MUSIC
DOWNSAMPLE_ROOT = ROOT / "_downsample"

# Heuristic parameters for "scanned" detection
MIN_DPI_FOR_SCANNED = 250     # images >= this DPI count as "high DPI"
COVERAGE_RATIO = 0.5          # fraction of pages that must have high-DPI images

# Safety / testing controls
DRY_RUN = True                # <-- set to False when you're ready to really run
MAX_FILES = 30                # process at most this many PDFs (for test runs)


def run_cmd(cmd):
    """Run a command and return (stdout, stderr, exit_code)."""
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )
    return proc.stdout, proc.stderr, proc.returncode


def get_page_count(pdf_path: Path) -> int:
    """Use pdfinfo to get the number of pages in the PDF."""
    out, err, code = run_cmd(["pdfinfo", str(pdf_path)])
    if code != 0:
        print(f"  [WARN] pdfinfo failed for {pdf_path.name}: {err.strip()}")
        return 0

    for line in out.splitlines():
        if line.strip().startswith("Pages:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                return 0
    return 0


def get_image_info(pdf_path: Path):
    """
    Use pdfimages -list to get info about embedded images.
    Returns a list of dicts with keys: page, width, height, xdpi, ydpi.
    """
    out, err, code = run_cmd(["pdfimages", "-list", str(pdf_path)])
    if code != 0:
        print(f"  [WARN] pdfimages failed for {pdf_path.name}: {err.strip()}")
        return []

    lines = out.splitlines()
    images = []

    # pdfimages -list output has a header; we want data lines after that.
    header_seen = False
    for line in lines:
        line = line.strip()
        if not line:
            continue

        if line.lower().startswith("page") and "dpi" in line.lower():
            # header line
            header_seen = True
            continue

        if not header_seen:
            continue

        parts = line.split()
        # pdfimages -list has at least: page num type width height ...
        if len(parts) < 6:
            continue

        try:
            page = int(parts[0])
            width = int(parts[3])
            height = int(parts[4])
        except ValueError:
            continue

        xdpi = ydpi = 0
        try:
            # Heuristic: try to grab last few columns as DPI.
            xdpi = int(parts[-4])
            ydpi = int(parts[-3])
        except (ValueError, IndexError):
            pass

        images.append(
            {
                "page": page,
                "width": width,
                "height": height,
                "xdpi": xdpi,
                "ydpi": ydpi,
            }
        )

    return images


def is_scanned_pdf(pdf_path: Path, min_dpi: int = MIN_DPI_FOR_SCANNED,
                   coverage_ratio: float = COVERAGE_RATIO) -> bool:
    """
    Heuristic: Treat a PDF as 'scanned' if:
    - It has images with DPI >= min_dpi, and
    - There are images on at least coverage_ratio * page_count pages.
    """
    page_count = get_page_count(pdf_path)
    if page_count == 0:
        print("  [INFO] Page count is 0; treating as non-scanned.")
        return False

    images = get_image_info(pdf_path)
    if not images:
        print("  [INFO] No images found; treating as non-scanned.")
        return False

    pages_with_high_dpi_image = set()
    for img in images:
        xdpi = img.get("xdpi", 0)
        ydpi = img.get("ydpi", 0)
        if xdpi >= min_dpi or ydpi >= min_dpi:
            pages_with_high_dpi_image.add(img["page"])

    coverage = len(pages_with_high_dpi_image) / page_count
    print(
        f"  [DEBUG] Pages: {page_count}, pages with >= {min_dpi} dpi image: "
        f"{len(pages_with_high_dpi_image)} ({coverage:.2%})"
    )

    if coverage >= coverage_ratio:
        print("  [INFO] Heuristic says: SCANNED PDF.")
        return True
    else:
        print("  [INFO] Heuristic says: NOT scanned (likely vector or mixed).")
        return False


def downsample_pdf_to_200dpi(src: Path, dst: Path):
    """
    Use Ghostscript to downsample all images in the PDF to 200 dpi.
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
        f"-sOutputFile={str(dst)}",
        str(src),
    ]
    out, err, code = run_cmd(cmd)
    if code != 0:
        print(f"  [ERROR] Ghostscript failed on {src.name}: {err.strip()}")


def compute_checksum(path: Path) -> str | None:
    """
    Compute SHA-256 checksum of a file.
    Returns hex digest string, or None on error.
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


def main():
    if not ROOT.is_dir():
        print(f"Error: {ROOT} is not a directory.")
        return

    DOWNSAMPLE_ROOT.mkdir(exist_ok=True)

    pdfs = sorted(ROOT.rglob("*.pdf"), key=lambda p: str(p).lower())
    print(f"Found {len(pdfs)} PDFs under: {ROOT}")
    print(f"DRY_RUN = {DRY_RUN}, MAX_FILES = {MAX_FILES}\n")

    scanned_count = 0
    moved_count = 0
    processed_count = 0

    # We'll accumulate log entries in memory and write once at the end.
    # Each entry: (folder, filename, checksum, checksum_ok)
    log_entries: list[tuple[str, str, str, bool]] = []

    for pdf in pdfs:
        # Limit for test run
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

        # Compute relative path from ROOT so we can mirror structure under _downsample
        rel = pdf.relative_to(ROOT)
        dest_path = DOWNSAMPLE_ROOT / rel

        scanned = is_scanned_pdf(pdf)

        # Folder name for logging: folder part of the relative path
        rel_folder = str(rel.parent) if str(rel.parent) != "." else ""

        if scanned:
            # Scanned: create a downsampled version in _downsample
            if DRY_RUN:
                print(f"  [DRY RUN] Would downsample → {dest_path}")
                # No actual output file, so no checksum/log yet.
            else:
                downsample_pdf_to_200dpi(pdf, dest_path)
                if dest_path.exists():
                    checksum = compute_checksum(dest_path)
                    checksum_ok = checksum is not None
                    scanned_count += 1
                    print(f"  [OK] Downsampled written to: {dest_path}")
                    print(f"  [OK] Checksum computed: {checksum_ok}")
                    # Log only downsampled files
                    log_entries.append((rel_folder, rel.name, checksum or "", checksum_ok))
                else:
                    print("  [ERROR] Expected downsampled output not found.")
            print()
        else:
            # NOT scanned: move original file to _downsample
            if DRY_RUN:
                print(f"  [DRY RUN] Would move (unmodified) to _downsample → {dest_path}\n")
            else:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                print(f"  [ACTION] Moving (unmodified) to _downsample → {dest_path}")
                shutil.move(str(pdf), str(dest_path))
                moved_count += 1
                print(f"  [OK] Moved to: {dest_path}\n")

    # Write log file for downsampled files (only when not in DRY_RUN)
    if not DRY_RUN and log_entries:
        log_path = DOWNSAMPLE_ROOT / "downsample_log.csv"
        # Sort by folder, then filename
        log_entries.sort(key=lambda r: (r[0], r[1]))

        with log_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["folder", "filename", "checksum", "checksum_ok"])
            for folder, filename, checksum, checksum_ok in log_entries:
                writer.writerow([folder, filename, checksum, "TRUE" if checksum_ok else "FALSE"])

        print(f"Log written to: {log_path}")

    print("\nDone.")
    print(f"  Total PDFs examined (up to MAX_FILES): {processed_count}")
    print(f"  Scanned & downsampled PDFs: {scanned_count}")
    print(f"  Non-scanned PDFs moved as-is: {moved_count}")
    print(f"  Downsample root (mirror): {DOWNSAMPLE_ROOT}")


if __name__ == "__main__":
    main()
"""
pdf_ops.py — PDF scanning, downsampling, filename parsing, metadata helpers.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: programs: exiftool, pdfinfo
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional, Set, Tuple

from .shell import run_cmd
from .naming import human_title_case

ARRANGEMENT_TOKENS: Set[str] = {"satb", "ttbb", "ssa", "ssaa", "sab", "tbb", "tb", "sa", "ttb"}


# ---------------------------------------------------------------------------
# File finding
# ---------------------------------------------------------------------------

def find_pdfs(root: Path) -> list[Path]:
    """Recursively find all PDF files under root."""
    return sorted(root.rglob("*.pdf"), key=lambda p: str(p).lower())


# ---------------------------------------------------------------------------
# DPI analysis (uses pdfimages CLI)
# ---------------------------------------------------------------------------

def count_high_dpi_pages(pdf_path: Path, threshold: int = 200) -> int:
    """
    Count pages that have at least one image with x-ppi or y-ppi > threshold.
    Uses pdfimages -list. Returns 0 if pdfimages is unavailable or fails.
    """
    out, err, code = _run_simple(["pdfimages", "-list", str(pdf_path)])
    if code != 0:
        return 0

    lines = out.splitlines()
    header_seen = False
    high_pages: set[int] = set()

    for line in lines:
        line = line.strip()
        if not line:
            continue
        if not header_seen and line.lower().startswith("page") and ("ppi" in line.lower() or "dpi" in line.lower()):
            header_seen = True
            continue
        if not header_seen:
            continue
        parts = line.split()
        if len(parts) < 10:
            continue
        try:
            xppi = int(parts[-4])
            yppi = int(parts[-3])
            page = int(parts[0])
        except (ValueError, IndexError):
            continue
        if xppi > threshold or yppi > threshold:
            high_pages.add(page)

    return len(high_pages)


def get_page_count(pdf_path: Path) -> int:
    """Return the number of pages via pdfinfo. Returns 0 on failure."""
    out, _, code = _run_simple(["pdfinfo", str(pdf_path)])
    if code != 0:
        return 0
    for line in out.splitlines():
        if line.lower().startswith("pages:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
    return 0


# ---------------------------------------------------------------------------
# Downsampling (uses Ghostscript)
# ---------------------------------------------------------------------------

def downsample_pdf_to_200dpi(src: Path, dst: Path) -> bool:
    """
    Use Ghostscript to downsample all images to 200 dpi.
    Returns True on success, False on failure.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "gs",
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        "-dNOPAUSE", "-dQUIET", "-dBATCH",
        "-dDownsampleColorImages=true",
        "-dDownsampleGrayImages=true",
        "-dDownsampleMonoImages=true",
        "-dColorImageResolution=200",
        "-dGrayImageResolution=200",
        "-dMonoImageResolution=200",
        "-dColorImageDownsampleType=/Bicubic",
        "-dGrayImageDownsampleType=/Bicubic",
        "-dMonoImageDownsampleType=/Bicubic",
        "-dColorImageDownsampleThreshold=1.0",
        "-dGrayImageDownsampleThreshold=1.0",
        "-dMonoImageDownsampleThreshold=1.0",
        f"-sOutputFile={dst}",
        str(src),
    ]
    _, _, code = _run_simple(cmd)
    return code == 0


# ---------------------------------------------------------------------------
# Filename / folder parsing for music PDFs
# ---------------------------------------------------------------------------

def parse_name_from_filename(stem: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse 'Composer - Title' or 'Composer - Title - SATB' filenames.
    Returns (composer, title) or (None, None).
    """
    parts = stem.split(" - ", 1)
    if len(parts) != 2:
        return None, None
    composer = parts[0].strip()
    title = parts[1].strip()
    # strip trailing arrangement token
    sub = title.split(" - ")
    if len(sub) > 1 and sub[-1].strip().lower() in ARRANGEMENT_TOKENS:
        title = " - ".join(sub[:-1]).strip()
    if not composer or not title:
        return None, None
    return composer, title


_IGNORE_DIRS = {
    "sheet music", "musical theater", "classical", "choral", "pop or rock",
    "film scores", "opera", "_composers", "composers", "_artists", "artists",
    "books", "_books", "_listed", "melodyscanner", "cgmc", "singscope sheets",
    ".mscbackup", "_gm", "traditional", "library", "mobile documents",
    "com~apple~clouddocs",
}
_STOP_DIRS = {"sheet music"}


def composer_from_dir(path: Path) -> Optional[str]:
    """
    Infer composer/artist from folder structure (walking upward from path).
    Returns None if nothing useful is found.
    """
    for parent in path.parents:
        name = parent.name
        if name.lower() in _STOP_DIRS:
            break
        norm = name.lstrip("_").strip()
        if not norm or norm.lower() in _IGNORE_DIRS:
            continue
        if "," in norm:
            last, first = [p.strip() for p in norm.split(",", 1)]
            if first and last:
                return f"{first} {last}"
        elif " " in norm or len(norm) > 2:
            return norm
    return None


# ---------------------------------------------------------------------------
# PDF metadata (uses exiftool)
# ---------------------------------------------------------------------------

def get_pdf_metadata(path: Path) -> Tuple[str, str, list[str]]:
    """
    Read existing PDF metadata via exiftool.
    Returns (title, author, keywords_list).
    Raises RuntimeError if exiftool not found.
    """
    try:
        result = subprocess.run(
            ["exiftool", "-s3", "-Title", "-Author", "-Keywords", str(path)],
            capture_output=True, text=True, check=False,
        )
    except FileNotFoundError:
        raise RuntimeError("exiftool not found. Install it and ensure it is on PATH.")

    lines = result.stdout.splitlines()
    title = lines[0].strip() if len(lines) > 0 else ""
    author = lines[1].strip() if len(lines) > 1 else ""
    keywords = [l.strip() for l in lines[2:] if l.strip()] if len(lines) > 2 else []
    return title, author, keywords


def write_pdf_metadata(path: Path, *, composer: str, title: str, tags: set[str], dry_run: bool = True) -> bool:
    """
    Write PDF metadata via exiftool.
    Returns True on success.
    """
    if dry_run:
        return True
    tags_args = []
    for t in sorted(tags):
        tags_args += [f"-Keywords={t}"]
    cmd = ["exiftool", "-overwrite_original",
           f"-Title={title}", f"-Author={composer}", *tags_args, str(path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.returncode == 0


def infer_pdf_tags(path: Path, composer: Optional[str], title: Optional[str], root: Path) -> set[str]:
    """
    Infer keyword tags from filename and folder structure for a sheet-music PDF.
    Always includes "Sheet Music".
    """
    stem = path.stem
    ancestor_names = [p.name for p in path.parents]
    lower_full = (stem + " " + " ".join(ancestor_names)).lower()
    tags: set[str] = {"Sheet Music"}

    try:
        rel = path.relative_to(root)
        if rel.parts:
            tags.add(rel.parts[0].lstrip("_").strip())
    except ValueError:
        pass

    for a in ARRANGEMENT_TOKENS:
        if re.search(rf"\b{a}\b", lower_full):
            tags.add(a.upper())

    if "choral" in lower_full or "choir" in lower_full:
        tags.add("Choral")
    if "piano" in lower_full:
        tags.add("Piano")
    if "guitar" in lower_full:
        tags.add("Guitar")
    if "musical theater" in lower_full:
        tags.update({"Broadway", "Showtune"})
    if "classical" in lower_full:
        tags.add("Classical")
    if "opera" in lower_full:
        tags.add("Opera")
    if "film scores" in lower_full:
        tags.add("Film Score")
    if "pop or rock" in lower_full:
        tags.update({"Pop", "Rock"})
    if "vocal score" in lower_full:
        tags.add("Vocal Score")
    if "anthology" in lower_full or "anthologies" in lower_full:
        tags.add("Anthology")
    if "cgmc" in lower_full:
        tags.add("CGMC")
    if "singscope" in lower_full:
        tags.add("SingScope")
    if "warmup" in lower_full:
        tags.update({"Warmup", "Practice"})
    if "rehearsal" in lower_full:
        tags.add("Rehearsal")
    if "practice" in lower_full:
        tags.add("Practice")
    if composer:
        tags.add(composer)
    if title:
        tags.add(title)

    return tags


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _run_simple(cmd: list[str]) -> Tuple[str, str, int]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.stdout, proc.stderr, proc.returncode

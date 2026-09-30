#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/Text_file_audit.py. Not maintained; may reference paths or services that no longer exist.
"""
Text_File-Audit (Step 1): Generate mapping CSV for renames.

Scans _Raw recursively for text-like files and creates a CSV with:
- Original Filename
- File Path
- New Filename (blank placeholder)
- Comments (blank placeholder)

No file operations besides reading directory listings and writing the CSV.
"""

from __future__ import annotations

import csv
import hashlib
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence

RAW_DIR = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_Raw")
RENAMED_DIR = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_renamed")

# Where to write the mapping table (default: inside _renamed as a working artifact)
DEFAULT_OUT_CSV = RENAMED_DIR / "Text_File-Audit_mapping.csv"

# Adjust as needed. Keeping this permissive but still "text-oriented".
INCLUDE_EXTENSIONS = {
    ".txt", ".md", ".rtf", ".text", ".log", ".csv"
}

# Files to skip anywhere in the tree
SKIP_NAMES = {
    ".DS_Store",
}

@dataclass(frozen=True)
class Row:
    original_filename: str
    file_path: str
    new_filename: str
    comments: str
    size_bytes: int
    modified_local: str
    sha256_16: str  # short hash for human de-dupe checks


def sha256_first_16_hex(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """
    Fast-ish content fingerprint. Reads full file, returns first 16 hex chars.
    Useful for spotting duplicates in the mapping table.
    """
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()[:16]


def iter_files(root: Path) -> Iterable[Path]:
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.name in SKIP_NAMES:
            continue
        # If extension set is provided, filter
        if INCLUDE_EXTENSIONS and p.suffix.lower() not in INCLUDE_EXTENSIONS:
            continue
        yield p


def to_local_timestr(ts: float) -> str:
    # Example: 2026-01-03 13:05:00
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def build_rows(files: Sequence[Path]) -> list[Row]:
    rows: list[Row] = []
    for p in files:
        st = p.stat()
        rows.append(
            Row(
                original_filename=p.name,
                file_path=str(p.resolve()),
                new_filename="",         # you fill this in later
                comments="",             # you fill this in later
                size_bytes=int(st.st_size),
                modified_local=to_local_timestr(st.st_mtime),
                sha256_16=sha256_first_16_hex(p),
            )
        )
    # Sort by path for stable diffs
    rows.sort(key=lambda r: (r.file_path.lower(), r.original_filename.lower()))
    return rows


def ensure_parent_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def write_csv(rows: Sequence[Row], out_csv: Path) -> None:
    ensure_parent_dir(out_csv)

    fieldnames = [
        "Original Filename",
        "File Path",
        "New Filename",
        "Comments",
        "Size (bytes)",
        "Modified (local)",
        "SHA256 (first16)",
    ]

    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    "Original Filename": r.original_filename,
                    "File Path": r.file_path,
                    "New Filename": r.new_filename,
                    "Comments": r.comments,
                    "Size (bytes)": r.size_bytes,
                    "Modified (local)": r.modified_local,
                    "SHA256 (first16)": r.sha256_16,
                }
            )


def main() -> None:
    if not RAW_DIR.exists():
        raise SystemExit(f"RAW_DIR does not exist: {RAW_DIR}")

    files = list(iter_files(RAW_DIR))
    if not files:
        raise SystemExit(f"No matching files found under: {RAW_DIR}")

    rows = build_rows(files)
    out_csv = DEFAULT_OUT_CSV

    write_csv(rows, out_csv)

    print("Text_File-Audit mapping CSV created:")
    print(f"  {out_csv}")
    print()
    print(f"Files scanned: {len(files)}")
    print("Next step: open the CSV and fill in 'New Filename' for the rows you want to rename.")


if __name__ == "__main__":
    main()

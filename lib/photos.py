"""
photos.py — Apple Photos library helpers and photo-file copy utilities.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: stdlib only
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Dict, List, Tuple

from .fs import iter_files, safe_relative


def find_photos_originals_root(photos_library: Path) -> Path:
    """
    Given a .photoslibrary package path, return the directory that holds originals.
    Checks originals/ then Masters/, then does a bounded recursive search.
    """
    if not photos_library.exists():
        raise FileNotFoundError(f"Photos library not found: {photos_library}")
    if photos_library.is_file():
        raise ValueError("photos_library must be a directory, not a file.")

    for name in ("originals", "Masters"):
        c = photos_library / name
        if c.exists() and c.is_dir():
            return c

    for name in ("originals", "Masters"):
        for f in list(photos_library.glob(f"**/{name}"))[:10]:
            if f.is_dir():
                return f

    raise FileNotFoundError(
        f"Could not find originals folder inside {photos_library}. "
        "Expected 'originals' or 'Masters' inside the package."
    )


def iter_photo_files(root: Path) -> List[Path]:
    """Walk root, skipping macOS junk. Returns a list (not generator) for parallel use."""
    return list(iter_files(root))


def copy_files(
    records: List[dict],
    *,
    photos_root: Path,
    dest_root: Path,
    dest_subfolder: str = "_FromPhotos_Missing",
    max_size_bytes: int = 1024 * 1024 * 1024,
    dry_run: bool = False,
) -> Tuple[List[dict], List[dict], List[dict]]:
    """
    Copy files listed in records (each must have 'path' and 'size_bytes' keys)
    into dest_root/dest_subfolder, mirroring their path relative to photos_root.

    Returns (copied, skipped, errors).
    """
    copied: List[dict] = []
    skipped: List[dict] = []
    errors: List[dict] = []
    dest_base = dest_root / dest_subfolder

    for i, rec in enumerate(records, start=1):
        src = Path(rec["path"])
        size_bytes = int(rec["size_bytes"])

        if size_bytes > max_size_bytes:
            skipped.append({"path": str(src), "reason": "over_limit", "size_bytes": size_bytes})
            continue
        if not src.exists():
            skipped.append({"path": str(src), "reason": "missing_source", "size_bytes": size_bytes})
            continue

        rel = safe_relative(src, photos_root)
        dest = dest_base / rel

        if dest.exists():
            skipped.append({"path": str(src), "reason": "already_exists", "dest": str(dest), "size_bytes": size_bytes})
            continue

        try:
            if not dry_run:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            copied.append({"path": str(src), "dest": str(dest), "size_bytes": size_bytes})
        except Exception as e:
            errors.append({"path": str(src), "dest": str(dest), "error": repr(e)})

        if i % 250 == 0 or i == len(records):
            print(f"  {i}/{len(records)} — copied={len(copied)} skipped={len(skipped)} errors={len(errors)}")

    return copied, skipped, errors


def read_xlsx_summary(ws) -> Dict[str, str]:
    """Read a Summary sheet (key | value rows) into a dict."""
    out: Dict[str, str] = {}
    for row in ws.iter_rows(min_row=1, values_only=True):
        if not row or row[0] is None:
            continue
        key = str(row[0]).strip()
        val = "" if len(row) < 2 or row[1] is None else str(row[1]).strip()
        if key:
            out[key] = val
    return out


def read_xlsx_photos_only(ws) -> List[dict]:
    """
    Read a PhotosOnlyCandidates sheet (size_bytes, path, filename, mtime columns).
    Returns a list of dicts with 'path' and 'size_bytes'.
    """
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    header = [str(x).strip() if x is not None else "" for x in rows[0]]
    col_idx = {name: i for i, name in enumerate(header)}
    required = {"size_bytes", "path"}
    missing = required - set(col_idx.keys())
    if missing:
        raise ValueError(f"Sheet missing columns: {sorted(missing)}. Found: {header}")

    out: List[dict] = []
    for r in rows[1:]:
        if not r:
            continue
        p = r[col_idx["path"]]
        s = r[col_idx["size_bytes"]]
        if p is None or s is None:
            continue
        try:
            out.append({"path": str(p), "size_bytes": int(s)})
        except Exception:
            continue
    return out

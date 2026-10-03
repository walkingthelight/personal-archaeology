#!/usr/bin/env python3
"""
Compares SHA-256 hashes of every original in an Apple Photos library against a folder and writes matches, photos-only, folder-only and duplicate-hash files to an Excel workbook.

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: pip: openpyxl
"""
from __future__ import annotations

import argparse
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.utils import get_column_letter


def find_photos_originals_root(photos_library: Path) -> Path:
    """
    Given a Photos Library package path, return the directory that contains originals.
    Tries common layouts: originals/ then Masters/.
    """
    if not photos_library.exists():
        raise FileNotFoundError(f"Photos library not found: {photos_library}")

    if photos_library.is_file():
        raise ValueError("Photos library path must be the .photoslibrary package directory, not a file.")

    candidates = [
        photos_library / "originals",
        photos_library / "Masters",
    ]
    for c in candidates:
        if c.exists() and c.is_dir():
            return c

    # Some libraries can nest; try a light search (bounded)
    for name in ("originals", "Masters"):
        found = list(photos_library.glob(f"**/{name}"))
        for f in found[:5]:
            if f.exists() and f.is_dir():
                return f

    raise FileNotFoundError(
        f"Could not find originals folder inside {photos_library}. "
        "Look for 'originals' or 'Masters' inside the package."
    )


def iter_files(root: Path, follow_symlinks: bool = False) -> Iterable[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
        # skip common junk
        dirnames[:] = [d for d in dirnames if d not in {".DS_Store", "__MACOSX"} and not d.startswith(".")]
        for fn in filenames:
            if fn == ".DS_Store" or fn.startswith("._"):
                continue
            p = Path(dirpath) / fn
            if p.is_file():
                yield p


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def file_meta(path: Path) -> Tuple[int, Optional[float]]:
    try:
        st = path.stat()
        return st.st_size, st.st_mtime
    except Exception:
        return -1, None


def hash_files(
    files: List[Path],
    max_workers: int = 8,
) -> Tuple[Dict[str, List[dict]], List[dict]]:
    """
    Returns:
      - hash_index: hash -> list of file records
      - errors: list of {path, error}
    """
    hash_index: Dict[str, List[dict]] = {}
    errors: List[dict] = []

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        fut_map = {ex.submit(sha256_file, p): p for p in files}
        for fut in as_completed(fut_map):
            p = fut_map[fut]
            try:
                digest = fut.result()
                size, mtime = file_meta(p)
                rec = {
                    "hash": digest,
                    "path": str(p),
                    "filename": p.name,
                    "size_bytes": size,
                    "mtime": datetime.fromtimestamp(mtime).isoformat(sep=" ", timespec="seconds") if mtime else "",
                }
                hash_index.setdefault(digest, []).append(rec)
            except Exception as e:
                errors.append({"path": str(p), "error": repr(e)})

    return hash_index, errors


def autosize_columns(ws):
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.value is None:
                continue
            max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[col_letter].width = min(max(12, max_len + 2), 80)


def write_xlsx(
    out_path: Path,
    photos_root: Path,
    folder_root: Path,
    matches: List[dict],
    photos_only: List[dict],
    folder_only: List[dict],
    photos_collisions: List[dict],
    folder_collisions: List[dict],
    errors: List[dict],
):
    wb = Workbook()

    # Summary
    ws = wb.active
    ws.title = "Summary"
    ws.append(["photos_originals_root", str(photos_root)])
    ws.append(["folder_root", str(folder_root)])
    ws.append(["matches_count", len(matches)])
    ws.append(["photos_only_count", len(photos_only)])
    ws.append(["folder_only_count", len(folder_only)])
    ws.append(["photos_duplicates_same_hash", len(photos_collisions)])
    ws.append(["folder_duplicates_same_hash", len(folder_collisions)])
    ws.append(["errors_count", len(errors)])
    autosize_columns(ws)

    def add_sheet(title: str, rows: List[dict], columns: List[str]):
        wsx = wb.create_sheet(title)
        wsx.append(columns)
        for r in rows:
            wsx.append([r.get(c, "") for c in columns])
        autosize_columns(wsx)

    match_cols = [
        "hash",
        "folder_path",
        "folder_filename",
        "folder_size_bytes",
        "folder_mtime",
        "photos_path",
        "photos_filename",
        "photos_size_bytes",
        "photos_mtime",
    ]
    add_sheet("Matches", matches, match_cols)

    base_cols = ["hash", "path", "filename", "size_bytes", "mtime"]
    add_sheet("PhotosOnly", photos_only, base_cols)
    add_sheet("FolderOnly", folder_only, base_cols)
    add_sheet("PhotosDupesSameHash", photos_collisions, base_cols)
    add_sheet("FolderDupesSameHash", folder_collisions, base_cols)

    if errors:
        add_sheet("Errors", errors, ["path", "error"])

    wb.save(out_path)


def main():
    ap = argparse.ArgumentParser(
        description="Compare SHA-256 hashes between Apple Photos Library originals and a folder; output Excel."
    )
    ap.add_argument("--photos-library", required=True, help="Path to Photos Library.photoslibrary package")
    ap.add_argument("--folder", required=True, help="Path to folder to compare against Photos originals")
    ap.add_argument("--out", default="hash_compare.xlsx", help="Output .xlsx path")
    ap.add_argument("--workers", type=int, default=8, help="Threads for hashing (I/O bound). Try 8-16.")
    args = ap.parse_args()

    photos_library = Path(args.photos_library).expanduser().resolve()
    folder_root = Path(args.folder).expanduser().resolve()
    out_path = Path(args.out).expanduser().resolve()

    photos_root = find_photos_originals_root(photos_library)

    photos_files = list(iter_files(photos_root))
    folder_files = list(iter_files(folder_root))

    print(f"Photos originals root: {photos_root}")
    print(f"Photos files: {len(photos_files)}")
    print(f"Folder files: {len(folder_files)}")

    photos_index, photos_errors = hash_files(photos_files, max_workers=args.workers)
    folder_index, folder_errors = hash_files(folder_files, max_workers=args.workers)
    errors = photos_errors + folder_errors

    photos_hashes = set(photos_index.keys())
    folder_hashes = set(folder_index.keys())
    common = photos_hashes & folder_hashes

    # Records where same hash appears multiple times within same source
    photos_collisions = []
    for h, recs in photos_index.items():
        if len(recs) > 1:
            photos_collisions.extend(recs)

    folder_collisions = []
    for h, recs in folder_index.items():
        if len(recs) > 1:
            folder_collisions.extend(recs)

    # Build match rows as pairings (folder rec x photos rec)
    matches: List[dict] = []
    for h in sorted(common):
        for f_rec in folder_index[h]:
            for p_rec in photos_index[h]:
                matches.append({
                    "hash": h,
                    "folder_path": f_rec["path"],
                    "folder_filename": f_rec["filename"],
                    "folder_size_bytes": f_rec["size_bytes"],
                    "folder_mtime": f_rec["mtime"],
                    "photos_path": p_rec["path"],
                    "photos_filename": p_rec["filename"],
                    "photos_size_bytes": p_rec["size_bytes"],
                    "photos_mtime": p_rec["mtime"],
                })

    photos_only: List[dict] = []
    for h in sorted(photos_hashes - folder_hashes):
        photos_only.extend(photos_index[h])

    folder_only: List[dict] = []
    for h in sorted(folder_hashes - photos_hashes):
        folder_only.extend(folder_index[h])

    write_xlsx(
        out_path=out_path,
        photos_root=photos_root,
        folder_root=folder_root,
        matches=matches,
        photos_only=photos_only,
        folder_only=folder_only,
        photos_collisions=photos_collisions,
        folder_collisions=folder_collisions,
        errors=errors,
    )

    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
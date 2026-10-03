#!/usr/bin/env python3
"""
Faster staged version of the Photos-vs-folder hash comparison: ignores files over 1 GB, matches by size, then a fast head-and-tail hash, then full SHA-256 only for the candidates; writes an Excel workbook that includes the sheet the photos-only copy script reads.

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


# -----------------------------
# Apple Photos originals locator
# -----------------------------
def find_photos_originals_root(photos_library: Path) -> Path:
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

    for name in ("originals", "Masters"):
        found = list(photos_library.glob(f"**/{name}"))
        for f in found[:10]:
            if f.exists() and f.is_dir():
                return f

    raise FileNotFoundError(
        f"Could not find originals folder inside {photos_library}. "
        "Look for 'originals' or 'Masters' inside the package."
    )


# -----------------------------
# File walking and metadata
# -----------------------------
def iter_files(root: Path, follow_symlinks: bool = False) -> Iterable[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
        dirnames[:] = [d for d in dirnames if d not in {".DS_Store", "__MACOSX"} and not d.startswith(".")]
        for fn in filenames:
            if fn == ".DS_Store" or fn.startswith("._"):
                continue
            p = Path(dirpath) / fn
            if p.is_file():
                yield p


def safe_stat(path: Path) -> Tuple[int, Optional[float]]:
    try:
        st = path.stat()
        return int(st.st_size), float(st.st_mtime)
    except Exception:
        return -1, None


def iso_mtime(mtime: Optional[float]) -> str:
    if not mtime:
        return ""
    return datetime.fromtimestamp(mtime).isoformat(sep=" ", timespec="seconds")


# -----------------------------
# Hash functions
# -----------------------------
def sha256_full(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_fast_head_tail(path: Path, tail_bytes: int, head_bytes: int) -> str:
    """
    Fast signature that reads only the first head_bytes and last tail_bytes.
    Includes file size in the digest to reduce collisions across sizes.

    This is not proof of equality. It is a filter.
    """
    size, _ = safe_stat(path)
    if size < 0:
        raise OSError(f"Could not stat: {path}")

    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    h.update(b"\0")

    with path.open("rb") as f:
        head = f.read(min(head_bytes, size))
        h.update(head)

        if size > head_bytes:
            # Seek to tail
            tail_start = max(0, size - tail_bytes)
            f.seek(tail_start)
            tail = f.read(min(tail_bytes, size))
            h.update(tail)

    return h.hexdigest()


# -----------------------------
# Parallel hashing helpers
# -----------------------------
def hash_records(
    records: List[dict],
    mode: str,
    max_workers: int,
    head_bytes: int,
    tail_bytes: int,
) -> Tuple[Dict[str, List[dict]], List[dict]]:
    """
    mode: "fast" or "full"
    Returns (index: digest -> [records], errors)
    """
    index: Dict[str, List[dict]] = {}
    errors: List[dict] = []

    def work(rec: dict) -> Tuple[str, dict]:
        p = Path(rec["path"])
        if mode == "fast":
            digest = sha256_fast_head_tail(p, tail_bytes=tail_bytes, head_bytes=head_bytes)
        else:
            digest = sha256_full(p)
        return digest, rec

    total = len(records)
    done = 0
    step = max(1, total // 50)  # print about 50 updates

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        fut_map = {ex.submit(work, r): r for r in records}
        for fut in as_completed(fut_map):
            try:
                digest, rec = fut.result()
                rec2 = dict(rec)
                rec2["digest"] = digest
                index.setdefault(digest, []).append(rec2)
            except Exception as e:
                r = fut_map[fut]
                errors.append({"path": r.get("path", ""), "error": repr(e)})

            done += 1
            if done % step == 0 or done == total:
                print(f"{mode} hashing: {done}/{total}")

    return index, errors


# -----------------------------
# Excel output
# -----------------------------
def autosize_columns(ws):
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.value is None:
                continue
            max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[col_letter].width = min(max(12, max_len + 2), 80)


def add_sheet(wb: Workbook, title: str, rows: List[dict], columns: List[str]) -> None:
    ws = wb.create_sheet(title)
    ws.append(columns)
    for r in rows:
        ws.append([r.get(c, "") for c in columns])
    autosize_columns(ws)


def write_xlsx(
    out_path: Path,
    summary_rows: List[Tuple[str, object]],
    matches: List[dict],
    photos_only: List[dict],
    folder_only: List[dict],
    ignored_photos: List[dict],
    ignored_folder: List[dict],
    errors: List[dict],
) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    for k, v in summary_rows:
        ws.append([k, v])
    autosize_columns(ws)

    match_cols = [
        "full_sha256",
        "size_bytes",
        "folder_path",
        "folder_filename",
        "folder_mtime",
        "photos_path",
        "photos_filename",
        "photos_mtime",
    ]
    add_sheet(wb, "MatchesFullSHA256", matches, match_cols)

    base_cols = ["size_bytes", "path", "filename", "mtime"]
    add_sheet(wb, "PhotosOnlyCandidates", photos_only, base_cols)
    add_sheet(wb, "FolderOnlyCandidates", folder_only, base_cols)

    add_sheet(wb, "IgnoredPhotosOver1GB", ignored_photos, base_cols)
    add_sheet(wb, "IgnoredFolderOver1GB", ignored_folder, base_cols)

    if errors:
        add_sheet(wb, "Errors", errors, ["path", "error"])

    wb.save(out_path)


# -----------------------------
# Main pipeline
# -----------------------------
def build_records(root: Path, label: str, max_size_bytes: int) -> Tuple[List[dict], List[dict]]:
    kept: List[dict] = []
    ignored: List[dict] = []

    for p in iter_files(root):
        size, mtime = safe_stat(p)
        rec = {
            "source": label,
            "path": str(p),
            "filename": p.name,
            "size_bytes": size,
            "mtime": iso_mtime(mtime),
        }
        if size < 0:
            ignored.append(rec)
            continue
        if size > max_size_bytes:
            ignored.append(rec)
        else:
            kept.append(rec)

    return kept, ignored


def main():
    ap = argparse.ArgumentParser(
        description="Staged compare: ignore >1GB, size filter, fast head+tail hash, then full SHA-256 for candidates. Output Excel."
    )
    ap.add_argument("--photos-library", required=True, help="Path to Photos Library.photoslibrary package")
    ap.add_argument("--folder", required=True, help="Path to folder to compare against Photos originals")
    ap.add_argument("--out", default="hash_compare_staged.xlsx", help="Output .xlsx path")
    ap.add_argument("--workers", type=int, default=12, help="Threads for hashing. External drives often like 4-12.")
    ap.add_argument("--max-size-mb", type=int, default=1024, help="Ignore files larger than this size in MB. Default 1024 (1GB).")
    ap.add_argument("--fast-head-mb", type=int, default=4, help="Fast hash reads this many MB from start. Default 4.")
    ap.add_argument("--fast-tail-mb", type=int, default=4, help="Fast hash reads this many MB from end. Default 4.")
    args = ap.parse_args()

    photos_library = Path(args.photos_library).expanduser().resolve()
    folder_root = Path(args.folder).expanduser().resolve()
    out_path = Path(args.out).expanduser().resolve()

    photos_root = find_photos_originals_root(photos_library)

    max_size_bytes = args.max_size_mb * 1024 * 1024
    head_bytes = args.fast_head_mb * 1024 * 1024
    tail_bytes = args.fast_tail_mb * 1024 * 1024

    print(f"Photos originals root: {photos_root}")
    print(f"Folder root: {folder_root}")
    print(f"Ignore files over: {args.max_size_mb} MB")
    print(f"Fast hash head: {args.fast_head_mb} MB, tail: {args.fast_tail_mb} MB")
    print("Scanning files...")

    photos_records, ignored_photos = build_records(photos_root, "photos", max_size_bytes=max_size_bytes)
    folder_records, ignored_folder = build_records(folder_root, "folder", max_size_bytes=max_size_bytes)

    print(f"Photos kept: {len(photos_records)}; ignored: {len(ignored_photos)}")
    print(f"Folder kept: {len(folder_records)}; ignored: {len(ignored_folder)}")

    # Size-first filtering
    photos_by_size: Dict[int, List[dict]] = {}
    for r in photos_records:
        photos_by_size.setdefault(r["size_bytes"], []).append(r)

    folder_by_size: Dict[int, List[dict]] = {}
    for r in folder_records:
        folder_by_size.setdefault(r["size_bytes"], []).append(r)

    common_sizes = set(photos_by_size.keys()) & set(folder_by_size.keys())

    photos_candidates = [r for s in common_sizes for r in photos_by_size[s]]
    folder_candidates = [r for s in common_sizes for r in folder_by_size[s]]

    photos_only = [r for s in set(photos_by_size.keys()) - common_sizes for r in photos_by_size[s]]
    folder_only = [r for s in set(folder_by_size.keys()) - common_sizes for r in folder_by_size[s]]

    print(f"Common sizes: {len(common_sizes)}")
    print(f"Candidates after size filter: photos={len(photos_candidates)}, folder={len(folder_candidates)}")

    errors: List[dict] = []

    # Fast hash stage
    print("Starting fast hashing (filter stage)...")
    photos_fast_index, e1 = hash_records(
        photos_candidates,
        mode="fast",
        max_workers=args.workers,
        head_bytes=head_bytes,
        tail_bytes=tail_bytes,
    )
    folder_fast_index, e2 = hash_records(
        folder_candidates,
        mode="fast",
        max_workers=args.workers,
        head_bytes=head_bytes,
        tail_bytes=tail_bytes,
    )
    errors.extend(e1)
    errors.extend(e2)

    common_fast = set(photos_fast_index.keys()) & set(folder_fast_index.keys())
    print(f"Fast-hash matches (candidate groups): {len(common_fast)}")

    # Build full-hash candidate record lists from fast matches only
    photos_full_candidates: List[dict] = []
    folder_full_candidates: List[dict] = []
    for d in common_fast:
        photos_full_candidates.extend(photos_fast_index[d])
        folder_full_candidates.extend(folder_fast_index[d])

    # Full SHA stage
    print("Starting full SHA-256 hashing (proof stage)...")
    photos_full_index, e3 = hash_records(
        photos_full_candidates,
        mode="full",
        max_workers=args.workers,
        head_bytes=head_bytes,
        tail_bytes=tail_bytes,
    )
    folder_full_index, e4 = hash_records(
        folder_full_candidates,
        mode="full",
        max_workers=args.workers,
        head_bytes=head_bytes,
        tail_bytes=tail_bytes,
    )
    errors.extend(e3)
    errors.extend(e4)

    common_full = set(photos_full_index.keys()) & set(folder_full_index.keys())
    print(f"Full SHA-256 matches: {len(common_full)}")

    # Pair up matches for Excel
    matches: List[dict] = []
    for full_sha in sorted(common_full):
        p_recs = photos_full_index[full_sha]
        f_recs = folder_full_index[full_sha]
        for pr in p_recs:
            for fr in f_recs:
                matches.append({
                    "full_sha256": full_sha,
                    "size_bytes": pr.get("size_bytes", ""),
                    "folder_path": fr.get("path", ""),
                    "folder_filename": fr.get("filename", ""),
                    "folder_mtime": fr.get("mtime", ""),
                    "photos_path": pr.get("path", ""),
                    "photos_filename": pr.get("filename", ""),
                    "photos_mtime": pr.get("mtime", ""),
                })

    summary_rows = [
        ("photos_originals_root", str(photos_root)),
        ("folder_root", str(folder_root)),
        ("max_size_mb_ignored_over", args.max_size_mb),
        ("fast_head_mb", args.fast_head_mb),
        ("fast_tail_mb", args.fast_tail_mb),
        ("photos_kept_under_limit", len(photos_records)),
        ("folder_kept_under_limit", len(folder_records)),
        ("photos_ignored_over_limit_or_error", len(ignored_photos)),
        ("folder_ignored_over_limit_or_error", len(ignored_folder)),
        ("common_sizes_count", len(common_sizes)),
        ("photos_candidates_after_size_filter", len(photos_candidates)),
        ("folder_candidates_after_size_filter", len(folder_candidates)),
        ("fast_hash_common_groups", len(common_fast)),
        ("photos_full_hash_candidates", len(photos_full_candidates)),
        ("folder_full_hash_candidates", len(folder_full_candidates)),
        ("full_sha256_match_hashes_count", len(common_full)),
        ("match_rows_written", len(matches)),
        ("errors_count", len(errors)),
    ]

    print(f"Writing Excel: {out_path}")
    write_xlsx(
        out_path=out_path,
        summary_rows=summary_rows,
        matches=matches,
        photos_only=photos_only,
        folder_only=folder_only,
        ignored_photos=ignored_photos,
        ignored_folder=ignored_folder,
        errors=errors,
    )
    print("Done.")


if __name__ == "__main__":
    main()
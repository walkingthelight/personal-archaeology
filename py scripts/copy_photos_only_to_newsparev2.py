#!/usr/bin/env python3
"""
Second version of the photos-only copier: adds a free-space reserve that stops the copy when the destination runs low, and a choice between `ditto` (keeps macOS metadata) and a Python copy.

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: pip: openpyxl; programs: ditto
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from openpyxl import load_workbook


ONE_GB = 1024 * 1024 * 1024


def read_summary(ws) -> Dict[str, str]:
    """
    Expects Summary sheet with rows like: key | value
    """
    out: Dict[str, str] = {}
    for row in ws.iter_rows(min_row=1, values_only=True):
        if not row or row[0] is None:
            continue
        key = str(row[0]).strip()
        val = "" if len(row) < 2 or row[1] is None else str(row[1]).strip()
        if key:
            out[key] = val
    return out


def read_photos_only(ws) -> List[dict]:
    """
    Expects PhotosOnlyCandidates columns:
      size_bytes | path | filename | mtime
    """
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    header = [str(x).strip() if x is not None else "" for x in rows[0]]
    col_idx = {name: i for i, name in enumerate(header)}

    required = {"size_bytes", "path"}
    missing = required - set(col_idx.keys())
    if missing:
        raise ValueError(f"PhotosOnlyCandidates sheet missing columns: {sorted(missing)}. Found: {header}")

    out: List[dict] = []
    for r in rows[1:]:
        if not r:
            continue
        p = r[col_idx["path"]]
        s = r[col_idx["size_bytes"]]
        if p is None or s is None:
            continue
        try:
            size_bytes = int(s)
        except Exception:
            continue
        out.append({"path": str(p), "size_bytes": size_bytes})
    return out


def safe_relative(path: Path, root: Path) -> Path:
    """
    Return relative path from root if possible; otherwise fall back to filename only.
    """
    try:
        return path.resolve().relative_to(root.resolve())
    except Exception:
        return Path(path.name)


def bytes_human(n: int) -> str:
    step = 1024.0
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    v = float(n)
    for u in units:
        if v < step:
            return f"{v:.2f} {u}"
        v /= step
    return f"{v:.2f} EB"


def ensure_free_space_or_stop(dest_root: Path, bytes_needed: int, reserve_bytes: int) -> Tuple[bool, int]:
    """
    Returns (ok, free_bytes).
    ok is True if free space >= bytes_needed + reserve_bytes
    """
    usage = shutil.disk_usage(dest_root)
    free = int(usage.free)
    ok = free >= (bytes_needed + reserve_bytes)
    return ok, free


def copy_preserve_metadata(src: Path, dest: Path, method: str) -> None:
    """
    Copies src -> dest, preserving metadata as much as possible.
    - ditto: best for macOS metadata (xattrs/resource forks) when supported by filesystem
    - python: shutil.copy2 (preserves basic stat data best effort)
    """
    if method == "ditto":
        # /usr/bin/ditto exists on macOS and preserves extended attributes/resource forks
        subprocess.run(["/usr/bin/ditto", str(src), str(dest)], check=True)
    elif method == "python":
        shutil.copy2(src, dest)
    else:
        raise ValueError(f"Unknown copy method: {method}")


def copy_files(
    records: List[dict],
    photos_root: Path,
    dest_root: Path,
    dest_subfolder: str,
    max_size_bytes: int,
    dry_run: bool,
    copy_method: str,
    reserve_mb: int,
) -> Tuple[List[dict], List[dict], List[dict], bool]:
    """
    Returns (copied, skipped, errors, stopped_for_space)

    skipped reasons: over_limit | missing_source | already_exists
    """
    copied: List[dict] = []
    skipped: List[dict] = []
    errors: List[dict] = []
    stopped_for_space = False

    reserve_bytes = reserve_mb * 1024 * 1024
    dest_base = dest_root / dest_subfolder

    total = len(records)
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

        ok_space, free_bytes = ensure_free_space_or_stop(dest_root, bytes_needed=size_bytes, reserve_bytes=reserve_bytes)
        if not ok_space:
            stopped_for_space = True
            print("\nStopping to avoid running out of disk space.")
            print(f"Free space on destination: {bytes_human(free_bytes)}")
            print(f"Bytes needed for next file: {bytes_human(size_bytes)}")
            print(f"Reserve (kept free): {bytes_human(reserve_bytes)}")
            print(f"Next source file: {src}")
            print(f"Planned destination: {dest}")
            break

        try:
            if not dry_run:
                dest.parent.mkdir(parents=True, exist_ok=True)
                copy_preserve_metadata(src, dest, method=copy_method)
            copied.append({"path": str(src), "dest": str(dest), "size_bytes": size_bytes})
        except Exception as e:
            errors.append({"path": str(src), "dest": str(dest), "error": repr(e)})

        if i % 250 == 0 or i == total:
            print(
                f"Processed {i}/{total}... copied={len(copied)} skipped={len(skipped)} errors={len(errors)}"
            )

    return copied, skipped, errors, stopped_for_space


def main():
    ap = argparse.ArgumentParser(
        description=(
            "Copy files listed in PhotosOnlyCandidates (from staged hash compare xlsx) "
            "into NewSpare, skipping files over 1GB and stopping gracefully if disk is low."
        )
    )
    ap.add_argument("--xlsx", required=True, help="Path to hash_compare_staged.xlsx")
    ap.add_argument("--dest", default="", help="Destination root (NewSpare). If omitted, uses folder_root from Summary.")
    ap.add_argument("--photos-root", default="", help="Photos originals root. If omitted, uses photos_originals_root from Summary.")
    ap.add_argument("--sheet", default="PhotosOnlyCandidates", help="Sheet name containing photos-only rows.")
    ap.add_argument("--dest-subfolder", default="_FromPhotos_Missing", help="Subfolder created inside destination root.")
    ap.add_argument("--max-size-mb", type=int, default=1024, help="Ignore files larger than this many MB (default 1024).")
    ap.add_argument(
        "--copy-method",
        choices=["ditto", "python"],
        default="ditto",
        help="Copy method. 'ditto' preserves macOS metadata best. 'python' uses shutil.copy2.",
    )
    ap.add_argument(
        "--reserve-mb",
        type=int,
        default=2048,
        help="Keep this much free space on the destination volume and stop when below it (default 2048 MB).",
    )
    ap.add_argument("--dry-run", action="store_true", help="Print what would be copied, but do not copy.")
    args = ap.parse_args()

    xlsx_path = Path(args.xlsx).expanduser().resolve()
    if not xlsx_path.exists():
        print(f"XLSX not found: {xlsx_path}", file=sys.stderr)
        sys.exit(2)

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)

    if "Summary" not in wb.sheetnames:
        print(f"Workbook missing Summary sheet. Found: {wb.sheetnames}", file=sys.stderr)
        sys.exit(2)

    summary = read_summary(wb["Summary"])

    photos_root_str = args.photos_root or summary.get("photos_originals_root", "")
    dest_root_str = args.dest or summary.get("folder_root", "")

    if not photos_root_str:
        print("photos_root not provided and Summary lacks photos_originals_root.", file=sys.stderr)
        sys.exit(2)
    if not dest_root_str:
        print("dest not provided and Summary lacks folder_root.", file=sys.stderr)
        sys.exit(2)

    photos_root = Path(photos_root_str).expanduser().resolve()
    dest_root = Path(dest_root_str).expanduser().resolve()

    if args.sheet not in wb.sheetnames:
        print(f"Workbook missing sheet '{args.sheet}'. Found: {wb.sheetnames}", file=sys.stderr)
        sys.exit(2)

    records = read_photos_only(wb[args.sheet])

    max_size_bytes = args.max_size_mb * 1024 * 1024

    print(f"XLSX: {xlsx_path}")
    print(f"Photos root: {photos_root}")
    print(f"Destination root: {dest_root}")
    print(f"Destination subfolder: {args.dest_subfolder}")
    print(f"Max size ignored over: {args.max_size_mb} MB")
    print(f"Copy method: {args.copy_method}")
    print(f"Reserve free space: {args.reserve_mb} MB")
    print(f"Dry run: {args.dry_run}")
    print(f"Rows in {args.sheet}: {len(records)}")

    copied, skipped, errors, stopped_for_space = copy_files(
        records=records,
        photos_root=photos_root,
        dest_root=dest_root,
        dest_subfolder=args.dest_subfolder,
        max_size_bytes=max_size_bytes,
        dry_run=args.dry_run,
        copy_method=args.copy_method,
        reserve_mb=args.reserve_mb,
    )

    print("\nDone.")
    print(f"Copied: {len(copied)}")
    print(f"Skipped: {len(skipped)}")
    print(f"Errors: {len(errors)}")
    print(f"Stopped for low disk space: {stopped_for_space}")

    if args.dry_run and copied:
        print("\nSample planned copies (first 10):")
        for r in copied[:10]:
            print(f"  {r['path']} -> {r['dest']}")

    if errors:
        print("\nSample errors (first 10):")
        for e in errors[:10]:
            print(f"  {e['path']} -> {e.get('dest','')} : {e['error']}")


if __name__ == "__main__":
    main()
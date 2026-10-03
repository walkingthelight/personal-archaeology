#!/usr/bin/env python3
"""
Copies the files listed on the PhotosOnlyCandidates sheet of a staged hash-compare workbook (in the Photos library but missing from NewSpare) into a `_FromPhotos_Missing` folder, skipping files over 1 GB; supports `--dry-run`.

Project: Photo/video library utilities (Jan–Feb 2026)
Status: dormant
Needs: pip: openpyxl
"""
from __future__ import annotations

import argparse
import shutil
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
    Return relative path from root if possible; otherwise fall back to a safe flattened path.
    """
    try:
        return path.resolve().relative_to(root.resolve())
    except Exception:
        # fallback: use filename only (not ideal, but prevents crash)
        return Path(path.name)


def copy_files(
    records: List[dict],
    photos_root: Path,
    newspare_root: Path,
    dest_subfolder: str,
    max_size_bytes: int,
    dry_run: bool,
) -> Tuple[List[dict], List[dict], List[dict]]:
    """
    Returns (copied, skipped, errors)
    skipped reasons: over_limit | missing_source | already_exists
    """
    copied: List[dict] = []
    skipped: List[dict] = []
    errors: List[dict] = []

    dest_base = newspare_root / dest_subfolder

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
                shutil.copy2(src, dest)  # copy2 preserves timestamps/metadata best-effort
            copied.append({"path": str(src), "dest": str(dest), "size_bytes": size_bytes})
        except Exception as e:
            errors.append({"path": str(src), "dest": str(dest), "error": repr(e)})

        # light progress output
        if i % 250 == 0 or i == len(records):
            print(f"Processed {i}/{len(records)}... copied={len(copied)} skipped={len(skipped)} errors={len(errors)}")

    return copied, skipped, errors


def main():
    ap = argparse.ArgumentParser(
        description="Copy files listed in PhotosOnlyCandidates (from staged hash compare xlsx) into NewSpare, skipping >1GB."
    )
    ap.add_argument("--xlsx", required=True, help="Path to hash_compare_staged.xlsx")
    ap.add_argument("--dest", default="", help="Destination root (NewSpare). If omitted, uses folder_root from Summary.")
    ap.add_argument("--photos-root", default="", help="Photos originals root. If omitted, uses photos_originals_root from Summary.")
    ap.add_argument("--sheet", default="PhotosOnlyCandidates", help="Sheet name containing photos-only rows.")
    ap.add_argument("--dest-subfolder", default="_FromPhotos_Missing", help="Subfolder created inside dest root.")
    ap.add_argument("--max-size-mb", type=int, default=1024, help="Ignore files larger than this many MB (default 1024).")
    ap.add_argument("--dry-run", action="store_true", help="Print what would be copied, but do not copy.")
    args = ap.parse_args()

    xlsx_path = Path(args.xlsx).expanduser().resolve()
    if not xlsx_path.exists():
        raise FileNotFoundError(f"XLSX not found: {xlsx_path}")

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)

    if "Summary" not in wb.sheetnames:
        raise ValueError(f"Workbook missing Summary sheet. Found: {wb.sheetnames}")

    summary = read_summary(wb["Summary"])

    photos_root = Path(args.photos_root or summary.get("photos_originals_root", "")).expanduser()
    if not str(photos_root):
        raise ValueError("photos_root not provided and Summary lacks photos_originals_root.")
    photos_root = photos_root.resolve()

    dest_root = Path(args.dest or summary.get("folder_root", "")).expanduser()
    if not str(dest_root):
        raise ValueError("dest not provided and Summary lacks folder_root.")
    dest_root = dest_root.resolve()

    if args.sheet not in wb.sheetnames:
        raise ValueError(f"Workbook missing sheet '{args.sheet}'. Found: {wb.sheetnames}")

    records = read_photos_only(wb[args.sheet])

    max_size_bytes = args.max_size_mb * 1024 * 1024

    print(f"XLSX: {xlsx_path}")
    print(f"Photos root: {photos_root}")
    print(f"Destination root: {dest_root}")
    print(f"Destination subfolder: {args.dest_subfolder}")
    print(f"Max size: {args.max_size_mb} MB")
    print(f"Dry run: {args.dry_run}")
    print(f"Rows in {args.sheet}: {len(records)}")

    copied, skipped, errors = copy_files(
        records=records,
        photos_root=photos_root,
        newspare_root=dest_root,
        dest_subfolder=args.dest_subfolder,
        max_size_bytes=max_size_bytes,
        dry_run=args.dry_run,
    )

    print("\nDone.")
    print(f"Copied: {len(copied)}")
    print(f"Skipped: {len(skipped)}")
    print(f"Errors: {len(errors)}")

    if args.dry_run and copied:
        print("\nSample planned copies (first 10):")
        for r in copied[:10]:
            print(f"  {r['path']} -> {r['dest']}")


if __name__ == "__main__":
    main()
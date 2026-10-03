#!/usr/bin/env python3
"""
dupe_reporter.py — Scan a directory, detect potential duplicate files, and write an Excel report.

Usage examples:
  # Scan PDFs under ~/Documents; write report next to root
  python dupe_reporter.py ~/Documents

  # Custom output path and file types (comma-separated, case-insensitive)
  python dupe_reporter.py ~/Archive --out ~/Desktop/dupe_report.xlsx --ext pdf,docx

  # Faster hashing (md5) and include a loose "name+size" suspicion flag
  python dupe_reporter.py ~/Docs --algo md5 --loose-name-flag

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: pip: openpyxl
"""

import argparse
import hashlib
import os
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from typing import Dict, List, Tuple, Iterable

# Third-party: openpyxl (ships on many systems; install with: pip install openpyxl)
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

CHUNK = 1024 * 1024  # 1 MiB


def human_dt(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).isoformat(timespec="seconds")
    except Exception:
        return ""


def iter_files(root: Path, exts: Iterable[str]) -> Iterable[Path]:
    exts_norm = {e.lower().lstrip(".") for e in exts}
    for dirpath, _, filenames in os.walk(root):
        for fn in filenames:
            p = Path(dirpath) / fn
            # skip symlinks
            try:
                if p.is_symlink():
                    continue
            except OSError:
                continue
            if not exts_norm:
                yield p
            else:
                if p.suffix.lower().lstrip(".") in exts_norm:
                    yield p


def hash_file(path: Path, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with path.open("rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def normalize_basename_for_loose_flag(name: str) -> str:
    # crude: strip punctuation-like chars & collapse spaces; lowercase
    import re
    s = name.lower()
    s = re.sub(r"[\s\-_\.]+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    s = " ".join(s.split())
    return s


def pick_keep_candidate(paths: List[Path]) -> Path:
    """
    Heuristic: keep the file with the *most recent* modified time; if tie, the shortest path.
    Change this to oldest/newest/shortest/longest as you prefer.
    """
    def key(p: Path):
        st = p.stat()
        return (st.st_mtime, -len(str(p)))
    return sorted(paths, key=key, reverse=True)[0]


def autosize(ws):
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            try:
                max_len = max(max_len, len(str(cell.value)))
            except Exception:
                pass
        ws.column_dimensions[col_letter].width = min(80, max(12, max_len + 2))


def main():
    ap = argparse.ArgumentParser(description="Scan for duplicate files and write a detailed Excel report.")
    ap.add_argument("root", type=Path, help="Directory to scan (recursively).")
    ap.add_argument("--ext", default="pdf", help="Comma-separated list of file extensions to include (default: pdf). Empty for all.")
    ap.add_argument("--out", type=Path, default=None, help="Output .xlsx path (default: <root>/_dupe_report.xlsx).")
    ap.add_argument("--algo", choices=["sha256", "md5"], default="sha256", help="Hash algorithm (sha256 default; md5 is faster).")
    ap.add_argument("--loose-name-flag", action="store_true",
                    help="Add a heuristic flag for files that share (normalized) name+size even if content hash differs/not computed.")
    args = ap.parse_args()

    root = args.root.resolve()
    if not root.exists():
        raise SystemExit(f"Root not found: {root}")

    exts = [e.strip() for e in args.ext.split(",")] if args.ext.strip() != "" else []
    out = (args.out or (root / "_dupe_report.xlsx")).resolve()

    print(f"Scanning: {root}")
    if exts:
        print(f"Extensions: {', '.join(exts)}")
    else:
        print("Extensions: (all)")

    files = list(iter_files(root, exts))
    print(f"Found {len(files)} files to inspect.")

    # Stage 1: group by size to avoid hashing unique sizes
    by_size: Dict[int, List[Path]] = defaultdict(list)
    for p in files:
        try:
            sz = p.stat().st_size
        except OSError:
            continue
        by_size[sz].append(p)

    # Stage 2: for sizes with >1 file, compute hash
    hash_groups: Dict[str, List[Path]] = defaultdict(list)
    size_dupe_candidates = sum(1 for _, v in by_size.items() if len(v) > 1)
    print(f"Computing hashes for {size_dupe_candidates} size-candidate groups...")

    for sz, paths in by_size.items():
        if len(paths) == 1:
            continue
        for p in paths:
            try:
                h = hash_file(p, args.algo)
            except Exception as e:
                print(f"[WARN] cannot hash {p}: {e}")
                continue
            hash_groups[h].append(p)

    # Build loose "name+size" suspicion (optional)
    loose_map: Dict[Tuple[int, str], List[Path]] = defaultdict(list)
    if args.loose_name_flag:
        for p in files:
            try:
                st = p.stat()
                key = (st.st_size, normalize_basename_for_loose_flag(p.stem))
                loose_map[key].append(p)
            except OSError:
                continue

    # Prepare workbook
    wb = Workbook()
    ws_files = wb.active
    ws_files.title = "Files"

    files_header = [
        "group_hash",            # content hash (same => duplicates)
        "group_size",            # number of items in that hash group
        "duplicate_rank",        # 1 = suggested keep, >=2 duplicates
        "algo",
        "file_name",
        "extension",
        "absolute_path",
        "relative_path",
        "parent_dir",
        "size_bytes",
        "mtime_iso",
        "ctime_iso",
        # convenience columns for future actions (intentionally blank for you to fill later)
        "action",                # e.g., keep/delete/move/rename
        "new_name",              # proposed new basename (no path)
        "new_parent",            # proposed new parent directory
        "notes",
        # extra signals
        "loose_match_key",       # name+size normalized key (if enabled)
        "loose_group_size"       # how many share that key
    ]
    ws_files.append(files_header)

    # Build a quick lookup of group sizes and keep suggestions
    hash_to_group_size = {h: len(ps) for h, ps in hash_groups.items()}
    hash_to_keep = {h: pick_keep_candidate(ps) for h, ps in hash_groups.items() if len(ps) >= 2}

    # Fill file rows
    total_rows = 0
    for p in sorted(files, key=lambda q: str(q).lower()):
        st = None
        try:
            st = p.stat()
        except OSError:
            continue

        rel = p.relative_to(root) if p.is_relative_to(root) else Path(os.path.relpath(p, root))
        parent = p.parent
        ext = p.suffix.lower().lstrip(".")
        algo = args.algo

        # hash info (only if part of a size-candidate group we hashed)
        group_hash = None
        group_sz = ""
        dup_rank = ""
        if st.st_size in by_size and len(by_size[st.st_size]) > 1:
            try:
                group_hash = hash_file(p, algo)
                if group_hash in hash_groups and len(hash_groups[group_hash]) >= 2:
                    group_sz = len(hash_groups[group_hash])
                    keep_path = hash_to_keep[group_hash]
                    dup_rank = 1 if p == keep_path else 2  # 1=keep suggestion, 2=duplicate
                else:
                    group_sz = 1
                    dup_rank = ""
            except Exception:
                group_hash = None

        # loose key (optional)
        loose_key = ""
        loose_ct = ""
        if args.loose_name_flag:
            k = (st.st_size, normalize_basename_for_loose_flag(p.stem))
            loose_key = f"{k[0]}|{k[1]}"
            c = len(loose_map.get(k, []))
            loose_ct = c if c > 1 else ""

        ws_files.append([
            group_hash or "",
            group_sz,
            dup_rank,
            algo if group_hash else "",
            p.name,
            ext,
            str(p),
            str(rel),
            str(parent),
            st.st_size,
            human_dt(st.st_mtime),
            human_dt(st.st_ctime),
            "",  # action (you fill)
            "",  # new_name (you fill)
            "",  # new_parent (you fill)
            "",  # notes (you fill)
            loose_key,
            loose_ct
        ])
        total_rows += 1

    autosize(ws_files)

    # Groups sheet
    ws_groups = wb.create_sheet("Groups")
    ws_groups.append([
        "group_hash",
        "group_size",
        "algo",
        "example_file",
        "all_members_semicolon_sep"
    ])

    for h, members in sorted(hash_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(members) < 2:
            continue
        members_sorted = sorted(members, key=lambda p: str(p).lower())
        ws_groups.append([
            h,
            len(members),
            args.algo,
            str(members_sorted[0]),
            "; ".join(str(m) for m in members_sorted)
        ])

    autosize(ws_groups)

    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"Report written: {out}")
    print(f"Rows (Files sheet): {total_rows}")
    print(f"Duplicate groups (Groups sheet): {sum(1 for _ in ws_groups.iter_rows(min_row=2, values_only=True))}")


if __name__ == "__main__":
    main()

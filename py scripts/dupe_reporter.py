#!/usr/bin/env python3
"""
dupe_reporter.py — Scan a directory, detect duplicate files, and write an Excel report.

Features:
- FORCE rebuild of the venv on every run (safe two-hop logic via prepare_filing)
- Interactive prompts for scan root + output file path
- Numbered backup behavior for existing reports
- Progress bar for hashing (tqdm)

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: pip: openpyxl, tqdm
"""

from __future__ import annotations

# --------------------------- VENV BOOTSTRAP ---------------------------
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

def _fallback_ensure_venv():
    """
    Minimal fallback: creates .venv next to this script, installs openpyxl,
    then re-execs using that interpreter. Used only if prepare_filing.py missing.
    """
    import subprocess, venv, shutil
    venv_dir = SCRIPT_DIR / ".venv"
    if venv_dir.exists():
        shutil.rmtree(venv_dir)
    venv.EnvBuilder(with_pip=True, clear=False, symlinks=True, upgrade=False).create(venv_dir)
    py = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([str(py), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "--upgrade-strategy", "only-if-needed",
                    "openpyxl>=3.1"], check=True)
    os.execve(str(py), [str(py), str(Path(sys.argv[0]).resolve())], os.environ.copy())

try:
    from prepare_filing import ensure_venv
    # ---- FORCE REBUILD EVERY RUN ----
    ensure_venv(project_name="dupe_report", force_rebuild=True)
except Exception:
    _fallback_ensure_venv()

# ----------------------- SAFE TO IMPORT EVERYTHING ELSE -----------------------
import argparse
import hashlib
from datetime import datetime
from collections import defaultdict
from typing import Dict, List, Tuple, Iterable

try:
    from tqdm import tqdm
except Exception:
    def tqdm(iterable=None, total=None, **kwargs):
        return iterable

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

CHUNK = 1024 * 1024  # 1 MiB


# -------- utility functions --------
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
    import re
    s = name.lower()
    s = re.sub(r"[\s\-_\.]+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    s = " ".join(s.split())
    return s


def pick_keep_candidate(paths: List[Path]) -> Path:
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


def is_rel_to(p: Path, base: Path) -> bool:
    try:
        p.relative_to(base)
        return True
    except Exception:
        return False


def next_numbered_backup(path: Path) -> Path:
    stem, suffix = path.stem, path.suffix
    i = 1
    while True:
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not candidate.exists():
            return candidate
        i += 1


# -------- main logic --------
def main():
    ap = argparse.ArgumentParser(description="Scan for duplicate files and write a detailed Excel report.")
    ap.add_argument("--root", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--ext", default="pdf")
    ap.add_argument("--algo", choices=["sha256", "md5"], default="sha256")
    ap.add_argument("--loose-name-flag", action="store_true")
    ap.add_argument("--no-progress", action="store_true")
    args = ap.parse_args()

    show_progress = not args.no_progress

    # --- interactive prompts ---
    if args.root is None:
        while True:
            entered = input("Enter path to scan [default: .]: ").strip()
            root = Path(entered or ".").expanduser().resolve()
            if root.exists() and root.is_dir():
                break
            print(f" ✗ '{root}' is not a valid directory. Try again.")
    else:
        root = args.root.expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise SystemExit(f"Invalid --root: {root}")

    default_out = root / "_dupe_report.xlsx"
    if args.out is None:
        entered = input(f"Enter output .xlsx path [default: {default_out}]: ").strip()
        if not entered:
            out = default_out
        else:
            p = Path(entered).expanduser().resolve()
            if p.exists() and p.is_dir():
                out = p / "_dupe_report.xlsx"
            else:
                if p.suffix.lower() != ".xlsx":
                    p = p.with_suffix(".xlsx")
                out = p
    else:
        out = args.out.expanduser().resolve()
        if out.suffix.lower() != ".xlsx":
            out = out.with_suffix(".xlsx")

    out.parent.mkdir(parents=True, exist_ok=True)

    # --- backup existing output ---
    if out.exists():
        backup = next_numbered_backup(out)
        print(f"[dupe_reporter] Output exists. Creating backup: {backup.name}")
        out.rename(backup)

    # --- scan files ---
    exts = [e.strip() for e in args.ext.split(",")] if args.ext.strip() else []
    print(f"Scanning: {root}")
    files = list(iter_files(root, exts))
    print(f"Found {len(files)} files.")

    by_size = defaultdict(list)
    for p in files:
        try:
            by_size[p.stat().st_size].append(p)
        except OSError:
            continue

    # --- hash duplicates with progress ---
    size_groups = [paths for paths in by_size.values() if len(paths) > 1]
    total_to_hash = sum(len(paths) for paths in size_groups)
    print(f"Computing hashes for {total_to_hash} candidate files…")

    pbar = tqdm(total=total_to_hash, unit="file", desc="Hashing") if show_progress else None
    hash_groups = defaultdict(list)

    for paths in size_groups:
        for p in paths:
            try:
                h = hash_file(p, args.algo)
                hash_groups[h].append(p)
            except Exception as e:
                print(f"[WARN] Cannot hash {p}: {e}")
            finally:
                if pbar:
                    pbar.update(1)
    if pbar:
        pbar.close()

    # --- build spreadsheet ---
    loose_map = defaultdict(list)
    if args.loose_name_flag:
        for p in files:
            key = (p.stat().st_size, normalize_basename_for_loose_flag(p.stem))
            loose_map[key].append(p)

    wb = Workbook()
    ws_files = wb.active
    ws_files.title = "Files"
    ws_files.append([
        "group_hash","group_size","duplicate_rank","algo",
        "file_name","extension",
        "absolute_path","relative_path","parent_dir",
        "size_bytes","mtime_iso","ctime_iso",
        "action","new_name","new_parent","notes",
        "loose_match_key","loose_group_size"
    ])

    hash_to_keep = {
        h: pick_keep_candidate(ps) for h, ps in hash_groups.items() if len(ps) >= 2
    }

    total_rows = 0
    for p in sorted(files, key=lambda q: str(q).lower()):
        st = p.stat()
        rel = p.relative_to(root) if is_rel_to(p, root) else Path(os.path.relpath(p, root))
        ext = p.suffix.lower().lstrip(".")

        group_hash = ""
        group_size = ""
        dup_rank = ""
        if st.st_size in by_size and len(by_size[st.st_size]) > 1:
            hh = hash_file(p, args.algo)
            members = hash_groups.get(hh, [])
            if len(members) >= 2:
                group_hash = hh
                group_size = len(members)
                dup_rank = 1 if p == hash_to_keep[hh] else 2

        loose_key = ""
        loose_ct = ""
        if args.loose_name_flag:
            key = (st.st_size, normalize_basename_for_loose_flag(p.stem))
            arr = loose_map.get(key, [])
            if len(arr) > 1:
                loose_key = f"{key[0]}|{key[1]}"
                loose_ct = len(arr)

        ws_files.append([
            group_hash, group_size, dup_rank, args.algo if group_hash else "",
            p.name, ext,
            str(p), str(rel), str(p.parent),
            st.st_size, human_dt(st.st_mtime), human_dt(st.st_ctime),
            "", "", "", "",
            loose_key, loose_ct
        ])
        total_rows += 1

    autosize(ws_files)

    # --- write Groups sheet ---
    ws_groups = wb.create_sheet("Groups")
    ws_groups.append(["group_hash","group_size","algo","example_file","all_members"])

    for h, members in sorted(hash_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(members) < 2:
            continue
        members_sorted = sorted(members, key=lambda x: str(x).lower())
        ws_groups.append([
            h, len(members), args.algo,
            str(members_sorted[0]),
            "; ".join(str(m) for m in members_sorted),
        ])

    autosize(ws_groups)

    wb.save(out)
    print(f"Report written: {out}")
    print(f"Files listed: {total_rows}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_sync_pending.py. Not maintained; may reference paths or services that no longer exist.
"""Sync the pending disambiguation-rename + Keywords-refresh changes (key
tags added, difficulty keyword removed, collision suffixes rebuilt) from
full_results.json to the real library.

Locates each file's *current* actual name via apply_undo_log.csv (which
records what every original file was already renamed to during the first
full apply pass), not via the stale original _path. Renames to the new
_proposed_name only if it changed, and always rewrites metadata (Keywords
changed for nearly everything since the difficulty keyword was dropped).

Same safety model as smi_apply.py: write to temp, verify page count, atomic
swap, then rename.
"""
import argparse
import csv
import json
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from smi_full_run import LIBRARY, OUT_JSON, RUN_DIR

UNDO_LOG = RUN_DIR / "apply_undo_log.csv"


def build_current_name_map() -> dict[tuple[str, str], str]:
    m = {}
    with open(UNDO_LOG, newline="") as fh:
        for row in csv.DictReader(fh):
            m[(row["folder"], row["old_filename"])] = row["new_filename"]
    return m


def sync_one(folder: Path, cur_name: str, new_name: str, fs: dict) -> str:
    cur_path = folder / cur_name
    new_path = folder / new_name
    if not cur_path.exists():
        if new_path.exists():
            cur_path = new_path  # already moved by an earlier (partial) sync run
        else:
            return "missing"

    tmp = folder / f".sync_tmp_{cur_name}"
    reader = PdfReader(str(cur_path))
    if reader.is_encrypted:
        reader.decrypt("")
    n_before = len(reader.pages)
    writer = PdfWriter()
    writer.append(reader)
    writer.add_metadata({
        "/Title": fs["Title"], "/Author": fs["Author"],
        "/Subject": fs["Subject"], "/Keywords": fs["Keywords"],
    })
    with open(tmp, "wb") as fh:
        writer.write(fh)
    check = PdfReader(str(tmp))
    if len(check.pages) != n_before:
        tmp.unlink(missing_ok=True)
        return "failed"
    tmp.replace(cur_path)
    if new_path != cur_path:
        if new_path.exists():
            # target occupied (ordering/cycle conflict in the disambiguation
            # logic) -- don't block or risk touching the wrong file; land on
            # a clearly-flagged fallback name for manual review instead.
            n = 1
            fallback = new_path
            while fallback.exists():
                fallback = new_path.parent / f"{new_path.stem}_{n}{new_path.suffix}"
                n += 1
            cur_path.rename(fallback)
            return f"escaped:{fallback.name}"
        cur_path.rename(new_path)
    return "ok"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    data = json.loads(OUT_JSON.read_text())
    name_map = build_current_name_map()

    todo = []
    for cid, r in sorted(data.items()):
        if "error" in r or cid == "f01061":  # Bright Eyes already fixed manually
            continue
        folder_rel = str(Path(r["_path"]).parent)
        orig_name = Path(r["_path"]).name
        cur_name = name_map.get((folder_rel, orig_name), orig_name)
        todo.append((cid, folder_rel, cur_name, r["_proposed_name"], r["_forscore"]))

    if args.limit:
        todo = todo[:args.limit]

    if not args.execute:
        renames = sum(1 for _, _, cur, new, _ in todo if cur != new)
        missing = sum(1 for _, folder_rel, cur, _, _ in todo
                      if not (LIBRARY / folder_rel / cur).exists())
        print(f"DRY RUN — {len(todo)} entries in scope, {renames} need a rename, "
              f"all get a Keywords rewrite.")
        if missing:
            print(f"WARNING: {missing} entries' current file could not be located.")
        return

    ok = missing = failed = 0
    escaped = []
    for i, (cid, folder_rel, cur_name, new_name, fs) in enumerate(todo, 1):
        folder = LIBRARY / folder_rel
        status = sync_one(folder, cur_name, new_name, fs)
        if status == "ok":
            ok += 1
        elif status == "missing":
            missing += 1
            print(f"MISSING: {folder_rel}/{cur_name}")
        elif status.startswith("escaped:"):
            escaped_name = status.split(":", 1)[1]
            escaped.append((folder_rel, new_name, escaped_name))
            print(f"ESCAPED (needs manual review): {folder_rel}/{escaped_name} "
                  f"(intended: {new_name})")
        else:
            failed += 1
            print(f"FAILED: {folder_rel}/{cur_name}")
        if i % 300 == 0:
            print(f"  ...{i}/{len(todo)} (ok={ok} missing={missing} failed={failed} escaped={len(escaped)})")

    print(f"\nDone: ok={ok} missing={missing} failed={failed} escaped={len(escaped)}")
    if escaped:
        review_path = RUN_DIR / "needs_manual_rename.csv"
        with open(review_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["folder", "intended_name", "actual_name_on_disk"])
            w.writerows(escaped)
        print(f"Manual-review list written to {review_path}")


if __name__ == "__main__":
    main()

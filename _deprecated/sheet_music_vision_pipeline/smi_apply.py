#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_apply.py. Not maintained; may reference paths or services that no longer exist.
"""Phase 2: write PDF Info-dict metadata (Title/Author/Subject/Keywords) and
rename files in place, based on full_run/full_results.json.

Safety:
  - Metadata is written to a temp file next to the original, verified (page
    count must match), then atomically swapped in with os.replace — the
    original is never left half-written.
  - Rename to the proposed filename happens only after the metadata swap
    succeeds.
  - An undo log (CSV) records, per file, the folder, old/new filename, and
    the PDF's *previous* Info-dict values (read fresh at apply time) so a
    revert script can restore both the filename and prior metadata.
  - Default mode is --dry-run: resolves every path against the live
    filesystem and reports what would happen, with zero writes. Use
    --execute to actually modify files. --limit N caps how many files are
    touched, for a small real-file test before a full run.
  - Skips the 5 error entries (no analysis data) automatically.

No XMP mirror: pypdf has no practical write API for hand-rolled XMP/RDF, and
forScore's "Fetch" reads the Info dict fields directly, so Info dict alone is
sufficient here.
"""
import argparse
import csv
import datetime
import json
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from smi_full_run import LIBRARY, OUT_JSON, RUN_DIR

UNDO_LOG = RUN_DIR / "apply_undo_log.csv"


def load_entries(skip_low_confidence: bool, only_paths: set[str] | None = None) -> list[dict]:
    data = json.loads(OUT_JSON.read_text())
    entries = []
    for cid, r in sorted(data.items()):
        if "error" in r:
            continue
        if skip_low_confidence and r.get("confidence", 1.0) < 0.7:
            continue
        if only_paths is not None and r["_path"] not in only_paths:
            continue
        entries.append(r)
    return entries


def apply_one(r: dict) -> tuple[str, dict | None]:
    """Returns (status, undo_row). status in {'ok', 'missing', 'failed'}."""
    src = LIBRARY / r["_path"]
    if not src.exists():
        # already renamed by an earlier (partial/retried) run -- pick up from there
        already_renamed = src.parent / r["_proposed_name"]
        if already_renamed.exists():
            src = already_renamed
        else:
            return "missing", None

    folder = src.parent
    new_name = r["_proposed_name"]
    dest = folder / new_name
    tmp = folder / f".apply_tmp_{src.name}"

    fs = r["_forscore"]
    try:
        reader = PdfReader(str(src))
        if reader.is_encrypted:
            reader.decrypt("")
        n_before = len(reader.pages)
        old_meta = reader.metadata or {}
        old_title = old_meta.get("/Title", "")
        old_author = old_meta.get("/Author", "")
        old_subject = old_meta.get("/Subject", "")
        old_keywords = old_meta.get("/Keywords", "")

        writer = PdfWriter()
        writer.append(reader)
        writer.add_metadata({
            "/Title": fs["Title"],
            "/Author": fs["Author"],
            "/Subject": fs["Subject"],
            "/Keywords": fs["Keywords"],
        })
        with open(tmp, "wb") as fh:
            writer.write(fh)

        # verify before committing
        check = PdfReader(str(tmp))
        if len(check.pages) != n_before:
            tmp.unlink(missing_ok=True)
            return "failed", None

        tmp.replace(src)  # atomic swap on same filesystem

        final_path = src
        if dest != src:
            if dest.exists():
                return "failed", None  # should not happen; names are pre-deduped
            src.rename(dest)
            final_path = dest

        undo_row = {
            "folder": str(folder.relative_to(LIBRARY)),
            "old_filename": Path(r["_path"]).name,
            "new_filename": final_path.name,
            "old_title": old_title,
            "old_author": old_author,
            "old_subject": old_subject,
            "old_keywords": old_keywords,
        }
        return "ok", undo_row
    except Exception as e:
        tmp.unlink(missing_ok=True)
        print(f"    ERROR on {r['_path']}: {type(e).__name__}: {e}", file=sys.stderr)
        return "failed", None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="actually write/rename (default: dry run)")
    ap.add_argument("--limit", type=int, default=None, help="cap number of files processed")
    ap.add_argument("--skip-low-confidence", action="store_true",
                     help="skip entries with confidence < 0.7")
    ap.add_argument("--paths-file", type=str, default=None,
                     help="JSON file with a list of _path values to restrict processing to")
    args = ap.parse_args()

    only_paths = None
    if args.paths_file:
        only_paths = set(json.loads(Path(args.paths_file).read_text()))

    entries = load_entries(args.skip_low_confidence, only_paths)
    if args.limit:
        entries = entries[:args.limit]

    if not args.execute:
        missing = [r["_path"] for r in entries if not (LIBRARY / r["_path"]).exists()]
        print(f"DRY RUN — {len(entries)} entries in scope, 0 files will be modified.")
        if missing:
            print(f"\n{len(missing)} entries point to files that no longer exist at the recorded path:")
            for p in missing:
                print(f"  - {p}")
        else:
            print("All recorded source paths exist on disk.")
        renamed = sum(1 for r in entries if r["_proposed_name"] != Path(r["_path"]).name)
        print(f"{renamed} files would be renamed; {len(entries) - renamed} keep their current name.")
        return

    write_header = not UNDO_LOG.exists()
    ok = missing = failed = 0
    with open(UNDO_LOG, "a", newline="") as fh:
        fieldnames = ["timestamp", "folder", "old_filename", "new_filename",
                      "old_title", "old_author", "old_subject", "old_keywords"]
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        for i, r in enumerate(entries, 1):
            status, undo_row = apply_one(r)
            if status == "ok":
                ok += 1
                undo_row["timestamp"] = ts
                writer.writerow(undo_row)
                fh.flush()
            elif status == "missing":
                missing += 1
            else:
                failed += 1
            if i % 200 == 0:
                print(f"  ...{i}/{len(entries)} processed (ok={ok} missing={missing} failed={failed})")

    print(f"\nDone: ok={ok} missing={missing} failed={failed}")
    print(f"Undo log: {UNDO_LOG}")


if __name__ == "__main__":
    main()

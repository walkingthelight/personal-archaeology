#!/usr/bin/env python3
"""
refresh_dayone_export.py

Promotes a freshly downloaded Day One "Export All" zip to the canonical
Raw_Source_Data/DayOne/ export, replacing the previous one -- automating the
verification done by hand on 2026-09-11 (confirming a new export is a clean
superset of the old one before retiring it).

Downstream scripts (match_cards_to_dayone.py, match_vague_cards_to_dayone.py)
never hardcode a dated folder name -- they read Raw_Source_Data/DayOne/
CURRENT_EXPORT.txt at runtime. So a routine refresh needs no script edits:
just run this, review the report, and re-run with --apply.

What it does:
  1. Reads CURRENT_EXPORT.txt to find the outgoing export folder.
  2. Opens the new zip and, per per-journal JSON file, diffs uuid sets
     against the outgoing export: added / removed / (for uuids in both)
     changed, where "changed" is real content difference -- list/dict key
     order is normalized first, since Day One's own exporter doesn't
     serialize deterministically run to run (confirmed 2026-09-11: two
     exports taken 2 minutes apart differed only in array/key order).
  3. Prints a report. Journals present in only one side, and any removed
     or changed uuids, are called out -- that's not the normal "just add
     new entries" case and is worth a look before proceeding.
  4. Dry-run by default. With --apply (and no unreviewed removed/changed
     entries, or --force to proceed anyway): moves the outgoing dated
     folder + its zip into _Superseded_Exports_For_Deletion/, copies the
     new zip in as "<date>_DayOne Export.zip", extracts just its top-level
     *.json files (no photos/audios/videos -- those stay in the zip; nothing
     downstream reads them) to "<date>_DayOne Export/", and repoints
     CURRENT_EXPORT.txt.

Usage:
    python3 refresh_dayone_export.py /path/to/new_export.zip
    python3 refresh_dayone_export.py /path/to/new_export.zip --apply
    python3 refresh_dayone_export.py /path/to/new_export.zip --apply --date 12-25-2026
    python3 refresh_dayone_export.py /path/to/new_export.zip --apply --force

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DAYONE_DIR = paths.RAW_SOURCE_DATA / "DayOne"
CURRENT_EXPORT_PATH = DAYONE_DIR / "CURRENT_EXPORT.txt"
SUPERSEDED_DIR = DAYONE_DIR / "_Superseded_Exports_For_Deletion"


def normalize(o):
    """Recursively sort dict keys and list elements so two JSON values that
    differ only in serialization order compare equal."""
    if isinstance(o, dict):
        return {k: normalize(v) for k, v in sorted(o.items())}
    if isinstance(o, list):
        return sorted((normalize(x) for x in o), key=lambda x: json.dumps(x, sort_keys=True))
    return o


def load_journal_entries(zf, name):
    return json.loads(zf.read(name)).get("entries", [])


def diff_journal(old_entries, new_entries):
    old_by_uuid = {e["uuid"]: e for e in old_entries}
    new_by_uuid = {e["uuid"]: e for e in new_entries}
    old_uuids, new_uuids = set(old_by_uuid), set(new_by_uuid)
    added = new_uuids - old_uuids
    removed = old_uuids - new_uuids
    changed = [
        u for u in (old_uuids & new_uuids)
        if normalize(old_by_uuid[u]) != normalize(new_by_uuid[u])
    ]
    return {
        "old_count": len(old_entries), "new_count": len(new_entries),
        "added": len(added), "removed": len(removed), "changed": len(changed),
        "removed_uuids": sorted(removed), "changed_uuids": sorted(changed),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("new_zip", type=Path, help="Path to the freshly downloaded Day One export zip")
    ap.add_argument("--apply", action="store_true", help="Actually promote (default: dry-run report only)")
    ap.add_argument("--date", help="Override the export date label (default: today, MM-DD-YYYY)")
    ap.add_argument("--force", action="store_true", help="Proceed with --apply even if removed/changed entries were found")
    args = ap.parse_args()

    if not args.new_zip.is_file():
        sys.exit(f"Not a file: {args.new_zip}")
    if not CURRENT_EXPORT_PATH.is_file():
        sys.exit(f"Missing {CURRENT_EXPORT_PATH} -- can't find the outgoing export to diff against.")

    old_folder_name = CURRENT_EXPORT_PATH.read_text().strip()
    old_folder = DAYONE_DIR / old_folder_name
    if not old_folder.is_dir():
        sys.exit(f"CURRENT_EXPORT.txt points at {old_folder}, which doesn't exist.")

    print(f"Outgoing export: {old_folder_name}")
    print(f"New export zip:  {args.new_zip.name}\n")

    new_zf = zipfile.ZipFile(args.new_zip)
    new_json_names = sorted(n for n in new_zf.namelist() if n.endswith(".json") and "/" not in n)
    old_json_names = sorted(p.name for p in old_folder.glob("*.json"))

    only_new = sorted(set(new_json_names) - set(old_json_names))
    only_old = sorted(set(old_json_names) - set(new_json_names))
    if only_new:
        print(f"Journals only in the NEW export (new journal created?): {only_new}")
    if only_old:
        print(f"Journals only in the OLD export (renamed or deleted?): {only_old}")

    total_removed = 0
    total_changed = 0
    reports = {}
    for name in sorted(set(new_json_names) & set(old_json_names)):
        old_entries = json.loads((old_folder / name).read_text()).get("entries", [])
        new_entries = load_journal_entries(new_zf, name)
        d = diff_journal(old_entries, new_entries)
        reports[name] = d
        total_removed += d["removed"]
        total_changed += d["changed"]
        flag = " <-- REVIEW" if d["removed"] or d["changed"] else ""
        print(f"  {name}: {d['old_count']} -> {d['new_count']}  (+{d['added']} / -{d['removed']} / ~{d['changed']}){flag}")

    print()
    if total_removed or total_changed:
        print(f"WARNING: {total_removed} entries removed, {total_changed} entries changed since the outgoing export.")
        print("Day One exports are normally pure-additive -- this is worth a manual look before promoting.")
        for name, d in reports.items():
            if d["removed_uuids"]:
                print(f"  {name} removed: {d['removed_uuids']}")
            if d["changed_uuids"]:
                print(f"  {name} changed: {d['changed_uuids']}")
    else:
        print("Clean: every uuid in the outgoing export is present and unchanged in the new export.")

    if not args.apply:
        print("\nDry run only -- re-run with --apply to promote.")
        return

    if (total_removed or total_changed) and not args.force:
        sys.exit("\nRefusing to --apply: removed/changed entries found. Re-run with --force to proceed anyway.")

    date_label = args.date or date.today().strftime("%m-%d-%Y")
    new_folder_name = f"{date_label}_DayOne Export"
    new_folder = DAYONE_DIR / new_folder_name
    new_zip_dest = DAYONE_DIR / f"{date_label}_DayOne Export.zip"
    if new_folder.exists() or new_zip_dest.exists():
        sys.exit(f"\n{new_folder_name} (or its .zip) already exists -- pass --date to disambiguate.")

    SUPERSEDED_DIR.mkdir(exist_ok=True)
    print(f"\nRetiring {old_folder_name} (+ its .zip, if present) to {SUPERSEDED_DIR.name}/")
    shutil.move(str(old_folder), str(SUPERSEDED_DIR / old_folder_name))
    for old_zip in DAYONE_DIR.glob("*.zip"):
        shutil.move(str(old_zip), str(SUPERSEDED_DIR / old_zip.name))

    print(f"Copying new zip in as {new_zip_dest.name}")
    shutil.copy2(args.new_zip, new_zip_dest)

    print(f"Extracting {len(new_json_names)} journal JSON files to {new_folder_name}/")
    new_folder.mkdir()
    for name in new_json_names:
        (new_folder / name).write_bytes(new_zf.read(name))

    CURRENT_EXPORT_PATH.write_text(new_folder_name + "\n")
    print(f"CURRENT_EXPORT.txt now points at {new_folder_name}")

    print("\n--- Paste into Project Log.md ---")
    print(f"New Day One export promoted ({old_folder_name} -> {new_folder_name}). "
          f"Per-journal counts: " +
          ", ".join(f"{n}: {r['old_count']}->{r['new_count']} (+{r['added']})" for n, r in reports.items()) +
          f". Old export staged in {SUPERSEDED_DIR.name}/ pending delete confirmation."
    )


if __name__ == "__main__":
    main()

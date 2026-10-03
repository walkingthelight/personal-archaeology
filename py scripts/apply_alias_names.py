"""
Cross-references two sender names Carlos has identified as the same real person
(e.g. Facebook display-name changes over time: "Mack Rob" vs "Rob B Mac") without
rewriting historical per-message accuracy — Creator/By-line and thread_title/
participants stay exactly as Facebook recorded them at the time. Instead:
  - adds the OTHER name to XMP-dc:Subject / IPTC:Keywords, so either name is
    discoverable,
  - patches the embedded JSON with an "also_known_as" note,
  - appends a short human-readable clause to the Description/Caption text.

Scans every file under Messenger Media/ for sender == name_a or sender == name_b
(wherever it currently lives, regardless of folder), so this is safe to run after
files have already been physically reorganized.

Usage:
    python3 apply_alias_names.py "Mack Rob" "Rob B Mac" --dry-run
    python3 apply_alias_names.py "Mack Rob" "Rob B Mac" --run

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: programs: exiftool
"""
import argparse
import json
import os
import re
import subprocess
from datetime import datetime

import extract_messenger_media as emm

MESSENGER_ROOT = emm.DEST_ROOT


def extract_blob(desc):
    if not desc:
        return None
    m = re.search(r"Source data \(JSON\): (\{.*\})\s*$", desc, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(1)), m
    except json.JSONDecodeError:
        return None


def scan_all():
    out = subprocess.run(
        ["exiftool", "-r", "-j", "-XMP-dc:Description", "-XMP-dc:Subject", MESSENGER_ROOT],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name_a")
    ap.add_argument("name_b")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    dry_run = not args.run

    print("Scanning all extracted files...")
    entries = scan_all()
    targets = []
    for e in entries:
        parsed = extract_blob(e.get("Description"))
        if parsed is None:
            continue
        blob, m = parsed
        if blob.get("sender") in (args.name_a, args.name_b):
            targets.append((e["SourceFile"], e.get("Description"), blob, as_list(e.get("Subject"))))

    print(f"Files with sender in {{'{args.name_a}', '{args.name_b}'}}: {len(targets)}")

    if dry_run:
        print("\nDRY RUN — no changes made. Pass --run to execute.")
        for path, desc, blob, subj in targets[:5]:
            other = args.name_b if blob["sender"] == args.name_a else args.name_a
            print(f"  {path}  (sender={blob['sender']!r}, will add alias {other!r} to keywords + JSON)")
        return

    batch = emm.ExifToolBatch()
    updated = 0
    errors = []
    today = datetime.now().strftime("%Y-%m-%d")

    for path, desc, blob, subj in targets:
        other = args.name_b if blob["sender"] == args.name_a else args.name_a

        # patch JSON blob
        blob["also_known_as"] = {
            "names": sorted({args.name_a, args.name_b}),
            "note": "Carlos identified these as Facebook display names used by the same person at different times.",
            "noted_on": today,
        }
        new_json = json.dumps(blob, ensure_ascii=False)

        # rebuild human prose with a short clause, then the patched JSON
        m = re.search(r"^(.*?)\s*Source data \(JSON\): \{.*\}\s*$", desc, re.DOTALL)
        human = m.group(1).strip() if m else desc.strip()
        if f"also known as" not in human.lower():
            human = f'{human} (This person also appears in this archive as "{other}".)'
        full_desc = emm.flatten(f"{human}\n\nSource data (JSON): {new_json}")

        keywords = list(dict.fromkeys(subj + [args.name_a, args.name_b]))
        keywords = [emm.flatten(k) for k in keywords if k]

        ext = os.path.splitext(path)[1].lower()
        sender_flat = emm.flatten(blob["sender"])
        date_xmp = datetime.fromtimestamp(blob["timestamp_unix"]).strftime("%Y:%m:%d %H:%M:%S")
        source_tag = emm.flatten(
            f'{emm.EXPORT_LABEL} — thread_path: {blob["thread_path"]} — original filename: {blob["original_filename"]}'
        )

        write_args = [
            "-overwrite_original",
            "-codedcharacterset=utf8",
            f"-XMP-dc:Creator={sender_flat}",
            f"-XMP-dc:Description={full_desc}",
            f"-XMP-dc:Date={date_xmp}",
            f"-XMP-dc:Source={source_tag}",
        ]
        for kw in keywords:
            write_args.append(f"-XMP-dc:Subject={kw}")
        if ext in (".jpg", ".jpeg"):
            date8 = datetime.fromtimestamp(blob["timestamp_unix"]).strftime("%Y:%m:%d")
            time6 = datetime.fromtimestamp(blob["timestamp_unix"]).strftime("%H:%M:%S")
            write_args += [
                f"-IPTC:By-line={sender_flat}",
                f"-IPTC:Caption-Abstract={full_desc[:2000]}",
                f"-IPTC:DateCreated={date8}",
                f"-IPTC:TimeCreated={time6}",
                f"-IPTC:Source={source_tag[:64]}",
            ]
            for kw in keywords:
                write_args.append(f"-IPTC:Keywords={kw}")
        write_args.append(path)

        try:
            out = batch.execute(write_args)
            if "error" in out.lower() and "warning" not in out.lower():
                errors.append({"path": path, "error": out.strip()})
            else:
                updated += 1
        except Exception as e:
            errors.append({"path": path, "error": str(e)})

    batch.close()
    print(f"\nUpdated: {updated}  Errors: {len(errors)}")
    for e in errors:
        print("  ERROR:", e)


if __name__ == "__main__":
    main()

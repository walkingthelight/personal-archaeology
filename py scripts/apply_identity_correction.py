"""
Corrects a misattributed identity (e.g. Facebook's "Facebook user" placeholder
for a deleted account, later manually identified by Carlos as a real person)
in the embedded XMP/IPTC of files already moved into their corrected sender
folder under Extracted Media/Messenger Media/.

Re-parses each file's existing embedded JSON metadata (written by
extract_messenger_media.py or dedup_extracted_media_sender.py), substitutes
the old name for the new one in the identity fields only (sender, thread_title,
participants — never thread_path, timestamps, content, or original_filename,
which are immutable export facts), records a correction note for provenance,
and re-embeds using the same description format as the original scripts.

Usage:
    python3 apply_identity_correction.py "<folder>" "Facebook user" "Richard Gilley" --dry-run
    python3 apply_identity_correction.py "<folder>" "Facebook user" "Richard Gilley" --run

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: programs: exiftool
"""
import argparse
import glob
import json
import os
import re
import subprocess
from datetime import datetime

import extract_messenger_media as emm
import dedup_extracted_media_sender as ddp


def read_current_description(path):
    out = subprocess.run(
        ["exiftool", "-j", "-XMP-dc:Description", path], capture_output=True, text=True, check=True
    )
    data = json.loads(out.stdout)
    return data[0].get("Description", "")


def parse_json_blob(description):
    m = re.search(r"Source data \(JSON\): (\{.*\})\s*$", description, re.DOTALL)
    if not m:
        return None
    return json.loads(m.group(1))


def inject_note(full_desc, note):
    """emm.build_description / ddp.build_merged_description have a fixed JSON schema
    with no room for our correction note, so patch it into the already-built blob."""
    m = re.search(r"Source data \(JSON\): (\{.*\})\s*$", full_desc, re.DOTALL)
    blob = json.loads(m.group(1))
    blob["identity_correction"] = note
    new_json = json.dumps(blob, ensure_ascii=False)
    return full_desc[: m.start(1)] + new_json


def write_tags(batch, path, ext, sender, timestamp, source_tag, keywords, full_desc):
    full_desc = emm.flatten(full_desc)
    sender_flat = emm.flatten(sender)
    source_tag = emm.flatten(source_tag)
    date_xmp = datetime.fromtimestamp(timestamp).strftime("%Y:%m:%d %H:%M:%S")
    args = [
        "-overwrite_original",
        "-codedcharacterset=utf8",
        f"-XMP-dc:Creator={sender_flat}",
        f"-XMP-dc:Description={full_desc}",
        f"-XMP-dc:Date={date_xmp}",
        f"-XMP-dc:Source={source_tag}",
    ]
    for kw in keywords:
        args.append(f"-XMP-dc:Subject={kw}")
    if ext in (".jpg", ".jpeg"):
        date8 = datetime.fromtimestamp(timestamp).strftime("%Y:%m:%d")
        time6 = datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")
        args += [
            f"-IPTC:By-line={sender_flat}",
            f"-IPTC:Caption-Abstract={full_desc[:2000]}",
            f"-IPTC:DateCreated={date8}",
            f"-IPTC:TimeCreated={time6}",
            f"-IPTC:Source={source_tag[:64]}",
        ]
        for kw in keywords:
            args.append(f"-IPTC:Keywords={kw}")
    args.append(path)
    return batch.execute(args)


def substitute_identity(obj, old_name, new_name):
    """Recursively replace old_name with new_name only on values of identity-shaped keys."""
    identity_keys = {"sender", "thread_title", "participants", "actor"}
    if isinstance(obj, dict):
        return {
            k: (
                new_name
                if k in identity_keys and obj[k] == old_name
                else [new_name if v == old_name else v for v in obj[k]]
                if k in identity_keys and isinstance(obj[k], list)
                else substitute_identity(v, old_name, new_name)
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [substitute_identity(v, old_name, new_name) for v in obj]
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="folder of already-moved/renamed files to correct")
    ap.add_argument("old_name", help="the incorrect identity currently embedded, e.g. 'Facebook user'")
    ap.add_argument("new_name", help="the corrected identity, e.g. 'Richard Gilley'")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    dry_run = not args.run

    files = sorted(
        f for f in glob.glob(os.path.join(args.folder, "*")) if os.path.isfile(f) and not f.endswith(".DS_Store")
    )
    print(f"{len(files)} files in {args.folder}")

    batch = None if dry_run else emm.ExifToolBatch()
    updated = 0
    errors = []

    for path in files:
        try:
            desc = read_current_description(path)
            blob = parse_json_blob(desc)
            if blob is None:
                errors.append({"path": path, "error": "no embedded JSON blob found"})
                continue

            corrected = substitute_identity(blob, args.old_name, args.new_name)
            corrected["identity_correction"] = {
                "corrected_from": args.old_name,
                "corrected_to": args.new_name,
                "corrected_on": datetime.now().strftime("%Y-%m-%d"),
                "note": "Facebook's export used a generic placeholder for a deleted account; "
                "Carlos manually identified the real person from message content.",
            }

            is_merged = "instances" in corrected
            ext = os.path.splitext(path)[1].lower()

            if is_merged:
                recs = []
                for inst in corrected["instances"]:
                    recs.append(
                        {
                            "sender": args.new_name,
                            "media_type": "photo" if ext in (".jpg", ".jpeg", ".png", ".gif") else "video",
                            "thread_title": inst["thread_title"],
                            "participants": inst["participants"],
                            "thread_path": inst["thread_path"],
                            "timestamp": inst["timestamp_unix"],
                            "content": inst["content"],
                            "reactions": inst["reactions"],
                            "original_filename": inst["original_filename"],
                        }
                    )
                recs.sort(key=lambda r: r["timestamp"])
                human, full_desc, keywords = ddp.build_merged_description(recs)
                full_desc = inject_note(full_desc, corrected["identity_correction"])
                if dry_run:
                    print(f"  [merged, {len(recs)} instances] {path}\n    -> {human[:150]}...")
                    continue
                thread_paths = [r["thread_path"] for r in recs]
                source_tag = (
                    f"{emm.EXPORT_LABEL} — identical content sent in {len(thread_paths)} threads "
                    f"(see embedded JSON for full list; first: {thread_paths[0]})"
                )
                embed_out = write_tags(batch, path, ext, args.new_name, recs[0]["timestamp"], source_tag, keywords, full_desc)
            else:
                rec = {
                    "sender": args.new_name,
                    "media_type": "photo" if ext in (".jpg", ".jpeg", ".png", ".gif") else "video",
                    "ext": ext,
                    "thread_title": corrected["thread_title"],
                    "participants": corrected["participants"],
                    "thread_path": corrected["thread_path"],
                    "thread_type": corrected.get("thread_type"),
                    "message_type": corrected.get("message_type"),
                    "is_unsent": corrected.get("is_unsent", False),
                    "timestamp": corrected["timestamp_unix"],
                    "content": corrected["content"],
                    "reactions": corrected["reactions"],
                    "original_filename": corrected["original_filename"],
                }
                human, full_desc = emm.build_description(rec)
                full_desc = inject_note(full_desc, corrected["identity_correction"])
                if dry_run:
                    print(f"  {path}\n    -> {human[:150]}...")
                    continue
                keywords = [emm.flatten(k) for k in dict.fromkeys([rec["thread_title"]] + rec["participants"]) if k]
                source_tag = f'{emm.EXPORT_LABEL} — thread_path: {rec["thread_path"]} — original filename: {rec["original_filename"]}'
                embed_out = write_tags(batch, path, ext, args.new_name, rec["timestamp"], source_tag, keywords, full_desc)

            if "error" in embed_out.lower() and "warning" not in embed_out.lower():
                errors.append({"path": path, "error": embed_out.strip()})
            else:
                updated += 1
        except Exception as e:
            errors.append({"path": path, "error": str(e)})

    if batch:
        batch.close()

    if not dry_run:
        print(f"\nUpdated: {updated}  Errors: {len(errors)}")
    for e in errors:
        print("  ERROR:", e)


if __name__ == "__main__":
    main()

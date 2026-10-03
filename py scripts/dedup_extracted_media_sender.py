"""
Content-dedup for one sender's folder under Extracted Media/Messenger Media/.

Hashes each file's PRISTINE Facebook-archive original (not the extracted copy,
which already carries unique per-instance XMP/IPTC and so won't hash-match its
duplicates anymore). For each group of identical-content sends, keeps the
earliest-sent copy, rewrites its metadata to describe every conversation that
same image/video was sent in (so no provenance is lost), and moves the other
copies to Trash.

Usage:
    python3 dedup_extracted_media_sender.py "Carlos Deleon" --dry-run   # default
    python3 dedup_extracted_media_sender.py "Carlos Deleon" --run

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: programs: exiftool, trash
"""
import argparse
import hashlib
import json
import os
import subprocess
from collections import defaultdict
from datetime import datetime

import extract_messenger_media as emm


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dest_path_for(rec):
    sender_dir = emm.sanitize_name(rec["sender"])
    dest_dir = os.path.join(emm.DEST_ROOT, sender_dir)
    dest_name = f"{sender_dir}_{rec['seq']:0{emm.NUM_WIDTH}d}{rec['ext']}"
    return os.path.join(dest_dir, dest_name)


def build_merged_description(recs):
    """recs sorted by timestamp ascending."""
    lines = []
    all_threads = []
    all_participants = []
    instances_json = []
    for r in recs:
        date_str = datetime.fromtimestamp(r["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
        line = f'sent in "{r["thread_title"]}" (with {", ".join(p for p in r["participants"] if p != r["sender"])}) on {date_str}'
        if r["content"]:
            line += f'; accompanying text: "{r["content"]}"'
        if r["reactions"]:
            rx = ", ".join(f'{x["actor"]} reacted {x["reaction"]}' for x in r["reactions"])
            line += f"; reactions: {rx}"
        lines.append(line)
        all_threads.append(r["thread_title"])
        all_participants.extend(r["participants"])
        instances_json.append(
            {
                "thread_title": r["thread_title"],
                "thread_path": r["thread_path"],
                "participants": r["participants"],
                "timestamp_unix": r["timestamp"],
                "content": r["content"],
                "reactions": r["reactions"],
                "original_filename": r["original_filename"],
            }
        )

    human = (
        f'Facebook Messenger {recs[0]["media_type"]} sent by {recs[0]["sender"]}. '
        f"Identical content sent in {len(recs)} separate conversations: " + "; ".join(lines) + "."
    )
    json_blob = json.dumps(
        {"duplicate_send_count": len(recs), "instances": instances_json}, ensure_ascii=False
    )
    full = f"{human}\n\nSource data (JSON): {json_blob}"
    keywords = [emm.flatten(k) for k in dict.fromkeys(all_threads + all_participants) if k]
    return emm.flatten(human), emm.flatten(full), keywords


def embed_merged_metadata(batch, dest_path, ext, sender, earliest_ts, thread_paths, keywords, full_desc):
    source_tag = emm.flatten(
        f"{emm.EXPORT_LABEL} — identical content sent in {len(thread_paths)} threads "
        f"(see embedded JSON for full list; first: {thread_paths[0]})"
    )
    sender_flat = emm.flatten(sender)
    date_xmp = datetime.fromtimestamp(earliest_ts).strftime("%Y:%m:%d %H:%M:%S")

    args = [
        "-overwrite_original",
        "-codedcharacterset=utf8",
        f"-XMP-dc:Creator={sender_flat}",
        f"-XMP-dc:Description={full_desc}",
        f"-XMP-dc:Date={date_xmp}",
        f"-XMP-dc:Source={source_tag}",
    ]
    # repeated plain "=" (not "+=") replaces a pre-existing list tag outright in -stay_open
    # batch mode; "+=" on top of an already-embedded single-instance file was found (by test)
    # to append onto the old values instead of the clear+append semantics it has in plain CLI use.
    for kw in keywords:
        args.append(f"-XMP-dc:Subject={kw}")

    if ext in (".jpg", ".jpeg"):
        date8 = datetime.fromtimestamp(earliest_ts).strftime("%Y:%m:%d")
        time6 = datetime.fromtimestamp(earliest_ts).strftime("%H:%M:%S")
        args += [
            f"-IPTC:By-line={sender_flat}",
            f"-IPTC:Caption-Abstract={full_desc[:2000]}",
            f"-IPTC:DateCreated={date8}",
            f"-IPTC:TimeCreated={time6}",
            f"-IPTC:Source={source_tag[:64]}",
        ]
        for kw in keywords:
            args.append(f"-IPTC:Keywords={kw}")

    args.append(dest_path)
    return batch.execute(args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sender", help="exact sender_name (after mojibake fix) to dedup, e.g. 'Carlos Deleon'")
    ap.add_argument("--run", action="store_true", help="actually rewrite metadata and trash duplicates")
    args = ap.parse_args()
    dry_run = not args.run

    print("Building manifest...")
    manifest, _ = emm.build_manifest()
    emm.assign_numbers(manifest)
    recs = [r for r in manifest if r["sender"] == args.sender]
    print(f"{args.sender}: {len(recs)} files")

    print("Hashing pristine originals...")
    hash_groups = defaultdict(list)
    for r in recs:
        hash_groups[sha256_file(r["src_path"])].append(r)
    dupe_groups = {h: g for h, g in hash_groups.items() if len(g) > 1}
    print(f"Duplicate groups: {len(dupe_groups)}  (redundant files: {sum(len(g) - 1 for g in dupe_groups.values())})")

    if dry_run:
        print("\nDRY RUN — no changes made. Pass --run to execute.")
        for h, g in list(dupe_groups.items())[:5]:
            g_sorted = sorted(g, key=lambda r: r["timestamp"])
            survivor = g_sorted[0]
            print(f"  KEEP {dest_path_for(survivor)}")
            for r in g_sorted[1:]:
                print(f"    TRASH {dest_path_for(r)}")
        return

    batch = emm.ExifToolBatch()
    trashed = []
    merged = []
    errors = []

    for h, g in dupe_groups.items():
        g_sorted = sorted(g, key=lambda r: r["timestamp"])
        survivor = g_sorted[0]
        survivor_path = dest_path_for(survivor)
        others = g_sorted[1:]
        thread_paths = [r["thread_path"] for r in g_sorted]

        if not os.path.exists(survivor_path):
            errors.append({"error": "survivor missing on disk", "path": survivor_path})
            continue

        human, full_desc, keywords = build_merged_description(g_sorted)
        try:
            out = embed_merged_metadata(
                batch, survivor_path, survivor["ext"], survivor["sender"], survivor["timestamp"], thread_paths, keywords, full_desc
            )
            if "error" in out.lower() and "warning" not in out.lower():
                errors.append({"path": survivor_path, "error": out.strip()})
        except Exception as e:
            errors.append({"path": survivor_path, "error": f"exiftool failed: {e}"})
            continue

        other_paths = [dest_path_for(r) for r in others]
        existing_others = [p for p in other_paths if os.path.exists(p)]
        if existing_others:
            try:
                subprocess.run(["trash"] + existing_others, check=True, capture_output=True)
                trashed.extend(existing_others)
            except subprocess.CalledProcessError as e:
                errors.append({"error": f"trash failed: {e.stderr.decode(errors='replace')}", "paths": existing_others})

        merged.append({"survivor": survivor_path, "trashed": existing_others, "instance_count": len(g_sorted)})

    batch.close()

    report = {
        "run_at": datetime.now().isoformat(),
        "sender": args.sender,
        "duplicate_groups": len(dupe_groups),
        "files_trashed": len(trashed),
        "merged_groups": merged,
        "errors": errors,
    }
    report_path = os.path.join(os.path.dirname(emm.REPORT_PATH), f"dedup_report_{emm.sanitize_name(args.sender)}.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"\nDone. Duplicate groups processed: {len(dupe_groups)}  Files trashed: {len(trashed)}  Errors: {len(errors)}")
    print(f"Report written to {report_path}")


if __name__ == "__main__":
    main()

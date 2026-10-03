"""
Extracts photos/videos referenced in the 2021-12-20 Facebook Messenger export
into Extracted Media/Messenger Media/<sender>/<sender>_NNNNN.ext, embedding as
much of the surrounding message JSON as possible into each file's XMP (all
types) and IPTC (jpg only) metadata.

Source is read-only; nothing in the Facebook Data export is modified or deleted.

Usage:
    python3 extract_messenger_media.py --dry-run [--limit N]   # default, no writes
    python3 extract_messenger_media.py --run                    # actually copy + embed
    python3 extract_messenger_media.py --run --limit 50          # small test batch

Recommended for the full run (long-running):
    caffeinate -is python3 "extract_messenger_media.py" --run

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: programs: exiftool
"""
import argparse
import glob
import json
import os
import subprocess
from datetime import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

SOURCE_ROOT = str(paths.RAW_SOURCE_DATA / "Facebook Data" / "2021.12.20" / "_uncompressed")
INBOX = os.path.join(SOURCE_ROOT, "messages", "inbox")
DEST_ROOT = str(paths.ARCHAEOLOGY / "Extracted Media" / "Messenger Media")
REPORT_PATH = str(paths.ARCHAEOLOGY / "Extracted Media" / "extraction_report.json")

EXPORT_LABEL = "Facebook Messenger Export (downloaded 2021-12-20)"
MEDIA_EXTS = {".jpg": "photo", ".jpeg": "photo", ".png": "photo", ".gif": "photo", ".mp4": "video", ".mov": "video"}
NUM_WIDTH = 5  # zero-padding width; widened from the requested 4 since one sender exceeds 9999 files

EXIFTOOL = "exiftool"


def fix_mojibake(s):
    """Facebook's 2021 export mis-encodes UTF-8 text as Latin-1 (e.g. 'José' -> 'JosÃ©').
    Round-trip through latin1->utf8; if that fails, the string wasn't affected."""
    if not s:
        return s
    try:
        return s.encode("latin1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return s


def sniff_real_ext(path, declared_ext):
    """Facebook's export sometimes mislabels a file's extension (a JPEG served as
    .png has been observed) — exiftool refuses to write metadata into a file whose
    content doesn't match its extension, so correct it from the actual magic bytes."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError:
        return declared_ext
    if head[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return declared_ext


def sanitize_name(name):
    name = (name or "Unknown Sender").strip()
    name = name.replace("/", "-").replace(":", "-")
    name = "".join(c for c in name if c.isprintable())
    name = " ".join(name.split())
    name = name.strip(" .")
    return name[:150] if name else "Unknown Sender"


def load_thread(thread_dir):
    """Returns (title, participants, thread_type, thread_path, all message dicts) merged
    across message_1.json, message_2.json, ... for this thread."""
    json_files = sorted(
        glob.glob(os.path.join(thread_dir, "message_*.json")),
        key=lambda p: int("".join(filter(str.isdigit, os.path.basename(p))) or 0),
    )
    title = None
    participants = []
    thread_type = None
    thread_path = None
    messages = []
    for jf in json_files:
        with open(jf, encoding="utf-8") as f:
            d = json.load(f)
        if title is None:
            title = fix_mojibake(d.get("title", ""))
            participants = [fix_mojibake(p.get("name", "")) for p in d.get("participants", [])]
            thread_type = d.get("thread_type")
            thread_path = d.get("thread_path")
        messages.extend(d.get("messages", []))
    return title, participants, thread_type, thread_path, messages


def build_manifest():
    manifest = []
    seen_uris = set()
    skipped_external = []
    skipped_missing = []
    skipped_unknown_ext = []

    thread_dirs = sorted(d for d in glob.glob(os.path.join(INBOX, "*")) if os.path.isdir(d))
    for thread_dir in thread_dirs:
        title, participants, thread_type, thread_path, messages = load_thread(thread_dir)
        for m in messages:
            sender = fix_mojibake(m.get("sender_name", "Unknown Sender"))
            content = fix_mojibake(m.get("content")) if m.get("content") else None
            reactions = [
                {"reaction": fix_mojibake(r.get("reaction", "")), "actor": fix_mojibake(r.get("actor", ""))}
                for r in m.get("reactions", [])
            ]
            for key in ("photos", "videos"):
                for item in m.get(key, []):
                    uri = item.get("uri", "")
                    if not uri:
                        continue
                    if uri.startswith("http"):
                        skipped_external.append(uri)
                        continue
                    if uri in seen_uris:
                        continue
                    ext = os.path.splitext(uri)[1].lower()
                    if ext not in MEDIA_EXTS:
                        skipped_unknown_ext.append(uri)
                        continue
                    src_path = os.path.join(SOURCE_ROOT, uri)
                    if not os.path.exists(src_path):
                        skipped_missing.append(uri)
                        continue
                    if ext in (".jpg", ".jpeg", ".png", ".gif"):
                        ext = sniff_real_ext(src_path, ext)
                    seen_uris.add(uri)
                    ts = item.get("creation_timestamp") or (m.get("timestamp_ms", 0) // 1000)
                    manifest.append(
                        {
                            "sender": sender,
                            "media_type": MEDIA_EXTS[ext],
                            "ext": ext,
                            "src_path": src_path,
                            "timestamp": ts,
                            "thread_title": title,
                            "participants": participants,
                            "thread_type": thread_type,
                            "thread_path": thread_path,
                            "message_type": m.get("type"),
                            "is_unsent": m.get("is_unsent", False),
                            "content": content,
                            "reactions": reactions,
                            "original_filename": os.path.basename(uri),
                        }
                    )
    manifest.sort(key=lambda r: (r["sender"], r["timestamp"]))
    return manifest, {
        "skipped_external_dead_links": skipped_external,
        "skipped_missing_local_file": skipped_missing,
        "skipped_unknown_extension": skipped_unknown_ext,
    }


def assign_numbers(manifest):
    counts = {}
    for rec in manifest:
        s = rec["sender"]
        counts[s] = counts.get(s, 0) + 1
        rec["seq"] = counts[s]
    return counts


def build_description(rec):
    date_str = datetime.fromtimestamp(rec["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
    parts = [
        f'Facebook Messenger {rec["media_type"]} sent by {rec["sender"]} in conversation '
        f'"{rec["thread_title"]}" (participants: {", ".join(rec["participants"])}) on {date_str}.'
    ]
    if rec["content"]:
        parts.append(f'Accompanying message text: "{rec["content"]}"')
    if rec["reactions"]:
        rx = ", ".join(f'{r["actor"]} reacted {r["reaction"]}' for r in rec["reactions"])
        parts.append(f"Reactions: {rx}.")
    if rec["is_unsent"]:
        parts.append("Note: this message was later unsent by the sender.")
    human = " ".join(parts)

    json_blob = json.dumps(
        {
            "sender": rec["sender"],
            "timestamp_unix": rec["timestamp"],
            "thread_title": rec["thread_title"],
            "participants": rec["participants"],
            "thread_type": rec["thread_type"],
            "thread_path": rec["thread_path"],
            "message_type": rec["message_type"],
            "is_unsent": rec["is_unsent"],
            "content": rec["content"],
            "reactions": rec["reactions"],
            "original_filename": rec["original_filename"],
        },
        ensure_ascii=False,
    )
    return human, f"{human}\n\nSource data (JSON): {json_blob}"


class ExifToolBatch:
    """Persistent exiftool process (-stay_open) so we don't pay process-spawn
    overhead per file across ~18k files."""

    def __init__(self):
        self.proc = subprocess.Popen(
            [EXIFTOOL, "-stay_open", "True", "-@", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

    def execute(self, args):
        cmd = "\n".join(args) + "\n-execute\n"
        self.proc.stdin.write(cmd.encode("utf-8"))
        self.proc.stdin.flush()
        out = b""
        while not out.endswith(b"{ready}\n") and not out.endswith(b"{ready}\r\n"):
            chunk = os.read(self.proc.stdout.fileno(), 4096)
            if not chunk:
                break
            out += chunk
        return out.decode("utf-8", errors="replace")

    def close(self):
        self.proc.stdin.write(b"-stay_open\nFalse\n")
        self.proc.stdin.flush()
        self.proc.communicate()


def flatten(s):
    """The -stay_open exiftool protocol reads one argument per line from stdin;
    a literal newline inside a value would split it into two arguments and
    corrupt the batch (the tail gets misread as a bogus extra filename)."""
    return s.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def embed_metadata(batch, dest_path, rec):
    human, full_desc = build_description(rec)
    full_desc = flatten(full_desc)
    keywords = [flatten(k) for k in dict.fromkeys([rec["thread_title"]] + rec["participants"]) if k]  # dedupe, keep order
    source_tag = flatten(f'{EXPORT_LABEL} — thread_path: {rec["thread_path"]} — original filename: {rec["original_filename"]}')
    sender_flat = flatten(rec["sender"])
    date_xmp = datetime.fromtimestamp(rec["timestamp"]).strftime("%Y:%m:%d %H:%M:%S")

    args = [
        "-overwrite_original",
        "-codedcharacterset=utf8",
        f"-XMP-dc:Creator={sender_flat}",
        f"-XMP-dc:Description={full_desc}",
        f"-XMP-dc:Date={date_xmp}",
        f"-XMP-dc:Source={source_tag}",
    ]
    # repeated plain "=" (not "+=") replaces a list tag outright in -stay_open batch mode;
    # "+=" onto a file that already carries values (e.g. a re-embed) appends instead of
    # replacing, which is never what a re-run of this function should do.
    for kw in keywords:
        args.append(f"-XMP-dc:Subject={kw}")

    if rec["ext"] in (".jpg", ".jpeg"):
        date8 = datetime.fromtimestamp(rec["timestamp"]).strftime("%Y:%m:%d")
        time6 = datetime.fromtimestamp(rec["timestamp"]).strftime("%H:%M:%S")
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
    ap.add_argument("--run", action="store_true", help="actually copy files and embed metadata (default is dry-run)")
    ap.add_argument("--limit", type=int, default=None, help="only process the first N manifest entries (for testing)")
    args = ap.parse_args()
    dry_run = not args.run

    print("Building manifest from message JSON...")
    manifest, skipped = build_manifest()
    assign_numbers(manifest)

    print(f"Total media to extract: {len(manifest)}")
    print(f"  skipped (dead external CDN links): {len(skipped['skipped_external_dead_links'])}")
    print(f"  skipped (referenced but missing on disk): {len(skipped['skipped_missing_local_file'])}")
    print(f"  skipped (unrecognized extension): {len(skipped['skipped_unknown_extension'])}")
    print(f"  distinct senders: {len({r['sender'] for r in manifest})}")

    if args.limit:
        manifest = manifest[: args.limit]
        print(f"--limit set: processing only first {len(manifest)} entries")

    if dry_run:
        print("\nDRY RUN — no files will be copied or modified. Pass --run to execute.")
        for rec in manifest[:10]:
            dest_dir = os.path.join(DEST_ROOT, sanitize_name(rec["sender"]))
            dest_name = f"{sanitize_name(rec['sender'])}_{rec['seq']:0{NUM_WIDTH}d}{rec['ext']}"
            print(f"  {rec['src_path']}  ->  {os.path.join(dest_dir, dest_name)}")
        print("  ...")
        return

    os.makedirs(DEST_ROOT, exist_ok=True)
    batch = ExifToolBatch()

    copied = 0
    already_existed = 0
    errors = []

    for i, rec in enumerate(manifest, 1):
        sender_dir = sanitize_name(rec["sender"])
        dest_dir = os.path.join(DEST_ROOT, sender_dir)
        os.makedirs(dest_dir, exist_ok=True)
        dest_name = f"{sender_dir}_{rec['seq']:0{NUM_WIDTH}d}{rec['ext']}"
        dest_path = os.path.join(dest_dir, dest_name)

        # embedded metadata makes dest strictly larger than src, so ">=" (not "==") is what "already done" looks like
        if os.path.exists(dest_path) and os.path.getsize(dest_path) >= os.path.getsize(rec["src_path"]):
            already_existed += 1
        else:
            try:
                with open(rec["src_path"], "rb") as fsrc, open(dest_path, "wb") as fdst:
                    fdst.write(fsrc.read())
            except Exception as e:
                errors.append({"src": rec["src_path"], "error": f"copy failed: {e}"})
                continue

            try:
                out = embed_metadata(batch, dest_path, rec)
                if "error" in out.lower() and "warning" not in out.lower():
                    errors.append({"dest": dest_path, "error": out.strip()})
            except Exception as e:
                errors.append({"dest": dest_path, "error": f"exiftool failed: {e}"})
            copied += 1

        if i % 500 == 0 or i == len(manifest):
            print(f"  [{i}/{len(manifest)}] copied={copied} already_existed={already_existed} errors={len(errors)}")

    batch.close()

    report = {
        "run_at": datetime.now().isoformat(),
        "total_manifest": len(manifest),
        "copied": copied,
        "already_existed": already_existed,
        "errors": errors,
        "skipped": skipped,
    }
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"\nDone. Copied: {copied}  Already existed: {already_existed}  Errors: {len(errors)}")
    print(f"Report written to {REPORT_PATH}")


if __name__ == "__main__":
    main()

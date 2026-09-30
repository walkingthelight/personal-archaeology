#!/usr/bin/python3
# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/mark_dont_bother.py. Not maintained; may reference paths or services that no longer exist.
"""Sweep 1 of the "don't_bother" tagging pass (see Making_Treasure_Maps.md).

Tags posts in-place, non-destructively, as candidates to exclude from the
future API triage pass — never deletes anything, just marks it so it can be
segregated later. Designed to be re-run as later sweeps add new reasons:
each run unions any newly-found reasons into `dont_bother_reasons` rather
than overwriting, and only rewrites a file if something actually changed.

This sweep covers three post-level reasons only (comments are out of scope
for this pass):

  - loudtwitter_autopost: raw_html contains "loudtwitter" (LoudTwitter's own
    marker text/class, e.g. `class="loudtwitter"` or "Automatically shipped
    by LoudTwitter") - auto-posted Twitter digests, not written prose.
  - voice_post: post subject is exactly "Voice Post" - an <lj-phonepost>
    stub with no transcript, nothing to read.
  - photo_link_dump: "trivial" bucket from the prose_clean corpus
    classification logic, reproduced here directly against raw_html - fewer
    than MIN_PROSE_WORDS words of actual prose AND tag/markup-heavy
    (>= MAX_TAG_DENSITY). Catches Flickr/photobucket link dumps and
    image-only posts. Deliberately narrower than prose_clean's "image_post"
    bucket, which also caught short posts with no markup at all (e.g. "West
    Coast here I come!") - those aren't photo/link dumps, they're just
    short, and are out of scope for this sweep.

Adds, on the post object only:
  - dont_bother: true
  - dont_bother_reasons: [ ...list of reason strings that matched... ]

Usage:
    ./venv/bin/python mark_dont_bother.py            # tag full corpus
    ./venv/bin/python mark_dont_bother.py --dry-run  # report, don't write
    ./venv/bin/python mark_dont_bother.py --sample 1199914.json 849347.json
"""

import argparse
import html
import json
import re
from pathlib import Path

SOURCE_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/JSON Work/"
    "livejournal_export/posts-json"
)

TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")

MIN_PROSE_WORDS = 15
MAX_TAG_DENSITY = 0.12


def prose_word_count(raw_html_text):
    if not raw_html_text:
        return 0
    text = TAG_RE.sub(" ", raw_html_text)
    text = html.unescape(text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    return len(text.split()) if text else 0


def tag_density(raw_html_text):
    if not raw_html_text:
        return 0.0
    tag_chars = sum(len(m.group(0)) for m in TAG_RE.finditer(raw_html_text))
    return tag_chars / len(raw_html_text)


def find_reasons(post):
    raw = post.get("raw_html") or ""
    subject = (post.get("subject") or "").strip()

    reasons = []

    if "loudtwitter" in raw.lower():
        reasons.append("loudtwitter_autopost")

    if subject.startswith("Voice Post"):
        reasons.append("voice_post")

    words = prose_word_count(raw)
    density = tag_density(raw)
    if words < MIN_PROSE_WORDS and density >= MAX_TAG_DENSITY:
        reasons.append("photo_link_dump")

    return reasons


def process_file(path, dry_run=False):
    data = json.loads(path.read_text(encoding="utf-8"))
    post = data.get("post", {})
    if "raw_html" not in post:
        return None, "skipped (not yet run through strip_html.py - no raw_html field)"

    new_reasons = find_reasons(post)
    existing_reasons = set(post.get("dont_bother_reasons", []))
    all_reasons = sorted(existing_reasons | set(new_reasons))

    changed = bool(all_reasons) and all_reasons != sorted(existing_reasons)
    if not all_reasons:
        return new_reasons, None

    if changed and not dry_run:
        post["dont_bother"] = True
        post["dont_bother_reasons"] = all_reasons
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    return new_reasons, ("would tag" if changed and dry_run else ("tagged" if changed else "already tagged"))


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--dry-run", action="store_true", help="report, write nothing")
    ap.add_argument("--sample", nargs="*", help="only process these filenames")
    ap.add_argument("--source-dir", default=None, help="override posts-json directory")
    args = ap.parse_args()

    source_dir = Path(args.source_dir) if args.source_dir else SOURCE_DIR

    if args.sample:
        paths = [source_dir / name for name in args.sample]
        for p in paths:
            if not p.exists():
                raise SystemExit(f"Not found: {p}")
    else:
        paths = sorted(p for p in source_dir.glob("*.json") if p.name != "all.json")

    from collections import Counter

    reason_counts = Counter()
    n_tagged = 0
    n_skipped = 0

    for path in paths:
        reasons, status = process_file(path, dry_run=args.dry_run)
        if status is None and reasons is None:
            n_skipped += 1
            continue
        if args.sample:
            print(f"--- {path.name} ---  reasons={reasons}  status={status}")
        if status in ("tagged", "would tag"):
            n_tagged += 1
            for r in reasons:
                reason_counts[r] += 1

    print(f"\nProcessed {len(paths)} file(s).")
    print(f"Newly tagged: {n_tagged}{' (dry run, nothing written)' if args.dry_run else ''}")
    if n_skipped:
        print(f"Skipped (no raw_html yet): {n_skipped}")
    print("Reason breakdown (new matches this run):")
    for reason, count in reason_counts.most_common():
        print(f"  {reason:20s}: {count}")


if __name__ == "__main__":
    main()

#!/usr/bin/python3
# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/mark_dont_bother_comments.py. Not maintained; may reference paths or services that no longer exist.
"""Sweep 2 of the "don't_bother" tagging pass (see Making_Treasure_Maps.md).

Tags Carlos's own comments in-place, non-destructively, as candidates to
exclude from the future API triage pass. Never deletes anything - only adds
fields, and only touches comment nodes, never posts (that was Sweep 1, see
mark_dont_bother.py).

Scope: recurses through each post's `comments` tree (via `children`) and
looks only at nodes where `author == "paladincub21"` (Carlos's own LJ
username, posterid 397963). Comments from anyone else are never inspected
or modified.

Reason tagged this sweep:
  - short_comment: plain_text word count < MIN_WORDS (default 10). A quick
    reply ("lol", "thanks!", "aw yay") with nothing to excavate. Deliberately
    conservative threshold - this is about catching throwaway replies, not
    judging whether a short comment might still matter (that's a human call,
    same reasoning as leaving short plain-text posts untouched in Sweep 1).

Adds, on each qualifying comment node:
  - dont_bother: true
  - dont_bother_reasons: [ ...list, unioned with any existing reasons... ]

Usage:
    ./venv/bin/python mark_dont_bother_comments.py            # tag full corpus
    ./venv/bin/python mark_dont_bother_comments.py --dry-run  # report, don't write
    ./venv/bin/python mark_dont_bother_comments.py --sample 491200.json
"""

import argparse
import json
from pathlib import Path

SOURCE_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/JSON Work/"
    "livejournal_export/posts-json"
)

AUTHOR = "paladincub21"
MIN_WORDS = 10


def word_count(text):
    if not text:
        return 0
    return len(text.split())


def walk_comments(comments, min_words, stats, changed_flag):
    for c in comments:
        if c.get("author") == AUTHOR:
            wc = word_count(c.get("plain_text", ""))
            if wc < min_words:
                existing = set(c.get("dont_bother_reasons", []))
                if "short_comment" not in existing:
                    existing.add("short_comment")
                    c["dont_bother"] = True
                    c["dont_bother_reasons"] = sorted(existing)
                    changed_flag[0] = True
                    stats["newly_tagged"] += 1
                stats["own_short"] += 1
            stats["own_total"] += 1
        if c.get("children"):
            walk_comments(c["children"], min_words, stats, changed_flag)


def process_file(path, min_words, dry_run=False):
    data = json.loads(path.read_text(encoding="utf-8"))
    comments = data.get("comments")
    stats = {"own_total": 0, "own_short": 0, "newly_tagged": 0}
    changed_flag = [False]

    if comments:
        walk_comments(comments, min_words, stats, changed_flag)

    if changed_flag[0] and not dry_run:
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    return stats, changed_flag[0]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--dry-run", action="store_true", help="report, write nothing")
    ap.add_argument("--sample", nargs="*", help="only process these filenames")
    ap.add_argument("--min-words", type=int, default=MIN_WORDS,
                     help=f"comments under this word count get tagged (default {MIN_WORDS})")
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

    total_own = 0
    total_short = 0
    total_newly_tagged = 0
    files_changed = 0

    for path in paths:
        stats, changed = process_file(path, args.min_words, dry_run=args.dry_run)
        total_own += stats["own_total"]
        total_short += stats["own_short"]
        total_newly_tagged += stats["newly_tagged"]
        if changed:
            files_changed += 1
        if args.sample:
            print(f"--- {path.name} ---  {stats}  changed={changed}")

    print(f"\nProcessed {len(paths)} file(s).")
    print(f"Carlos's own comments seen: {total_own}")
    print(f"  under {args.min_words} words: {total_short}")
    print(f"Newly tagged this run: {total_newly_tagged}")
    print(f"Files rewritten: {files_changed}{' (dry run, nothing written)' if args.dry_run else ''}")


if __name__ == "__main__":
    main()

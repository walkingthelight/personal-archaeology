#!/usr/bin/env python3
"""Turns an essay-draft round's index (essay_drafts_<tag>.json, from essay_draft_build_index.py)
into the JSONL that step2_print_cards.py prints into the live Catalog.

The draft pass does not choose a folder or a filename, so this step does it mechanically:
the target subfolder is the draft's `suggested_category` (from the earlier essay_scoring pass)
and the filename is `<title>.md`. It REFUSES to emit a card whose subfolder does not exist, whose
title has control characters, or whose file would collide (case-insensitively)
with a live card or another card in the same round -- those are listed for a person to decide, never
guessed at. The suggested category is a scoring-time guess, not a reviewed placement: Self & Psychology
in particular was found to be over-assigned (Essay Subfolder Classification, 2026-09-20), so a person
should glance at the report.

Header lines the printer does not write (Card UID, Source Files, date block, Source Word Count(s))
are added by the follow-up passes in Phase 2 section 2's new-card checklist.

Usage:
    python3 essay_draft_build_print.py --tag orphans_2026-10-03 --dry-run
    python3 essay_draft_build_print.py --tag orphans_2026-10-03

Writes Archive Index/essay_print_<tag>.jsonl (never overwrites an existing file).

Project: Personal Archaeology — Phase A batch passes
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

OUT_DIR = paths.ARCHIVE_INDEX
# Same rule as facebook_print_cards.py: only "/" is replaced (with the look-alike "⁄"); quotes, colons and
# question marks are already in hundreds of live filenames. Control characters cannot be written at all.
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f]")
OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]


def live_titles(category):
    root = paths.CATALOG / category
    return {p.name.lower() for p in root.rglob("*.md")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True, help="reads essay_drafts_<tag>.json, writes essay_print_<tag>.jsonl")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args()

    drafts = json.loads((OUT_DIR / f"essay_drafts_{args.tag}.json").read_text(encoding="utf-8"))
    out_path = OUT_DIR / f"essay_print_{args.tag}.jsonl"
    live = live_titles("Essays")
    subfolders = {p.name for p in (paths.CATALOG / "Essays").iterdir() if p.is_dir()}
    in_round = Counter(d["title"].lower() + ".md" for d in drafts)

    records, held = [], []
    for d in drafts:
        title = d["title"].strip()
        filename = f"{title.replace('/', '⁄')}.md"
        sub = d["suggested_category"]
        reasons = []
        if sub not in subfolders:
            reasons.append(f"subfolder does not exist: {sub!r}")
        if CONTROL_CHARS_RE.search(title):
            reasons.append("control character in title")
        if filename.lower() in live:
            reasons.append("filename collides with a live Essays card")
        if in_round[filename.lower()] > 1:
            reasons.append("filename collides within this round")
        if reasons:
            held.append((d["post_id"], title, reasons))
            continue
        records.append({
            "post_id": str(d["post_id"]),
            "title": title,
            "category": d["category"],
            "target_subfolder": sub,
            "filename": filename,
            "summary": d["summary"],
            "detailed_description": d["detailed_description"],
            "open_questions": [d[f] for f in OPEN_QUESTION_FIELDS],
        })

    print(f"Drafts: {len(drafts)} | printable: {len(records)} | held for a person: {len(held)}")
    for sub, n in Counter(r["target_subfolder"] for r in records).most_common():
        print(f"  {n:3d}  {sub}")
    for post_id, title, reasons in held:
        print(f"  HELD post {post_id}: {title!r} -- {'; '.join(reasons)}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return
    if out_path.exists():
        raise SystemExit(f"Refusing to overwrite {out_path} (choose another --tag).")
    out_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()

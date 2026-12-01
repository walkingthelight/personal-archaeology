#!/usr/bin/env python3
"""
fix_body_lj_ids.py

Follow-up to backfill_source_files.py. The backfill's citation extractor
(tag_source_resolvability.extract_citation) strips backticks before handing
the string to classify(), which destroys the archive's bare-id convention
`766061` inside a body line like:

    *Source: LiveJournal post "What You'd Like" (`766061`, posted 2007-12-12).*

So ~17 cards that actually name a resolvable LiveJournal post_id in their
Detailed Description were written as "date-ambiguous — needs a human pick"
or "broken-citation".

This pass re-reads the body `*Source:*` / `**Source material:**` line WITH
backticks intact, pulls every backtick-wrapped 4-8 digit id, verifies each
against the LiveJournal export, and rewrites the card's first `## Source
Files` line:
  - 1 verified id  -> single resolved line
  - >1 verified id -> §7 list-valued (multi-part collection card)
Only touches cards whose current SF line is unresolved
("needs a human pick" / "not found in the LiveJournal export" /
"no LiveJournal post dated"). Bumps Last Modified to 2026-09-07.

Usage:
    python3 fix_body_lj_ids.py --dry-run
    python3 fix_body_lj_ids.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tag_source_resolvability as T   # noqa: E402

IDEAS = T.IDEAS
TODAY = "2026-09-07"

UNRESOLVED_MARKERS = ("needs a human pick", "not found in the LiveJournal export",
                      "no LiveJournal post dated")
SOURCE_LINE_RE = re.compile(
    r"(?:<br>\s*)?\*{1,2}Source(?: material)?:?\*{0,2}[^\n]*", re.I)
BACKTICK_ID_RE = re.compile(r"`(\d{4,8})`")
SF_FIRST_LINE_RE = re.compile(r"(^## Source Files\s*\n)- [^\n]*\n", re.M)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    lj_ids, _ = T.load_lj()
    edits, no_ids, unverified = [], [], []

    for p in sorted([_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        text = p.read_text(encoding="utf-8")
        m = SF_FIRST_LINE_RE.search(text)
        if not m:
            continue
        sf_line = text[m.start():m.end()]
        if not any(k in sf_line for k in UNRESOLVED_MARKERS):
            continue

        # body source line(s), backticks intact
        ids, collection = [], False
        for sm in SOURCE_LINE_RE.finditer(text):
            s = sm.group(0)
            if re.search(r"(?:LiveJournal|LJ)\s+posts\b|posts,\s*part of|"
                         r"\bcluster\b.*\bread\b", s, re.I):
                collection = True
            for cid in BACKTICK_ID_RE.findall(s):
                if cid not in ids:
                    ids.append(cid)
        if collection:
            unverified.append((str(p.relative_to(IDEAS)),
                               ["multi-post collection — §7 list, ids in body"]))
            continue
        if not ids:
            no_ids.append(str(p.relative_to(IDEAS)))
            continue

        good = [i for i in ids if i in lj_ids]
        if not good:
            unverified.append((str(p.relative_to(IDEAS)), ids))
            continue

        if len(good) == 1:
            new = (f"- LiveJournal post `{good[0]}` | livejournal | whole | "
                   f"resolved — post_id named in the Detailed Description "
                   f"(present in the export)\n")
        else:
            new = "".join(
                f"- LiveJournal post `{i}` | livejournal | whole | resolved — "
                f"one of the posts named in the Detailed Description "
                f"(multi-part collection card)\n" for i in good)
        text2 = SF_FIRST_LINE_RE.sub(lambda mm: mm.group(1) + new, text, count=1)

        lines = text2.split("\n")
        for i, ln in enumerate(lines[:6]):
            if ln.startswith(("Last Modified:", "Card Modified Date:")):
                lines[i] = ln.split(":", 1)[0] + f": {TODAY}"
                break
        text2 = "\n".join(lines)

        edits.append((p, text2, good))

    for p, _, good in edits:
        print(f"  {', '.join(good):<28} {p.relative_to(IDEAS)}")
    print(f"\nresolved {len(edits)} | unresolved-no-body-id {len(no_ids)} | "
          f"body-id-not-in-export {len(unverified)}")
    for rel in no_ids:
        print(f"  (no body id) {rel}")
    for rel, ids in unverified:
        print(f"  (unverified {ids}) {rel}")

    if args.dry_run:
        print("DRY RUN — nothing written.")
        return
    for p, text2, _ in edits:
        p.write_text(text2, encoding="utf-8")
    print(f"wrote {len(edits)}")


if __name__ == "__main__":
    sys.exit(main())

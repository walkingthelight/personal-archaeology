#!/usr/bin/env python3
"""
fix_hash_filename_dayone_ids.py

Follow-up to backfill_source_files.py. ~20 cards have a filename ending
`(<32-hex>).md`; every one of those hashes is a real Day One UUID present in
dayone_master.json (verified 20/20). That hash is the authoritative source,
so the card's `## Source Files` should carry `Day One \`<UUID>\``.

This pass, for each such card:
  - if the SF section already names that UUID (in backticks) -> leave it
  - else replace a date-only / "needs a human pick" Day One line with the
    UUID line, or (no Day One line at all) insert the UUID line first
  - bump Last Modified to 2026-09-07 (real edit)

Resolves the 8 collision/ambiguous hash-cards left by the backfill and
upgrades ~12 date-only Day One lines to exact UUIDs.

Usage:
    python3 fix_hash_filename_dayone_ids.py --dry-run
    python3 fix_hash_filename_dayone_ids.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tag_source_resolvability as T   # noqa: E402

IDEAS = T.IDEAS
TODAY = "2026-09-07"
FNAME_HASH_RE = re.compile(r"\(([0-9A-Fa-f]{32})\)\.md$")
DAYONE_LINE_RE = re.compile(r"^- Day One\b[^\n]*\n", re.M)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    do_uuids = {(e.get("uuid") or "").upper()
                for e in json.loads((T.JTI / "dayone_master.json")
                                    .read_text(encoding="utf-8"))}

    edits, skipped, notfound = [], [], []
    for p in sorted([_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        m = FNAME_HASH_RE.search(p.name)
        if not m:
            continue
        u = m.group(1).upper()
        if u not in do_uuids:
            notfound.append(p.name)
            continue
        text = p.read_text(encoding="utf-8")
        if f"Day One `{u}`" in text:
            skipped.append(p.name)
            continue

        new_line = (f"- Day One `{u}` | dayone | whole | resolved — the card's "
                    f"filename hash is this Day One UUID (present in "
                    f"dayone_master)\n")
        if DAYONE_LINE_RE.search(text):
            text2 = DAYONE_LINE_RE.sub(new_line, text, count=1)
            how = "replaced date-only Day One line"
        else:
            text2 = re.sub(r"(^## Source Files\s*\n)", r"\1" + new_line, text,
                           count=1, flags=re.M)
            how = "inserted Day One UUID line"

        lines = text2.split("\n")
        for i, ln in enumerate(lines[:6]):
            if ln.startswith(("Last Modified:", "Card Modified Date:")):
                lines[i] = ln.split(":", 1)[0] + f": {TODAY}"
                break
        text2 = "\n".join(lines)

        edits.append((p, text2, how))

    for p, _, how in edits:
        print(f"  {how:<34} {p.relative_to(IDEAS)}")
    print(f"\nedits {len(edits)} | already-had-UUID {len(skipped)} | "
          f"hash-not-in-dayone {len(notfound)}")
    if notfound:
        print("  not in dayone_master:", notfound)

    if args.dry_run:
        print("DRY RUN — nothing written.")
        return
    for p, text2, _ in edits:
        p.write_text(text2, encoding="utf-8")
    print(f"wrote {len(edits)}")


if __name__ == "__main__":
    sys.exit(main())

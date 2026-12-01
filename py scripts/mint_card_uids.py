#!/usr/bin/env python3
"""
mint_card_uids.py

Per `Unified UID Scheme -- Spec for Code.md`: stamps a permanent `Card UID:`
line onto every archive card that doesn't already have one, and builds
Archive Catalog/JTI_Batching/card_uid_index.jsonl ({uid, path, title}).

Unlike source items, a card's UID is a random uuid4 minted ONCE -- cards get
edited (title, description) so there's no stable content to hash, and a
random id assigned permanently is the same model Day One uses for its own
entry ids. Idempotent: a card that already has `Card UID:` is left alone and
just contributes its existing uid to the index, so this is safe to re-run
any time (e.g. after new cards are added).

Does NOT bump `Card Modified Date` -- same precedent as the 2026-09-08
filename-rename sweep: an internal identifier isn't card content.

Usage:
    python3 mint_card_uids.py            # dry run, prints what would change
    python3 mint_card_uids.py --apply    # writes the header line + index

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

IDEAS_DIR = paths.CATALOG
OUT_PATH = paths.CARD_UID_INDEX

UID_LINE_RE = re.compile(r"^Card UID:\s*(\S+)\s*$", re.M)
IDEA_DATE_RE = re.compile(r"^(Idea Date:.*)$", re.M)
TITLE_RE = re.compile(r"^#\s+(.+)$", re.M)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    cards = sorted([_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling"
             and _p.relative_to(IDEAS_DIR).parts[0] != "_TBD"      # _TBD holds cards awaiting Carlos's decision, not live cards
             and "Card Type: Summary" not in _p.read_text(encoding="utf-8")[:600]])      # a Summary card (Conversation/) is not an idea card
    print(f"Found {len(cards)} cards under {IDEAS_DIR}")

    index = []
    to_stamp = 0
    no_idea_date = []

    for path in cards:
        text = path.read_text(encoding="utf-8")
        rel = str(path.relative_to(IDEAS_DIR))
        title_m = TITLE_RE.search(text)
        title = title_m.group(1).strip() if title_m else path.stem

        existing = UID_LINE_RE.search(text)
        if existing:
            index.append({"uid": existing.group(1), "path": rel, "title": title})
            continue

        to_stamp += 1
        new_uid = str(uuid.uuid4())
        index.append({"uid": new_uid, "path": rel, "title": title})

        if args.apply:
            m = IDEA_DATE_RE.search(text)
            if not m:
                no_idea_date.append(rel)
                continue
            new_text = text[:m.end()] + f"\nCard UID: {new_uid}" + text[m.end():]
            path.write_text(new_text, encoding="utf-8")

    print(f"Already had a Card UID: {len(cards) - to_stamp}")
    print(f"{'Stamped' if args.apply else 'Would stamp'}: {to_stamp}")
    if no_idea_date:
        print(f"WARNING: {len(no_idea_date)} cards have no 'Idea Date:' line to anchor the new header on -- not stamped, needs manual look:")
        for p in no_idea_date:
            print(f"  {p}")

    if args.apply:
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with OUT_PATH.open("w", encoding="utf-8") as f:
            for row in index:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"\nWrote {len(index)} rows to {OUT_PATH}")
    else:
        print("\nDry run only -- re-run with --apply to write the header lines + index.")


if __name__ == "__main__":
    main()

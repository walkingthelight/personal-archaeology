#!/usr/bin/env python3
"""One-time correction pass: for cards whose Day One source entry was matched
to a Facebook post (see dayone_facebook_duplicates.jsonl, built 2026-09-19),
update the card's `Idea Date:` line to the Facebook-derived date (Facebook is
authoritative on time; Day One entries here were manually/later entered) and
add a plain note recording that the date was corrected.

Per Carlos (2026-09-19): metadata-only - does NOT bump `Card Modified Date`,
matching add_provenance_dates.py's own convention for date-block edits. The
note is undated (one-time correction, not an ongoing log).

Safety check: only edits a card if its CURRENT `Idea Date` matches the Day One
entry's own date (same calendar day, UTC) - i.e. this card's Idea Date really
was resolved from *this* source. A card with multiple sources whose Idea Date
came from a different source is left untouched and reported, not guessed at.

Dry-run by default; --execute to write.

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

REGISTRY = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Archive Index/dayone_facebook_duplicates.jsonl"
)
ARCHIVE_ROOT = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive"
)
NOTE_TEXT = "Idea Date updated to match FB."


def load_registry():
    rows = [json.loads(l) for l in open(REGISTRY)]
    return [r for r in rows if r["has_card"]]


def process_card(card_path, dayone_date_iso, facebook_date_iso, execute):
    do_date = datetime.fromisoformat(dayone_date_iso).astimezone(timezone.utc).date()
    fb_date = datetime.fromisoformat(facebook_date_iso).astimezone(timezone.utc).date()

    text = card_path.read_text(encoding="utf-8")
    lines = text.split("\n")

    idea_line_idx = None
    current_idea_date = None
    for i, line in enumerate(lines):
        if line.startswith("Idea Date:"):
            idea_line_idx = i
            m = re.search(r"Idea Date:\s*(\d{4}-\d{2}-\d{2})", line)
            if m:
                current_idea_date = datetime.strptime(m.group(1), "%Y-%m-%d").date()
            break

    if idea_line_idx is None:
        return "no_idea_date_line", None, None

    if current_idea_date != do_date:
        return "mismatch_skip", current_idea_date, do_date

    # already corrected (idempotency)
    already_noted = (
        idea_line_idx + 1 < len(lines) and lines[idea_line_idx + 1].strip() == NOTE_TEXT
    )

    new_line = f"Idea Date: {fb_date.isoformat()}"
    changed_date = current_idea_date != fb_date

    if not execute:
        return ("would_change" if changed_date else "would_note_only"), current_idea_date, fb_date

    if already_noted:
        lines[idea_line_idx] = new_line
    else:
        lines[idea_line_idx] = new_line
        lines.insert(idea_line_idx + 1, NOTE_TEXT)

    card_path.write_text("\n".join(lines), encoding="utf-8")
    return ("changed" if changed_date else "note_only"), current_idea_date, fb_date


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    rows = load_registry()
    print(f"{len(rows)} carded matches to process ({'LIVE' if args.execute else 'DRY RUN'})")

    counts = {}
    mismatches = []
    for r in rows:
        card_path = ARCHIVE_ROOT / r["card_path"].replace("Catalog", "Catalog", 1)
        # card_path stored as "Catalog/..." relative to Archive/
        card_path = ARCHIVE_ROOT / r["card_path"]
        if not card_path.exists():
            counts["file_missing"] = counts.get("file_missing", 0) + 1
            continue
        status, old, new = process_card(card_path, r["dayone_date"], r["facebook_date"], args.execute)
        counts[status] = counts.get(status, 0) + 1
        if status == "mismatch_skip":
            mismatches.append((card_path, old, new, r["dayone_journal"]))

    print()
    print("=== Summary ===")
    for k, v in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {k:20s} {v}")

    if mismatches:
        print()
        print(f"=== {len(mismatches)} mismatch_skip details (card Idea Date != Day One source date) ===")
        for path, card_date, do_date, journal in mismatches[:30]:
            print(f"  card={card_date}  dayone_source={do_date}  [{journal}]  {path}")
        if len(mismatches) > 30:
            print(f"  ... and {len(mismatches)-30} more")


if __name__ == "__main__":
    main()

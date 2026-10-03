#!/usr/bin/env python3
"""Step 5 (final) of the Essay Draft pass.

Joins essay_draft_population.json (one record per essay_worthy_summaries.json
entry still needing a draft) with essay_draft_parsed.json (one draft record
per unique post_id) and writes the final deliverable:

    JTI Batching/essay_drafts.json

Only CLEAN parsed records (no problems flagged by the parser or the
detailed_description quote-verbatim check) are included — same
conservative policy as the fiction pass: a flagged record goes to
essay_draft_pending.json for manual review/retry instead of the clean
deliverable.

Provenance and category are added HERE, deterministically — never asked of
the model. Category is hardcoded "Essays" (this pass's only category).
Provenance follows the exact same format as the fiction pass:
"**Source material (LiveJournal, MM.DD.YYYY):**", built from
essay_worthy_summaries.json's own date field.

The earlier essay_scoring pass's own summary (2-4 sentences) is carried
through as `scoring_summary`, distinct from this pass's new one-line
`summary` field, so nothing is lost and nothing collides.

Usage:
    ./essay_draft_build_index.py             # build and write both files
    ./essay_draft_build_index.py --dry-run   # report counts, write nothing

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

OUT_DIR = paths.ARCHIVE_INDEX
POPULATION_PATH = OUT_DIR / "essay_draft_population.json"
PARSED_PATH = OUT_DIR / "essay_draft_parsed.json"
SUMMARIES_PATH = OUT_DIR / "essay_drafts.json"
PENDING_PATH = OUT_DIR / "essay_draft_pending.json"

OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]
SOURCE_TYPE_LABEL = "LiveJournal"
CATEGORY = "Essays"


def formatted_date(raw_date):
    try:
        return datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%m.%d.%Y")
    except ValueError:
        return f"?{raw_date}"


def with_provenance(detailed_description, raw_date):
    line = f"**Source material ({SOURCE_TYPE_LABEL}, {formatted_date(raw_date)}):**"
    return f"{line}\n\n{detailed_description}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    args = ap.parse_args()

    population = json.loads(POPULATION_PATH.read_text(encoding="utf-8"))
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    parsed = parsed_data["parsed"]
    flagged_ids = set(parsed_data["flagged"].keys())

    drafts = []
    pending = []

    for rec in population:
        custom_id = f"post_{rec['post_id']}"
        draft = parsed.get(custom_id)
        if draft is None or custom_id in flagged_ids:
            pending.append(
                {
                    "post_id": rec["post_id"],
                    "comment_id": rec["comment_id"],
                    "custom_id": custom_id,
                    "reason": "flagged" if custom_id in flagged_ids else "errored_or_missing",
                }
            )
            continue

        entry = {
            "post_id": rec["post_id"],
            "comment_id": rec["comment_id"],
            "category": CATEGORY,
            "word_count": rec["word_count"],
            "date": rec["date"],
            "title": draft["title"],
            "summary": draft["summary"],
            "detailed_description": with_provenance(draft["detailed_description"], rec["date"]),
            # carried through from the earlier essay_scoring pass for reference
            "coherence": rec["coherence"],
            "completeness": rec["completeness"],
            "clarity": rec["clarity"],
            "composite": rec["composite"],
            "shape": rec["shape"],
            "quote_density": rec["quote_density"],
            "suggested_category": rec["suggested_category"],
            "scoring_summary": rec["summary"],
        }
        for f in OPEN_QUESTION_FIELDS:
            entry[f] = draft[f]
        drafts.append(entry)

    pending_unique = {p["post_id"]: p for p in pending}
    pending = sorted(pending_unique.values(), key=lambda p: p["post_id"])

    drafts.sort(key=lambda r: r["post_id"])

    print(f"Population records: {len(population)}")
    print(f"Drafts written (clean): {len(drafts)}")
    print(f"Pending (unique post_ids needing retry): {len(pending)}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    SUMMARIES_PATH.write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")
    PENDING_PATH.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {SUMMARIES_PATH}")
    print(f"Wrote {PENDING_PATH}")


if __name__ == "__main__":
    main()

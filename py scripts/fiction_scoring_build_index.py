#!/usr/bin/env python3
"""Step 5 (final) of the Fiction Scoring pass (vignette + character-concept
buckets).

Joins fiction_scoring_population.json (one record per treasure_map hit)
with fiction_scoring_parsed.json (one score record per unique post_id) and
writes the final deliverable:

    JTI Batching/fiction_worthy_summaries.json

Only CLEAN parsed records (no problems flagged by the parser — missing
field, out-of-range score, empty justification/description/question) are
included — same conservative policy as essay_scoring_build_queue.py: a
flagged record goes to fiction_scoring_pending.json for manual
review/retry instead of the clean deliverable. This is the file the draft
pass (Step 1 proper) will read for vignette/character-concept head-start
context, the same role essay_worthy_summaries.json already plays for
essays.

Provenance is added HERE, deterministically, from data already known
locally (treasure_map.json's post_id + date) — never asked of the model.
Claude API isn't given the source's date or source-type label and can't be
trusted to reproduce it consistently across ~900 calls, so the
"**Source material (LiveJournal, MM.DD.YYYY):**" line is prepended to
detailed_description here, not generated upstream. Source-type label is
hardcoded to "LiveJournal" since that's the only source treasure_map.json
covers today; when Day One / vlogs / email / etc. join the pipeline this
becomes a lookup keyed on the record's source, not free text.

Usage:
    ./fiction_scoring_build_index.py             # build and write both files
    ./fiction_scoring_build_index.py --dry-run   # report counts, write nothing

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
POPULATION_PATH = OUT_DIR / "fiction_scoring_population.json"
PARSED_PATH = OUT_DIR / "fiction_scoring_parsed.json"
SUMMARIES_PATH = OUT_DIR / "fiction_worthy_summaries.json"
PENDING_PATH = OUT_DIR / "fiction_scoring_pending.json"

SCORE_FIELDS = ["plot", "characters", "setting", "development", "wit"]
JUSTIFICATION_FIELDS = [f"{f}_justification" for f in SCORE_FIELDS]
OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]

SOURCE_TYPE_LABEL = "LiveJournal"


def formatted_date(raw_date):
    """'2003-05-29 20:10:57' -> '05.29.2003'. Falls back to the raw string
    (flagged with a leading '?') if the format ever doesn't match."""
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

    summaries = []
    pending = []

    for rec in population:
        custom_id = f"post_{rec['post_id']}"
        score = parsed.get(custom_id)
        if score is None or custom_id in flagged_ids:
            pending.append(
                {
                    "post_id": rec["post_id"],
                    "comment_id": rec["comment_id"],
                    "custom_id": custom_id,
                    "primary_bucket": rec["primary_bucket"],
                    "reason": "flagged" if custom_id in flagged_ids else "errored_or_missing",
                }
            )
            continue

        entry = {
            "post_id": rec["post_id"],
            "comment_id": rec["comment_id"],
            "primary_bucket": rec["primary_bucket"],
            "word_count": rec["word_count"],
            "date": rec["date"],
            "title": score["title"],
            "category": score["category"],
            "summary": score["summary"],
        }
        for f in SCORE_FIELDS:
            entry[f] = score[f]
        for f in JUSTIFICATION_FIELDS:
            entry[f] = score[f]
        entry["detailed_description"] = with_provenance(score["detailed_description"], rec["date"])
        for f in OPEN_QUESTION_FIELDS:
            entry[f] = score[f]
        summaries.append(entry)

    # unique post_ids in the pending list (a post can appear twice in
    # population if both its post-level and comment-level hit are flagged)
    pending_unique = {p["post_id"]: p for p in pending}
    pending = sorted(pending_unique.values(), key=lambda p: p["post_id"])

    summaries.sort(key=lambda r: r["post_id"])

    print(f"Population records: {len(population)}")
    print(f"Summaries written (clean scores): {len(summaries)}")
    print(f"Pending (unique post_ids needing retry): {len(pending)}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    SUMMARIES_PATH.write_text(json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8")
    PENDING_PATH.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {SUMMARIES_PATH}")
    print(f"Wrote {PENDING_PATH}")


if __name__ == "__main__":
    main()

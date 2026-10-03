#!/usr/bin/env python3
"""Step 5 (final) of the Essay-Worthy Backlog Scoring project (Part C — see
Essay_Scoring_Backlog_Brief.md section 11).

Joins essay_scoring_population.json (the backlog population, one record per
treasure_map post+comment-level hit) with essay_scoring_parsed.json (one
score/summary record per unique post_id) and writes the final deliverable:

    treasure_map/essay_worthy_summaries.json

Only CLEAN parsed records (no problems flagged by the parser) are included.
Population records whose post_id has no clean parsed score — because the
call errored (e.g. the mid-run "credit balance too low" API errors) or
because the parser flagged a formatting problem it couldn't confidently fix
— are left out of this deliverable and written instead to
essay_scoring_pending.json, to be retried as individual real-time calls
(see treasuremap_retry_failed.py for the established single-call retry
pattern) once resolved. This is a deliberate choice, not an oversight: a
handful of missing rows in a large advisory queue costs nothing, whereas
guessing at a corrupted score risks the in-house pass trusting a wrong number.

Usage:
    ./essay_scoring_build_queue.py             # build and write both files
    ./essay_scoring_build_queue.py --dry-run   # report counts, write nothing

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

OUT_DIR = paths.EXCAVATION_TOOLS / "treasure_map"
POPULATION_PATH = OUT_DIR / "essay_scoring_population.json"
PARSED_PATH = OUT_DIR / "essay_scoring_parsed.json"
SUMMARIES_PATH = OUT_DIR / "essay_worthy_summaries.json"
PENDING_PATH = OUT_DIR / "essay_scoring_pending.json"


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
                    "reason": "flagged" if custom_id in flagged_ids else "errored_or_missing",
                }
            )
            continue

        summaries.append(
            {
                "post_id": rec["post_id"],
                "comment_id": rec["comment_id"],
                "word_count": rec["word_count"],
                "date": rec["date"],
                "coherence": score["coherence"],
                "completeness": score["completeness"],
                "clarity": score["clarity"],
                "composite": score["composite"],
                "summary": score["summary"],
                "shape": score["shape"],
                "quote_density": score["quote_density"],
                "suggested_category": score["suggested_category"],
                "suggested_title": score["suggested_title"],
            }
        )

    summaries.sort(key=lambda r: r["composite"], reverse=True)

    # de-dupe the pending list to unique post_ids (a post can appear twice in
    # population if both its post-level and comment-level hit are flagged)
    pending_unique = {p["post_id"]: p for p in pending}
    pending = sorted(pending_unique.values(), key=lambda p: p["post_id"])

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

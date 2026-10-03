#!/usr/bin/env python3
"""Final aggregation for the Facebook Cataloguing tagging+drafting pass, per
§7 of `Facebook Cataloguing — Tagging Pass — Spec for Code.md`. Reads the
validated/retried parsed output and writes the two real deliverables:

  - facebook_tags.jsonl -- every unit, tag-only fields.
  - facebook_drafts.jsonl -- only units with a genuinely complete draft
    (title + summary + detailed_description + exactly 5 open_questions),
    plus `category` computed locally per §6's mapping table -- never asked
    of the model. A handful of full-run responses had a stray `title` with
    none of the other draft fields (a spurious echo, not a real draft
    attempt); those are excluded here, not silently treated as drafts.

Category mapping (§6): Vignette/Fiction/Premise -> Fiction, Essay ->
Essays. A unit with no content-shaped tag among those (Monologue-alone) or
with tags mapping to more than one category (e.g. Essay + Vignette) has no
confirmed precedent -- flagged to a review sidecar, not guessed at, and
left out of facebook_drafts.jsonl until Desktop decides.

Also writes a residue report of units that never produced a valid
classification even after retry (facebook_tagging retry_failed.py's
"still failed" set) and units with real, non-cosmetic problems (formal
quote-verification misses, reason-field violations) -- informational
review lists, not blockers, matching the prototype's own established
"look at it by hand, don't auto-fail" discipline.

Usage:
    ./facebook_tagging_aggregate.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index"
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_tagging"

PARSED_PATH = OUT_DIR / "facebook_tagging_full_parsed.jsonl"
TAGS_OUT = ARCHIVE_INDEX / "facebook_tags.jsonl"
DRAFTS_OUT = ARCHIVE_INDEX / "facebook_drafts.jsonl"
CATEGORY_REVIEW_OUT = OUT_DIR / "facebook_tagging_category_review_needed.jsonl"
UNRESOLVED_OUT = OUT_DIR / "facebook_tagging_unresolved.jsonl"
QUOTE_REVIEW_OUT = OUT_DIR / "facebook_tagging_quote_review_needed.jsonl"

CATEGORY_MAP = {"Vignette": "Fiction", "Fiction": "Fiction", "Premise": "Fiction", "Essay": "Essays"}


def compute_category(classification):
    content_tags = [t for t in classification if t in CATEGORY_MAP]
    categories = {CATEGORY_MAP[t] for t in content_tags}
    if len(categories) == 1:
        return categories.pop(), None
    if not categories:
        return None, f"no content-shaped tag present ({classification}) -- likely Monologue-alone, no category precedent"
    return None, f"conflicting categories from {content_tags}: {sorted(categories)} -- needs a human pick"


def is_complete_draft(record):
    return bool(
        record and record.get("title") and record.get("summary")
        and record.get("detailed_description") and len(record.get("open_questions") or []) == 5
    )


def main():
    rows = [json.loads(l) for l in PARSED_PATH.open(encoding="utf-8")]

    tags_rows, draft_rows, category_review, unresolved, quote_review = [], [], [], [], []

    for r in rows:
        record = r["record"]
        if not record or not record.get("classification"):
            unresolved.append({"uid": r["uid"], "corpus": r["corpus"], "problems": r["problems"]})
            continue

        tags_rows.append({
            "uid": r["uid"], "corpus": r["corpus"],
            "classification": record["classification"], "reason": record.get("reason"),
            "quotes": record.get("quotes") or {}, "rationale": record.get("rationale"),
        })

        # Real (non-cosmetic) problems worth a human glance -- formal quote
        # misses and reason-field violations specifically; the large,
        # already-understood Journaling-no-quote gap is excluded here since
        # it's an accepted, known tradeoff (Carlos, 2026-09-19), not new
        # information for a reviewer to act on.
        real_problems = [p for p in r["problems"] if "has no quote" not in p or "Journaling" not in p]
        if real_problems:
            quote_review.append({"uid": r["uid"], "corpus": r["corpus"], "problems": real_problems})

        if not is_complete_draft(record):
            continue  # includes the stray-title-only spurious-draft cases

        category, flag_reason = compute_category(record["classification"])
        if category is None:
            category_review.append({
                "uid": r["uid"], "classification": record["classification"], "reason": flag_reason,
                "title": record["title"],
            })
            continue

        draft_rows.append({
            "uid": r["uid"], "title": record["title"], "category": category,
            "summary": record["summary"], "detailed_description": record["detailed_description"],
            "open_questions": record["open_questions"],
        })

    print(f"Total units: {len(rows)}")
    print(f"Tagged (written to facebook_tags.jsonl): {len(tags_rows)}")
    print(f"Unresolved (no classification even after retry): {len(unresolved)}")
    print(f"Complete drafts written to facebook_drafts.jsonl: {len(draft_rows)}")
    print(f"Drafts held for category review (no precedent / conflict): {len(category_review)}")
    print(f"Units with a real (non-Journaling-quote-gap) problem, flagged for review: {len(quote_review)}")

    for path, out_rows in [
        (TAGS_OUT, tags_rows), (DRAFTS_OUT, draft_rows),
        (CATEGORY_REVIEW_OUT, category_review), (UNRESOLVED_OUT, unresolved),
        (QUOTE_REVIEW_OUT, quote_review),
    ]:
        with path.open("w", encoding="utf-8") as f:
            for row in out_rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"Wrote {len(out_rows)} rows to {path}")


if __name__ == "__main__":
    main()

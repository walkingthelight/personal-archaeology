#!/usr/bin/env python3
"""Card Structuring Pass, per `Facebook Cataloguing — Card Structuring Pass
— Spec for Code.md` §§1-3. Enriches every one of the 6,703 Fiction+Essay
Facebook drafts with the four structural elements every card needs before
printing: Card UID, the Idea Date line (Card Created/Modified Date
deliberately left for the print step), a Source Files line, and a resolved
subfolder. Mechanical only -- no API call, no live file touched.

**Subfolder resolution reconciles two facts the spec's §1 table doesn't
know about, since the table predates the Vignette pass by two days:**
`Character Studies & Vignettes` no longer exists -- it was retired
2026-09-21 (`Facebook Cataloguing — Vignette Subcategory Classification`),
replaced by `Dream Transcriptions` / six new subfolders / `Assorted
Fiction Material`. The 483 units §1's table would have routed there
instead get their subfolder from `facebook_vignette_subfolder_new.jsonl`
(already computed by that pass). The other 206 Premise-routed units and 34
Monologue-alone units are unaffected -- §1's mechanical rule still holds
for them exactly as written, since Standalone Premises and Theater &
Scripted Scenes both still exist. Essays subfolder comes entirely from
`facebook_essays_subfolder_new.jsonl` (already fully resolved, no
mechanical component needed).

Also folds in two fixes applied directly to `facebook_drafts.jsonl` /
`facebook_tags.jsonl` before this script ran (not this script's job, done
once as prerequisite data hygiene): the 34 Monologue-alone drafts recovered
from raw batch output (never made it into facebook_drafts.jsonl originally
-- CATEGORY_MAP never included Monologue), and the 283-unit Journaling
reclassification from Carlos's 2026-09-19 decision (specified then, never
actually applied until now).

Usage:
    ./facebook_card_structuring_build.py

Project: Personal Archaeology — Facebook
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

DRAFTS_PATH = ARCHIVE_INDEX / "facebook_drafts.jsonl"
TAGS_PATH = ARCHIVE_INDEX / "facebook_tags.jsonl"
ESSAYS_SUBFOLDER_PATH = ARCHIVE_INDEX / "facebook_essays_subfolder_new.jsonl"
VIGNETTE_SUBFOLDER_PATH = ARCHIVE_INDEX / "facebook_vignette_subfolder_new.jsonl"
BUCKET_A = ARCHIVE_INDEX / "facebook_posts_bucket_a.jsonl"
BUCKET_B = ARCHIVE_INDEX / "facebook_comments_bucket_b_candidates.jsonl"
BUCKET_C = ARCHIVE_INDEX / "facebook_comments_bucket_c.jsonl"

OUT_PATH = ARCHIVE_INDEX / "facebook_drafts_structured.jsonl"
UNRESOLVED_OUT = ARCHIVE_INDEX / "facebook_card_structuring_unresolved.jsonl"

# §1's mechanical rule, still valid for the two Fiction populations the
# Vignette pass didn't touch (Premise-routed, Monologue-alone). Matched
# against the ROUTING-relevant tags only (Premise/Vignette/Fiction/
# Monologue) -- confirmed real bug otherwise: 57 units carry `Journaling`
# alongside their real routing tag (e.g. `Journaling, Premise`), which an
# exact-full-classification-set match misses even though the Card
# Structuring table's own cached "162 Premise" count already implicitly
# includes them (same routing-irrelevance the Vignette population builder
# hit and fixed the same way).
ROUTING_TAGS = {"Premise", "Vignette", "Fiction", "Monologue"}
PREMISE_TAG_SETS = {
    frozenset({"Premise"}), frozenset({"Monologue", "Premise"}), frozenset({"Fiction", "Premise"}),
    frozenset({"Fiction", "Premise", "Vignette"}), frozenset({"Premise", "Vignette"}),
    frozenset({"Fiction", "Monologue", "Premise"}), frozenset({"Fiction", "Monologue", "Premise", "Vignette"}),
}

CORPUS_NOTE = {
    "facebook_post": "Facebook post, own account, hash-anchored (no native post id)",
    "facebook_comment_other": "Facebook comment on another user's post, hash-anchored (no native id)",
    "facebook_comment_own": "Facebook comment on own post, hash-anchored (no native id); not merged with parent post",
}


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def main():
    import uuid

    drafts = load_jsonl(DRAFTS_PATH)
    tags_by_uid = {r["uid"]: r for r in load_jsonl(TAGS_PATH)}
    essays_subfolder = {r["uid"]: r for r in load_jsonl(ESSAYS_SUBFOLDER_PATH)}
    vignette_subfolder = {r["uid"]: r for r in load_jsonl(VIGNETTE_SUBFOLDER_PATH)}
    date_by_uid = {}
    for path in (BUCKET_A, BUCKET_B, BUCKET_C):
        for r in load_jsonl(path):
            date_by_uid[r["uid"]] = r["date"]

    print(f"Drafts: {len(drafts)}")

    structured, unresolved = [], []
    subfolder_source_counts = {"essays_pass": 0, "vignette_pass": 0, "mechanical_premise": 0, "mechanical_monologue_alone": 0}

    for d in drafts:
        uid = d["uid"]
        tag_row = tags_by_uid.get(uid)
        if not tag_row:
            unresolved.append({"uid": uid, "reason": "no matching facebook_tags.jsonl row"})
            continue
        corpus = tag_row["corpus"]
        classification = frozenset(tag_row["classification"])

        subfolder = None
        if d["category"] == "Essays":
            sf_row = essays_subfolder.get(uid)
            if sf_row:
                subfolder = sf_row["subfolder"]
                subfolder_source_counts["essays_pass"] += 1
        else:  # Fiction
            routing_tagset = classification & ROUTING_TAGS
            if uid in vignette_subfolder:
                subfolder = vignette_subfolder[uid]["subfolder"]
                subfolder_source_counts["vignette_pass"] += 1
            elif routing_tagset in PREMISE_TAG_SETS:
                subfolder = "Standalone Premises"
                subfolder_source_counts["mechanical_premise"] += 1
            elif routing_tagset == frozenset({"Monologue"}):
                subfolder = "Theater & Scripted Scenes"
                subfolder_source_counts["mechanical_monologue_alone"] += 1

        if not subfolder:
            unresolved.append({"uid": uid, "category": d["category"], "classification": sorted(classification),
                                "reason": "no subfolder source matched"})
            continue

        idea_date = date_by_uid.get(uid)
        if not idea_date:
            unresolved.append({"uid": uid, "reason": "no matching bucket-file date"})
            continue

        note = CORPUS_NOTE.get(corpus)
        if not note:
            unresolved.append({"uid": uid, "corpus": corpus, "reason": "unrecognized corpus value"})
            continue
        source_files_line = f"- `{idea_date}` | {corpus} | whole | {note} | source-uid:{uid}"

        structured.append({
            "uid": uid, "card_uid": str(uuid.uuid4()), "category": d["category"], "subfolder": subfolder,
            "title": d["title"], "summary": d["summary"], "detailed_description": d["detailed_description"],
            "open_questions": d["open_questions"], "idea_date": idea_date,
            "source_files_line": source_files_line,
        })

    print(f"Structured: {len(structured)}")
    print(f"Unresolved: {len(unresolved)}")
    print(f"Subfolder sources: {subfolder_source_counts}")

    from collections import Counter
    cat_counts = Counter(r["category"] for r in structured)
    print(f"By category: {dict(cat_counts)}")

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for r in structured:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with UNRESOLVED_OUT.open("w", encoding="utf-8") as f:
        for r in unresolved:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(structured)} rows to {OUT_PATH}")
    print(f"Wrote {len(unresolved)} rows to {UNRESOLVED_OUT}")


if __name__ == "__main__":
    main()

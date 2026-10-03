#!/usr/bin/env python3
"""Step 3 of `Facebook Comments Extraction + Population Pruning — Spec for
Code.md`: applies Carlos's three-bucket word-count rules and produces the
pruned taggable populations. Word counts are read off the mojibake-fixed
`text` field (Step 2's output), never `text_raw`, per the spec's own note.

Bucket A -- Carlos's own posts (already minted/pruned/text-converted,
  42,610 in `facebook_text_extracted.jsonl`): >= 30 words survives.
Bucket C -- Carlos's comments on someone else's post (`comment_target ==
  other_post`): >= 100 words survives, standalone taggable unit.
Bucket B -- Carlos's comments on his own post (`comment_target ==
  own_post`): >= 30 words survives as a MERGE CANDIDATE only -- this is
  not a final population. Per the spec, whether a candidate actually
  merges (and thus whether it's ultimately included) is Step 4's job,
  which this script does not attempt.

Everything else gets routed, not guessed at:
  - Zero-text comment entries -> `facebook_comments_pre_pruning.jsonl`
    (mirrors `facebook_pre_pruning.jsonl`'s existing {uid, reason} shape).
  - `comment_target` values the spec's three-pattern scheme didn't
    anticipate (`ambiguous_bare`, `reply_own_comment`, `reply_other_comment`,
    `reply_generic_comment`, `recommendation`, `generic_post` with text,
    `unrecognized`) -> `facebook_comments_desktop_review_needed.jsonl`,
    held out of every bucket pending a Desktop decision on how -- or
    whether -- each shape maps onto Bucket A/B/C. Found scanning the full
    9,974-entry file (not the spec's 4-entry manual sample); see
    Project Log 2026-09-19 for the full breakdown.

Also implements Step 4's collision *count*, but explicitly does NOT design
or apply any comment<->post merge -- the spec is explicit that this needs
Desktop's decision once the real collision rate is known.

Reads (never writes to) `source_uid_index.jsonl`, `facebook_text_extracted
.jsonl`, `facebook_comments_text_extracted.jsonl`, `facebook_pre_pruning
.jsonl`. Dry-run by default; --execute to write the sidecars.

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index"

SOURCE_UID_INDEX = ARCHIVE_INDEX / "source_uid_index.jsonl"
POSTS_TEXT = ARCHIVE_INDEX / "facebook_text_extracted.jsonl"
POSTS_PRUNED = ARCHIVE_INDEX / "facebook_pre_pruning.jsonl"
COMMENTS_TEXT = ARCHIVE_INDEX / "facebook_comments_text_extracted.jsonl"

OUT_BUCKET_A = ARCHIVE_INDEX / "facebook_posts_bucket_a.jsonl"
OUT_POSTS_BELOW_FLOOR = ARCHIVE_INDEX / "facebook_posts_below_floor.jsonl"
OUT_BUCKET_B_CANDIDATES = ARCHIVE_INDEX / "facebook_comments_bucket_b_candidates.jsonl"
OUT_BUCKET_C = ARCHIVE_INDEX / "facebook_comments_bucket_c.jsonl"
OUT_COMMENTS_PRE_PRUNING = ARCHIVE_INDEX / "facebook_comments_pre_pruning.jsonl"
OUT_DESKTOP_REVIEW = ARCHIVE_INDEX / "facebook_comments_desktop_review_needed.jsonl"

BUCKET_A_FLOOR = 30
BUCKET_B_FLOOR = 30
BUCKET_C_FLOOR = 100

SPEC_ANTICIPATED_TARGETS = {"own_post", "other_post"}


def load_jsonl(path):
    return [json.loads(line) for line in path.open(encoding="utf-8")]


def word_count(text):
    return len((text or "").split())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    index_rows = load_jsonl(SOURCE_UID_INDEX)
    comment_meta = {r["uid"]: r for r in index_rows if r["corpus"] == "facebook_comment"}
    post_meta = {r["uid"]: r for r in index_rows if r["corpus"] == "facebook"}

    posts_text = {r["uid"]: r for r in load_jsonl(POSTS_TEXT)}
    posts_already_pruned = {r["uid"] for r in load_jsonl(POSTS_PRUNED)}
    comments_text = {r["uid"]: r for r in load_jsonl(COMMENTS_TEXT)}

    # ---- Bucket A: own posts, >= 30 words on the fixed text ----
    # (posts_text already excludes the zero-text 8,004 pruned in the prior
    # session -- this only adds the word-count floor on top.)
    bucket_a, below_floor = [], []
    for uid, r in posts_text.items():
        wc = word_count(r["text"])
        entry = {"uid": uid, "word_count": wc, "date": post_meta.get(uid, {}).get("date")}
        (bucket_a if wc >= BUCKET_A_FLOOR else below_floor).append(entry)

    # ---- Comments: split by comment_target ----
    comments_pre_pruning = []  # zero-text
    desktop_review = []        # spec-unanticipated comment_target shapes, with text
    bucket_b_candidates = []   # own_post, >= 30 words -- MERGE CANDIDATES ONLY
    bucket_c = []              # other_post, >= 100 words

    target_counts = Counter()
    target_counts_with_text = Counter()

    for uid, meta in comment_meta.items():
        target = meta.get("comment_target", "unrecognized")
        target_counts[target] += 1
        text_row = comments_text.get(uid)
        if text_row is None:
            comments_pre_pruning.append({"uid": uid, "reason": "zero_text"})
            continue
        target_counts_with_text[target] += 1
        wc = word_count(text_row["text"])

        if target not in SPEC_ANTICIPATED_TARGETS:
            desktop_review.append({"uid": uid, "comment_target": target, "word_count": wc, "date": meta.get("date")})
            continue

        if target == "other_post":
            if wc >= BUCKET_C_FLOOR:
                bucket_c.append({"uid": uid, "word_count": wc, "date": meta.get("date")})
            # below-floor other_post comments: not requested as a tracked
            # sidecar by the spec (only Bucket A's below-floor list was
            # asked for) -- omitted, recoverable from source_uid_index +
            # facebook_comments_text_extracted.jsonl if ever needed.
        elif target == "own_post":
            if wc >= BUCKET_B_FLOOR:
                bucket_b_candidates.append({"uid": uid, "word_count": wc, "date": meta.get("date")})

    print("=== comment_target breakdown (all entries / with captured text) ===")
    for name, total in target_counts.most_common():
        print(f"  {name:25s} total={total:6d}  with_text={target_counts_with_text[name]:6d}")

    print()
    print(f"Bucket A (own posts, >= {BUCKET_A_FLOOR} words): {len(bucket_a)} survive, {len(below_floor)} below floor")
    print(f"Bucket C (comments on others' posts, >= {BUCKET_C_FLOOR} words): {len(bucket_c)}")
    print(f"Bucket B candidates (comments on own posts, >= {BUCKET_B_FLOOR} words, NOT final): {len(bucket_b_candidates)}")
    print(f"Comments pre-pruned (zero text): {len(comments_pre_pruning)}")
    print(f"Routed to Desktop review (comment_target the spec didn't anticipate, has text): {len(desktop_review)}")
    review_breakdown = Counter(r["comment_target"] for r in desktop_review)
    for name, n in review_breakdown.most_common():
        print(f"    {name:25s} {n}")

    # ---- Step 4: collision count for Bucket B candidates (report only, no merge) ----
    posts_by_day = defaultdict(list)
    for uid, r in posts_text.items():
        if uid in posts_already_pruned:
            continue
        d = post_meta.get(uid, {}).get("date")
        if d:
            posts_by_day[d].append(uid)

    zero_match, one_match, multi_match = 0, 0, 0
    for c in bucket_b_candidates:
        n = len(posts_by_day.get(c["date"], []))
        if n == 0:
            zero_match += 1
        elif n == 1:
            one_match += 1
        else:
            multi_match += 1

    print()
    print("=== Step 4: Bucket-B candidate <-> same-day post collision counts (report only, no merge built) ===")
    print(f"  exactly one same-day post (clean case): {one_match}")
    print(f"  multiple same-day posts (ambiguous):     {multi_match}")
    print(f"  zero same-day posts (no post to merge):  {zero_match}")
    print(f"  total Bucket B candidates: {len(bucket_b_candidates)}")

    if not args.execute:
        print("\n(dry run -- nothing written)")
        return

    for path, rows in [
        (OUT_BUCKET_A, bucket_a),
        (OUT_POSTS_BELOW_FLOOR, below_floor),
        (OUT_BUCKET_B_CANDIDATES, bucket_b_candidates),
        (OUT_BUCKET_C, bucket_c),
        (OUT_COMMENTS_PRE_PRUNING, comments_pre_pruning),
        (OUT_DESKTOP_REVIEW, desktop_review),
    ]:
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    main()

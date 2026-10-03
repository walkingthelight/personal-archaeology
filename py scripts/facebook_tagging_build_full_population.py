#!/usr/bin/env python3
"""Builds the full (non-sampled) population for the Facebook Cataloguing
tagging+drafting pass, per `Facebook Cataloguing — Tagging Pass — Spec for
Code.md` §4: every unit in Bucket A + Bucket B + Bucket C, joined against
its mojibake-fixed text. Same row shape as
facebook_tagging_select_prototype.py's output so
facebook_tagging_build_requests.py works unchanged against either file.

Output: Excavation Tools/facebook_tagging/facebook_tagging_full_population.jsonl
  {uid, corpus, bucket, word_count, date, text}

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
OUT_PATH = OUT_DIR / "facebook_tagging_full_population.jsonl"

BUCKET_A = ARCHIVE_INDEX / "facebook_posts_bucket_a.jsonl"
BUCKET_B = ARCHIVE_INDEX / "facebook_comments_bucket_b_candidates.jsonl"
BUCKET_C = ARCHIVE_INDEX / "facebook_comments_bucket_c.jsonl"
POSTS_TEXT = ARCHIVE_INDEX / "facebook_text_extracted.jsonl"
COMMENTS_TEXT = ARCHIVE_INDEX / "facebook_comments_text_extracted.jsonl"


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def main():
    bucket_a = load_jsonl(BUCKET_A)
    bucket_b = load_jsonl(BUCKET_B)
    bucket_c = load_jsonl(BUCKET_C)
    posts_text = {r["uid"]: r["text"] for r in load_jsonl(POSTS_TEXT)}
    comments_text = {r["uid"]: r["text"] for r in load_jsonl(COMMENTS_TEXT)}

    units = []
    missing_text = []
    for r in bucket_a:
        t = posts_text.get(r["uid"])
        if t is None:
            missing_text.append(r["uid"])
            continue
        units.append({"uid": r["uid"], "corpus": "facebook_post", "bucket": "A",
                       "word_count": r["word_count"], "date": r["date"], "text": t})
    for r in bucket_b:
        t = comments_text.get(r["uid"])
        if t is None:
            missing_text.append(r["uid"])
            continue
        units.append({"uid": r["uid"], "corpus": "facebook_comment_own", "bucket": "B",
                       "word_count": r["word_count"], "date": r["date"], "text": t})
    for r in bucket_c:
        t = comments_text.get(r["uid"])
        if t is None:
            missing_text.append(r["uid"])
            continue
        units.append({"uid": r["uid"], "corpus": "facebook_comment_other", "bucket": "C",
                       "word_count": r["word_count"], "date": r["date"], "text": t})

    print(f"Bucket A: {sum(1 for u in units if u['bucket']=='A')} of {len(bucket_a)}")
    print(f"Bucket B: {sum(1 for u in units if u['bucket']=='B')} of {len(bucket_b)}")
    print(f"Bucket C: {sum(1 for u in units if u['bucket']=='C')} of {len(bucket_c)}")
    print(f"Total units: {len(units)}")
    if missing_text:
        print(f"WARNING: {len(missing_text)} uids had no matching text row: {missing_text[:10]}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for u in units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()

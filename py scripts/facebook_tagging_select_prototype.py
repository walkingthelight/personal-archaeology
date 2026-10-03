#!/usr/bin/env python3
"""§8 of `Facebook Cataloguing — Tagging Pass — Spec for Code.md`: builds the
20-30 unit stratified prototype sample before any full run.

Draws from all three buckets (not just Bucket A), stratified by word-count
quantile within each bucket so the sample spans short/medium/long units, and
deliberately includes a few #lyrics/#poem/#song-hashtag posts to sanity-check
the Poetry-Lyrics tag specifically (§8's explicit ask) — found by scanning
Bucket A's fixed text for those hashtags directly, not assumed to exist.

`corpus` per unit is derived from which bucket file it came from: Bucket A
-> facebook_post, Bucket B -> facebook_comment_own, Bucket C ->
facebook_comment_other -- matching the enum in the spec's §7 aggregation.

Fixed random seed for reproducibility. Output includes the actual (fixed)
text so the prototype request-builder doesn't need to re-join against the
full corpus.

Output: Excavation Tools/facebook_tagging/facebook_tagging_prototype_population.jsonl
  {uid, corpus, bucket, word_count, date, text, hashtag_sample}

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import random
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index"
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_tagging"
OUT_PATH = OUT_DIR / "facebook_tagging_prototype_population.jsonl"

BUCKET_A = ARCHIVE_INDEX / "facebook_posts_bucket_a.jsonl"
BUCKET_B = ARCHIVE_INDEX / "facebook_comments_bucket_b_candidates.jsonl"
BUCKET_C = ARCHIVE_INDEX / "facebook_comments_bucket_c.jsonl"
POSTS_TEXT = ARCHIVE_INDEX / "facebook_text_extracted.jsonl"
COMMENTS_TEXT = ARCHIVE_INDEX / "facebook_comments_text_extracted.jsonl"

HASHTAG_RE = re.compile(r"#(lyrics|poem|poetry|song)\b", re.IGNORECASE)

SEED = 20260919


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def stratified_pick(rows, n, rng):
    """Sort by word_count, split into n roughly-equal quantile bins, pick one
    random row per bin -- spans the word-count range rather than clustering
    around the median the way plain random sampling tends to."""
    if n <= 0 or not rows:
        return []
    ordered = sorted(rows, key=lambda r: r["word_count"])
    n = min(n, len(ordered))
    bin_size = len(ordered) / n
    picks = []
    for i in range(n):
        lo = int(i * bin_size)
        hi = int((i + 1) * bin_size) if i < n - 1 else len(ordered)
        picks.append(rng.choice(ordered[lo:hi]))
    return picks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-a", type=int, default=15)
    ap.add_argument("--n-b", type=int, default=4)
    ap.add_argument("--n-c", type=int, default=4)
    ap.add_argument("--n-hashtag", type=int, default=3)
    args = ap.parse_args()

    rng = random.Random(SEED)

    bucket_a = load_jsonl(BUCKET_A)
    bucket_b = load_jsonl(BUCKET_B)
    bucket_c = load_jsonl(BUCKET_C)
    posts_text = {r["uid"]: r["text"] for r in load_jsonl(POSTS_TEXT)}
    comments_text = {r["uid"]: r["text"] for r in load_jsonl(COMMENTS_TEXT)}

    hashtag_units = [r for r in bucket_a if HASHTAG_RE.search(posts_text.get(r["uid"], ""))]
    hashtag_picks = rng.sample(hashtag_units, min(args.n_hashtag, len(hashtag_units)))
    hashtag_uids = {r["uid"] for r in hashtag_picks}

    bucket_a_pool = [r for r in bucket_a if r["uid"] not in hashtag_uids]
    a_picks = stratified_pick(bucket_a_pool, args.n_a - len(hashtag_picks), rng)
    b_picks = stratified_pick(bucket_b, args.n_b, rng)
    c_picks = stratified_pick(bucket_c, args.n_c, rng)

    units = []
    for r in hashtag_picks + a_picks:
        units.append({
            "uid": r["uid"], "corpus": "facebook_post", "bucket": "A",
            "word_count": r["word_count"], "date": r["date"],
            "text": posts_text[r["uid"]], "hashtag_sample": r["uid"] in hashtag_uids,
        })
    for r in b_picks:
        units.append({
            "uid": r["uid"], "corpus": "facebook_comment_own", "bucket": "B",
            "word_count": r["word_count"], "date": r["date"],
            "text": comments_text[r["uid"]], "hashtag_sample": False,
        })
    for r in c_picks:
        units.append({
            "uid": r["uid"], "corpus": "facebook_comment_other", "bucket": "C",
            "word_count": r["word_count"], "date": r["date"],
            "text": comments_text[r["uid"]], "hashtag_sample": False,
        })

    print(f"Selected {len(units)} units:")
    print(f"  Bucket A: {sum(1 for u in units if u['bucket']=='A')} ({sum(1 for u in units if u['hashtag_sample'])} hashtag-flagged)")
    print(f"  Bucket B: {sum(1 for u in units if u['bucket']=='B')}")
    print(f"  Bucket C: {sum(1 for u in units if u['bucket']=='C')}")
    wcs = sorted(u["word_count"] for u in units)
    print(f"  word_count range: {wcs[0]}-{wcs[-1]}, median {wcs[len(wcs)//2]}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for u in units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()

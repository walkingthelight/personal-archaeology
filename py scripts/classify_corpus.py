#!/usr/bin/env python3
"""Corpus triage: classify every post as worth sending to the API for prose-
cleaning, or not - to cut cost and noise before rebuilding the pipeline.

Not a semantic judgment ("is this well-written") - a structural one ("is
there a meaningful block of prose here, or is this mostly markup/links/
images"). Two independent signals per post:

  - prose_words: word count AFTER stripping all HTML tags and decoding
    entities (the real, editable text - not raw body length).
  - tag_density: HTML tag characters as a fraction of total body length.
    High density = embed/link/image-heavy, low prose-to-markup ratio.

Buckets:
  - essay:      prose_words >= MIN_ESSAY_WORDS and tag_density < MAX_TAG_DENSITY
  - mixed:      has real prose AND heavy markup (needs HTML extraction before
                sending - the case that broke 641171/322550/613753)
  - image_post: prose_words < MIN_PROSE_WORDS regardless of tag density
                (nothing worth editing even if there's no markup at all -
                catches 125529/112301/234993-style short posts too, though
                those need a different lens - see below)
  - trivial:    prose_words < MIN_PROSE_WORDS and tag_density high (pure
                embed/link dump, e.g. photo posts, the classic "image post")

Usage:
    ./venv/bin/python classify_corpus.py
    ./venv/bin/python classify_corpus.py --min-essay-words 30 --max-tag-density 0.15

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import argparse
import html
import json
import re
import statistics
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

SOURCE_DIR = paths.WORKING_FOLDER / "JSON Work" / "livejournal_export" / "posts-json"
OUTPUT_PATH = paths.WORKING_FOLDER / "JSON Work" / "prose_clean" / "corpus_classification.json"
TAG_RE = re.compile(r'<[^>]+>')
WHITESPACE_RE = re.compile(r'\s+')


def prose_word_count(raw_body):
    if not raw_body:
        return 0, ''
    text = TAG_RE.sub(' ', raw_body)
    text = html.unescape(text)
    text = WHITESPACE_RE.sub(' ', text).strip()
    return (len(text.split()) if text else 0), text


def tag_density(raw_body):
    if not raw_body:
        return 0.0
    tag_chars = sum(len(m.group(0)) for m in TAG_RE.finditer(raw_body))
    return tag_chars / len(raw_body)


def classify(prose_words, density, min_prose_words, min_essay_words, max_tag_density):
    if prose_words < min_prose_words:
        return "trivial" if density >= max_tag_density else "image_post"
    if prose_words >= min_essay_words and density < max_tag_density:
        return "essay"
    return "mixed"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--min-prose-words", type=int, default=15,
                         help="below this, nothing meaningful to edit regardless of markup (default 15)")
    parser.add_argument("--min-essay-words", type=int, default=40,
                         help="at/above this + low tag density, a clean 'essay' bucket (default 40)")
    parser.add_argument("--max-tag-density", type=float, default=0.12,
                         help="tag-chars/total-chars ratio above which a post counts as markup-heavy (default 0.12)")
    args = parser.parse_args()

    rows = []
    for path in sorted(SOURCE_DIR.glob('*.json')):
        if path.name == 'all.json':
            continue
        data = json.loads(path.read_text(encoding='utf-8'))
        post = data.get('post', {})
        body = post.get('body') or ''

        pw, prose_text = prose_word_count(body)
        density = tag_density(body)
        bucket = classify(pw, density, args.min_prose_words, args.min_essay_words, args.max_tag_density)

        rows.append({
            "id": data.get("id"),
            "file": path.name,
            "subject": post.get("subject", ""),
            "date": post.get("date", ""),
            "raw_chars": len(body),
            "prose_words": pw,
            "tag_density": round(density, 4),
            "bucket": bucket,
        })

    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    n = len(rows)
    print(f"Classified {n} posts. Wrote {OUTPUT_PATH}\n")

    from collections import Counter
    counts = Counter(r["bucket"] for r in rows)
    for bucket in ("essay", "mixed", "image_post", "trivial"):
        c = counts.get(bucket, 0)
        print(f"  {bucket:12s}: {c:5d}  ({c/n:.1%})")

    print()
    words = [r["prose_words"] for r in rows]
    print("Prose word-count distribution (post body, tags stripped):")
    print(f"  mean={statistics.mean(words):.0f}  median={statistics.median(words):.0f}")
    for thresh in (10, 25, 50, 100, 250, 500, 1000):
        n_over = sum(1 for w in words if w >= thresh)
        print(f"  >= {thresh:5d} words: {n_over:5d}  ({n_over/n:.1%})")

    print()
    densities = [r["tag_density"] for r in rows if r["prose_words"] > 0]
    print(f"Tag density (markup chars / total chars) among posts with any prose:")
    print(f"  mean={statistics.mean(densities):.3f}  median={statistics.median(densities):.3f}")
    for thresh in (0.05, 0.12, 0.25, 0.5):
        n_over = sum(1 for d in densities if d >= thresh)
        print(f"  >= {thresh}: {n_over}")


if __name__ == "__main__":
    main()

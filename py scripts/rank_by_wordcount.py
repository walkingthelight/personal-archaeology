#!/usr/bin/env python3
"""Rank LiveJournal posts by actual post.body prose word count (not file size).

Strips HTML tags/entities before counting so markup and embedded images don't
inflate the count, and so near-zero-prose posts (photo dumps, Twitter/LoudTwitter
auto-posts) surface at the bottom of the ranking.

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import csv
import html
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

SOURCE_DIR = paths.WORKING_FOLDER / "JSON Work" / "livejournal_export" / "posts-json"
OUTPUT_CSV = paths.WORKING_FOLDER / "JSON Work" / "prose_clean" / "post_wordcounts.csv"
TAG_RE = re.compile(r'<[^>]+>')
WHITESPACE_RE = re.compile(r'\s+')


def clean_word_count(raw_body):
    if not raw_body:
        return 0, ''
    text = TAG_RE.sub(' ', raw_body)
    text = html.unescape(text)
    text = WHITESPACE_RE.sub(' ', text).strip()
    word_count = len(text.split()) if text else 0
    return word_count, text


def main():
    rows = []

    for path in sorted(SOURCE_DIR.glob('*.json')):
        if path.name == 'all.json':
            continue

        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        post = data.get('post', {})
        body = post.get('body') or ''
        word_count, clean_text = clean_word_count(body)

        rows.append({
            'id': data.get('id'),
            'filename': path.name,
            'subject': post.get('subject', ''),
            'date': post.get('date', ''),
            'word_count': word_count,
            'raw_char_count': len(body),
            'file_size_bytes': path.stat().st_size,
        })

    rows.sort(key=lambda r: r['word_count'], reverse=True)

    with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    word_counts = [r['word_count'] for r in rows]
    n = len(word_counts)
    total_words = sum(word_counts)
    zero_count = sum(1 for w in word_counts if w == 0)
    under_20 = sum(1 for w in word_counts if 0 < w < 20)

    sorted_wc = sorted(word_counts)
    median = sorted_wc[n // 2]
    p90 = sorted_wc[int(n * 0.90)]
    p99 = sorted_wc[int(n * 0.99)]

    print(f'Total posts: {n}')
    print(f'Total prose words (post.body only): {total_words:,}')
    print(f'Mean words/post: {total_words / n:.1f}')
    print(f'Median words/post: {median}')
    print(f'90th percentile: {p90}')
    print(f'99th percentile: {p99}')
    print(f'Posts with 0 words (pure media/no extractable text): {zero_count}')
    print(f'Posts with 1-19 words (likely media dump / link-only): {under_20}')
    print()
    print('=== TOP 15 LONGEST (candidates for long-prose test) ===')
    for r in rows[:15]:
        print(f"  {r['word_count']:>6} words  {r['filename']:>14}  {r['date']:<20} {r['subject'][:60]}")
    print()
    print('=== BOTTOM 15 SHORTEST (candidates for media-only / nothing-to-clean test) ===')
    for r in rows[-15:]:
        print(f"  {r['word_count']:>6} words  {r['filename']:>14}  {r['date']:<20} {r['subject'][:60]}")

    print()
    print('=== Known outlier files from PROJECT_BRIEF.md (sanity check) ===')
    known = {'1321047.json', '322550.json', '570660.json', '641171.json',
             '1350169.json', '613753.json', '234702.json', '631391.json',
             '1306676.json', '226044.json'}
    for r in rows:
        if r['filename'] in known:
            print(f"  {r['filename']:>14}  body_words={r['word_count']:>5}  file_size={r['file_size_bytes']:>7,}B")


if __name__ == '__main__':
    main()

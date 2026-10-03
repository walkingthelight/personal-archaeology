#!/usr/bin/env python3
"""Audit cleaned/flagged output against source — corpus-wide QA pass.

Leverages the fact everything is structured JSON: for every processed file,
compares clean_text against the original body/comments and flags patterns
worth a human look, rather than trusting per-file spot checks at archive scale.

Checks:
- Em dash introduction (style guide Section 4 violation)
- Compression ratio outliers (very low = possible silent content drop like the
  613753.json checklist incident; very high = possible over-compression)
- HTML tag -> markdown conversion frequency (informational, not a flag - this
  was confirmed as acceptable behavior, just tracked for visibility)
- Missing clean_text with no flag_message (script/parsing bug signature)
- Full list of flagged posts/comments for human review

Usage:
    ./venv/bin/python audit_output.py
    ./venv/bin/python audit_output.py --low-compression-threshold 0.5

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

from process_posts import SOURCE_DIR, OUTPUT_DIR, FLAGGED_DIR, is_carlos

TAG_RE = re.compile(r'<[^>]+>')
WHITESPACE_RE = re.compile(r'\s+')
MD_BOLD_RE = re.compile(r'\*\*[^*]+\*\*')
HTML_BOLD_RE = re.compile(r'<b>', re.IGNORECASE)


def word_count(text):
    if not text:
        return 0
    return len(WHITESPACE_RE.sub(' ', TAG_RE.sub(' ', html.unescape(text))).split())


def collect_carlos_comment_pairs(comments, out):
    for c in comments or []:
        if is_carlos(c) and (c.get('clean_text') is not None or c.get('clean_flag') is not None):
            out.append(c)
        collect_carlos_comment_pairs(c.get('children'), out)


def audit_item(label, orig_text, clean_text, flag_message, findings, low_thresh, high_thresh):
    orig_words = word_count(orig_text)

    if clean_text is None and flag_message is None:
        findings['bug_missing_both'].append(label)
        return
    if flag_message is not None:
        findings['flagged'].append((label, flag_message))
        return

    clean_words = word_count(clean_text)
    orig_dashes = (orig_text or '').count('—')
    clean_dashes = (clean_text or '').count('—')
    if clean_dashes > orig_dashes:
        findings['em_dash_introduced'].append((label, orig_dashes, clean_dashes))

    if orig_words == 0:
        return

    ratio = clean_words / orig_words
    findings['ratios'].append(ratio)

    if ratio < low_thresh:
        findings['low_compression'].append((label, orig_words, clean_words, round(ratio, 3)))
    elif ratio > high_thresh:
        findings['high_expansion'].append((label, orig_words, clean_words, round(ratio, 3)))

    orig_html_b = len(HTML_BOLD_RE.findall(orig_text or ''))
    clean_md_b = len(MD_BOLD_RE.findall(clean_text or ''))
    if orig_html_b > 0 and clean_md_b > 0:
        findings['html_to_md_conversions'] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--low-compression-threshold", type=float, default=0.5,
                         help="flag posts where clean_text is below this fraction of original word count (default 0.5)")
    parser.add_argument("--high-expansion-threshold", type=float, default=1.15,
                         help="flag posts where clean_text exceeds this fraction of original word count (default 1.15)")
    args = parser.parse_args()

    findings = {
        'flagged': [],
        'em_dash_introduced': [],
        'low_compression': [],
        'high_expansion': [],
        'bug_missing_both': [],
        'ratios': [],
        'html_to_md_conversions': 0,
    }

    processed_dirs = [(OUTPUT_DIR, 'cleaned'), (FLAGGED_DIR, 'flagged')]
    n_files = 0

    for directory, _label in processed_dirs:
        if not directory.exists():
            continue
        for path in sorted(directory.glob('*.json')):
            n_files += 1
            data = json.loads(path.read_text(encoding='utf-8'))
            post = data['post']

            audit_item(
                f"{path.name}:post", post.get('body'), post.get('clean_text'),
                post.get('clean_flag'), findings,
                args.low_compression_threshold, args.high_expansion_threshold,
            )

            carlos_comments = []
            collect_carlos_comment_pairs(data.get('comments'), carlos_comments)
            for c in carlos_comments:
                audit_item(
                    f"{path.name}:comment:{c.get('id')}", c.get('body'), c.get('clean_text'),
                    c.get('clean_flag'), findings,
                    args.low_compression_threshold, args.high_expansion_threshold,
                )

    print(f"=== Audit over {n_files} processed file(s) ===\n")

    if findings['ratios']:
        r = findings['ratios']
        print(f"Compression ratio (clean_words / orig_words) over {len(r)} item(s):")
        print(f"  mean={statistics.mean(r):.3f}  median={statistics.median(r):.3f}  "
              f"min={min(r):.3f}  max={max(r):.3f}")
        print()

    print(f"HTML <b> -> markdown ** conversions observed: {findings['html_to_md_conversions']}")
    print()

    if findings['bug_missing_both']:
        print(f"*** BUG SIGNATURE: {len(findings['bug_missing_both'])} item(s) with neither "
              f"clean_text nor flag_message - investigate: ***")
        for label in findings['bug_missing_both'][:20]:
            print(f"  {label}")
        print()

    if findings['em_dash_introduced']:
        print(f"Em dashes introduced (style guide violation): {len(findings['em_dash_introduced'])} item(s)")
        for label, o, c in findings['em_dash_introduced'][:20]:
            print(f"  {label}: {o} -> {c}")
        if len(findings['em_dash_introduced']) > 20:
            print(f"  ...and {len(findings['em_dash_introduced']) - 20} more")
        print()
    else:
        print("Em dashes introduced: none found.\n")

    if findings['low_compression']:
        print(f"Low compression (< {args.low_compression_threshold:.0%} of original words) - "
              f"possible silent content drop, review these: {len(findings['low_compression'])} item(s)")
        for label, ow, cw, ratio in sorted(findings['low_compression'], key=lambda x: x[3])[:30]:
            print(f"  {label}: {ow} -> {cw} words (ratio {ratio})")
        if len(findings['low_compression']) > 30:
            print(f"  ...and {len(findings['low_compression']) - 30} more")
        print()

    if findings['high_expansion']:
        print(f"High expansion (> {args.high_expansion_threshold:.0%} of original words): "
              f"{len(findings['high_expansion'])} item(s)")
        for label, ow, cw, ratio in sorted(findings['high_expansion'], key=lambda x: -x[3])[:20]:
            print(f"  {label}: {ow} -> {cw} words (ratio {ratio})")
        print()

    if findings['flagged']:
        print(f"Flagged items requiring human review: {len(findings['flagged'])}")
        for label, msg in findings['flagged']:
            print(f"  {label}: {msg[:150]}")
        print()
    else:
        print("Flagged items: none.\n")


if __name__ == "__main__":
    main()

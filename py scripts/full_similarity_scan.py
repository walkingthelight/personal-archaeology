#!/usr/bin/env python3
"""Full-corpus similarity scoring: compute a sequence-similarity ratio between
every original and clean_text pair (posts and Carlos's own comments), not just
the ones that tripped the block-size heuristic in diff_audit.py. A low ratio
means the clean_text bears little resemblance to the source - the strongest
available signal for total/near-total fabrication, independent of length.

Writes a JSON report (review_data.json) with one entry per item, sorted by
risk (lowest similarity first), for use by the review interface.

Usage:
    ./venv/bin/python full_similarity_scan.py

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import difflib
import html as html_lib
import json
import math

from process_posts import (
    SOURCE_DIR, OUTPUT_DIR, FLAGGED_DIR, clean_html_preview,
    is_carlos, collect_carlos_comments,
)


def decode_entities(text):
    """Decode HTML entities (&quot; etc.) for display, without stripping tags -
    tags stay visible since they're informative for reviewing structural-block
    handling (lists, tables)."""
    return html_lib.unescape(text) if text else text

REPORT_PATH = "review_data.json"


def word_list(text):
    return clean_html_preview(text or '').split()


def main():
    items = []
    n_files = 0

    for directory, dir_label in ((OUTPUT_DIR, 'output'), (FLAGGED_DIR, 'flagged')):
        if not directory.exists():
            continue
        for path in sorted(directory.glob('*.json')):
            src_path = SOURCE_DIR / path.name
            if not src_path.exists():
                continue
            n_files += 1
            src_data = json.loads(src_path.read_text(encoding='utf-8'))
            out_data = json.loads(path.read_text(encoding='utf-8'))

            entries = [("post", None, decode_entities(src_data['post'].get('subject', '')),
                        src_data['post'].get('body'),
                        out_data['post'].get('clean_text'),
                        out_data['post'].get('clean_flag'))]

            src_carlos = []
            collect_carlos_comments(src_data.get('comments'), src_carlos)
            out_by_id = {}

            def index_out(comments):
                for c in comments or []:
                    if is_carlos(c):
                        out_by_id[c['id']] = c
                    index_out(c.get('children'))
            index_out(out_data.get('comments'))

            for c in src_carlos:
                oc = out_by_id.get(c['id'])
                entries.append((
                    "comment", c['id'], '',
                    c.get('body'),
                    oc.get('clean_text') if oc else None,
                    oc.get('clean_flag') if oc else "MISSING FROM OUTPUT",
                ))

            for kind, cid, subject, orig, clean, flag in entries:
                ow = word_list(orig)
                cw = word_list(clean) if clean is not None else []

                if clean is None:
                    ratio = None  # flagged or missing - not diffable
                elif not ow and not cw:
                    ratio = 1.0
                else:
                    ratio = difflib.SequenceMatcher(None, ow, cw).ratio()

                items.append({
                    "file": path.name,
                    "dir": dir_label,
                    "kind": kind,
                    "comment_id": cid,
                    "subject": subject,
                    "orig": decode_entities(orig),
                    "clean": decode_entities(clean),
                    "flag": flag,
                    "orig_words": len(ow),
                    "clean_words": len(cw),
                    "similarity": ratio,
                })

    # Weighted risk score: dissimilarity weighted by content substantiality
    # (log-dampened so long posts don't totally dominate, short items are
    # de-prioritized since near-zero similarity on a 1-word item is just noise).
    for item in items:
        if item["similarity"] is None:
            item["risk"] = None
        else:
            weight = math.log2(max(item["orig_words"], item["clean_words"], 1) + 1)
            item["risk"] = (1 - item["similarity"]) * weight

    # sort: highest risk first, flagged/missing items after, identical pairs last
    def sort_key(item):
        r = item["similarity"]
        if r is None:
            return (2, 0)
        if r >= 1.0:
            return (1, 0)
        return (0, -item["risk"])

    items.sort(key=sort_key)

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False)

    diffable = [i for i in items if i["similarity"] is not None]
    ratios = [i["similarity"] for i in diffable]

    print(f"Scanned {n_files} files, {len(items)} total items ({len(diffable)} diffable, "
          f"{len(items) - len(diffable)} flagged/missing).")
    print(f"Wrote {REPORT_PATH}")
    print()
    for thresh in (0.1, 0.3, 0.5, 0.7, 0.9):
        n = sum(1 for r in ratios if r < thresh)
        print(f"  similarity < {thresh}: {n} item(s)")


if __name__ == "__main__":
    main()

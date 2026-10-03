#!/usr/bin/env python3
"""Word-level diff audit: find large contiguous insertions (possible fabricated
content) or deletions across every processed post/comment in the corpus.

Not semantic - purely structural. Legitimate light editing produces many small,
scattered word-level changes; fabrication produces one large contiguous block of
new words with no counterpart in the original. Flags items whose single largest
insert or delete block exceeds the threshold for human review.

Usage:
    ./venv/bin/python diff_audit.py
    ./venv/bin/python diff_audit.py --insert-threshold 10 --delete-threshold 15

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import argparse
import difflib
import json

from process_posts import (
    SOURCE_DIR, OUTPUT_DIR, FLAGGED_DIR, clean_html_preview,
    is_carlos, collect_carlos_comments,
)


def word_list(text):
    return clean_html_preview(text or '').split()


def diff_stats(orig_words, clean_words):
    sm = difflib.SequenceMatcher(None, orig_words, clean_words, autojunk=False)
    max_insert, max_insert_text = 0, ''
    max_delete, max_delete_text = 0, ''

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ('insert', 'replace'):
            size = j2 - j1
            if size > max_insert:
                max_insert = size
                max_insert_text = ' '.join(clean_words[j1:j2])
        if tag in ('delete', 'replace'):
            size = i2 - i1
            if size > max_delete:
                max_delete = size
                max_delete_text = ' '.join(orig_words[i1:i2])

    return max_insert, max_insert_text, max_delete, max_delete_text


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--insert-threshold", type=int, default=8,
                         help="flag items whose largest contiguous insertion exceeds this many words (default 8)")
    parser.add_argument("--delete-threshold", type=int, default=15,
                         help="flag items whose largest contiguous deletion exceeds this many words (default 15)")
    args = parser.parse_args()

    n_checked = 0
    insert_flags = []
    delete_flags = []

    for directory in (OUTPUT_DIR, FLAGGED_DIR):
        if not directory.exists():
            continue
        for path in sorted(directory.glob('*.json')):
            src_path = SOURCE_DIR / path.name
            if not src_path.exists():
                continue
            src_data = json.loads(src_path.read_text(encoding='utf-8'))
            out_data = json.loads(path.read_text(encoding='utf-8'))

            items = [("post", src_data['post'].get('body'), out_data['post'].get('clean_text'))]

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
                if oc is not None:
                    items.append((f"comment:{c['id']}", c.get('body'), oc.get('clean_text')))

            for label, orig, clean in items:
                if clean is None:
                    continue  # flagged or missing - not a diffable clean
                n_checked += 1
                orig_w = word_list(orig)
                clean_w = word_list(clean)
                if not orig_w and not clean_w:
                    continue

                max_ins, ins_text, max_del, del_text = diff_stats(orig_w, clean_w)

                if max_ins >= args.insert_threshold:
                    insert_flags.append((path.name, label, max_ins, ins_text))
                if max_del >= args.delete_threshold:
                    delete_flags.append((path.name, label, max_del, del_text))

    print(f"Checked {n_checked} post/comment item(s).\n")

    print(f"=== Large insertions (>= {args.insert_threshold} contiguous new words) - possible fabrication: "
          f"{len(insert_flags)} ===")
    for fn, label, size, text in sorted(insert_flags, key=lambda x: -x[2]):
        print(f"  {fn}:{label} (+{size} words): {text[:200]}")
    print()

    print(f"=== Large deletions (>= {args.delete_threshold} contiguous dropped words) - possible unwanted removal: "
          f"{len(delete_flags)} ===")
    for fn, label, size, text in sorted(delete_flags, key=lambda x: -x[2]):
        print(f"  {fn}:{label} (-{size} words): {text[:200]}")


if __name__ == "__main__":
    main()

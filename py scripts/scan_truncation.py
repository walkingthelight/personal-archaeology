#!/usr/bin/env python3
"""Retroactive scan: find already-written output/flagged files where a Carlos
comment present in the source has neither clean_text nor clean_flag in the
output - the silent-truncation signature found in 570660.json. This checks
files written before validate_sections() existed.

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import json
from pathlib import Path

from process_posts import SOURCE_DIR, OUTPUT_DIR, FLAGGED_DIR, is_carlos, collect_carlos_comments

affected = []
n_checked = 0

for directory in (OUTPUT_DIR, FLAGGED_DIR):
    if not directory.exists():
        continue
    for out_path in sorted(directory.glob('*.json')):
        n_checked += 1
        src_path = SOURCE_DIR / out_path.name
        if not src_path.exists():
            continue

        src_data = json.loads(src_path.read_text(encoding='utf-8'))
        out_data = json.loads(out_path.read_text(encoding='utf-8'))

        src_carlos = []
        collect_carlos_comments(src_data.get('comments'), src_carlos)
        if not src_carlos:
            continue

        out_by_id = {}

        def index_out(comments):
            for c in comments or []:
                if is_carlos(c):
                    out_by_id[c['id']] = c
                index_out(c.get('children'))

        index_out(out_data.get('comments'))

        missing_ids = []
        for c in src_carlos:
            oc = out_by_id.get(c['id'])
            if oc is None or (oc.get('clean_text') is None and oc.get('clean_flag') is None):
                missing_ids.append(c['id'])

        # also check post itself
        post_missing = (out_data['post'].get('clean_text') is None
                         and out_data['post'].get('clean_flag') is None)

        if missing_ids or post_missing:
            affected.append((out_path.name, post_missing, missing_ids, len(src_carlos)))

print(f"Checked {n_checked} processed files.")
print(f"Affected by silent truncation/missing sections: {len(affected)}\n")
for fn, post_missing, missing_ids, total_carlos in affected:
    print(f"  {fn}: post_missing={post_missing}, missing_comments={missing_ids} (of {total_carlos} total)")

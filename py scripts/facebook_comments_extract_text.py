#!/usr/bin/env python3
"""Step 2 of `Facebook Comments Extraction + Population Pruning — Spec for
Code.md`: fixes the same Facebook mojibake bug already confirmed in posts
(UTF-8 decoded as Latin-1, e.g. "thereâs" for "there's")
against every comment entry in `comments.json` that has captured text.

Verified before running for real, not assumed from the posts corpus's clean
result: a full-corpus scan found all 3,872 non-ASCII comment entries
round-trip cleanly and change under the fix (0 no-ops, 0 failures) --
confirmed-consistent for this file too, same discipline as
`facebook_extract_text.py` used for posts.

Scope: every entry in `comments_v2` with non-empty joined comment text
(9,820 of 9,974 entries have a `data` array at all; 2 pairs collapse to a
shared UID as genuine exact duplicates, same as mint_source_uids.py's
`mint_facebook_comments()`). Population-rule filtering (word-count floors,
own-post vs. other's-post bucketing) is Step 3, not this script. Never
touches Raw Source Data.

Output: Archive Index/facebook_comments_text_extracted.jsonl
  {uid, text_raw, text, mojibake_fixed}

Dry-run by default; --execute to write.

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import hashlib
import json
import uuid
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
OUT_PATH = ARCHAEOLOGY / "Archive" / "Archive Index" / "facebook_comments_text_extracted.jsonl"

FACEBOOK_COMMENTS_PATH = (
    ARCHAEOLOGY / "Archive" / "Raw Source Data" / "Facebook Data" / "FB Export 2026.09.19"
    / "facebook-paladincub-2026-09-19-6VhW6RBO" / "your_facebook_activity"
    / "comments_and_reactions" / "comments.json"
)

# Same fixed namespace as mint_source_uids.py -- must match to reproduce
# the exact UIDs already minted for this corpus.
UID_NAMESPACE = uuid.UUID("d3b8a4c2-6f1e-4a9d-9c3b-7e2f5a1d8b6c")


def sha256_text(s):
    return hashlib.sha256((s or "").encode("utf-8", errors="replace")).hexdigest()


def mint(anchor):
    return str(uuid.uuid5(UID_NAMESPACE, anchor))


def fix_mojibake(text):
    try:
        fixed = text.encode("latin1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text, False
    return fixed, True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    data = json.loads(FACEBOOK_COMMENTS_PATH.read_text(encoding="utf-8"))

    rows = {}
    unchanged = 0
    fixed_count = 0
    fix_failed = 0
    skipped_empty = 0
    for item in data["comments_v2"]:
        texts = []
        for d in item.get("data") or []:
            c = d.get("comment") or {}
            texts.append(c.get("comment", ""))
        text_raw = "".join(texts)
        if not text_raw:
            skipped_empty += 1
            continue
        record_hash = sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False))
        uid = mint(f"facebook_comment:sha256:{record_hash}")
        text, ok = fix_mojibake(text_raw)
        if not ok:
            fix_failed += 1
        elif text != text_raw:
            fixed_count += 1
        else:
            unchanged += 1
        rows[uid] = {"uid": uid, "text_raw": text_raw, "text": text, "mojibake_fixed": ok}

    print(f"Rows built: {len(rows)} (skipped {skipped_empty} zero-text entries)")
    print(f"  text changed by mojibake fix: {fixed_count}")
    print(f"  round-trip succeeded, no change needed (plain ASCII): {unchanged}")
    print(f"  round-trip FAILED, kept raw text, flagged for review: {fix_failed}")

    if not args.execute:
        print("(dry run -- nothing written)")
        return

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for r in rows.values():
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()

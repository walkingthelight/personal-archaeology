#!/usr/bin/env python3
"""Extraction-phase text conversion for the Facebook corpus: fixes the
classic Facebook mojibake bug (post text is UTF-8 that got decoded as
Latin-1 somewhere in Facebook's own export pipeline, then re-encoded as
UTF-8 -- e.g. "jÃ¤ger" for "jäger") and writes a usable-text sidecar,
mirroring LJ_clean's raw_html/plain_text split (Phase 1 - Extraction.md).

Fix: text.encode("latin1").decode("utf-8"), applied only when both steps
succeed (i.e. only when the round trip is even possible) -- confirmed by a
full-corpus scan (2026-09-19) that every one of the 8,527 non-ASCII posts in
this export round-trips cleanly and changes under the fix (0 no-ops, 0
failures), so this isn't a blind heuristic being hopefully applied, it's a
verified-consistent property of this specific export. Any post where the
round trip fails anyway is left on its raw text and flagged
`mojibake_fixed: false` for a human to check, rather than silently guessing.

Scope: the same 42,610-post "surviving" set pre-pruning left behind --
i.e. facebook corpus UIDs in source_uid_index.jsonl minus the zero-text
UIDs in facebook_pre_pruning.jsonl. Never touches Raw Source Data.

Output: Archive Index/facebook_text_extracted.jsonl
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
SOURCE_UID_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index" / "source_uid_index.jsonl"
PRE_PRUNING = ARCHAEOLOGY / "Archive" / "Archive Index" / "facebook_pre_pruning.jsonl"
OUT_PATH = ARCHAEOLOGY / "Archive" / "Archive Index" / "facebook_text_extracted.jsonl"

FACEBOOK_POSTS_DIR = (
    ARCHAEOLOGY / "Archive" / "Raw Source Data" / "Facebook Data" / "FB Export 2026.09.19"
    / "facebook-paladincub-2026-09-19-6VhW6RBO" / "your_facebook_activity" / "posts"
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


def load_surviving_uids():
    facebook_uids = set()
    for line in SOURCE_UID_INDEX.open(encoding="utf-8"):
        r = json.loads(line)
        if r["corpus"] == "facebook":
            facebook_uids.add(r["uid"])
    pruned_uids = {json.loads(line)["uid"] for line in PRE_PRUNING.open(encoding="utf-8")}
    return facebook_uids - pruned_uids


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    surviving = load_surviving_uids()
    print(f"{len(surviving)} surviving facebook UIDs to extract text for")

    rows = {}
    unchanged = 0
    fixed_count = 0
    fix_failed = 0
    for jf in sorted(FACEBOOK_POSTS_DIR.glob("your_posts*.json")):
        arr = json.loads(jf.read_text(encoding="utf-8"))
        for item in arr:
            text_raw = "".join(d.get("post", "") for d in item.get("data", []))
            if not text_raw:
                continue
            record_hash = sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False))
            uid = mint(f"facebook:sha256:{record_hash}")
            if uid not in surviving:
                continue
            text, ok = fix_mojibake(text_raw)
            if not ok:
                fix_failed += 1
            elif text != text_raw:
                fixed_count += 1
            else:
                unchanged += 1
            rows[uid] = {"uid": uid, "text_raw": text_raw, "text": text, "mojibake_fixed": ok}

    print(f"Rows built: {len(rows)}")
    print(f"  text changed by mojibake fix: {fixed_count}")
    print(f"  round-trip succeeded, no change needed (plain ASCII): {unchanged}")
    print(f"  round-trip FAILED, kept raw text, flagged for review: {fix_failed}")

    missing = surviving - set(rows)
    if missing:
        print(f"WARNING: {len(missing)} surviving UIDs not found in raw posts (unexpected)")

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

#!/usr/bin/env python3
"""Extraction-phase pre-pruning for the Facebook corpus: mechanically drops
posts with zero real text (the "post" field, joined across the data[]
array, is empty -- e.g. photo/check-in/life-event posts with no caption).

Mirrors Day One's own pre-pruning (Phase 1 - Extraction.md's zero-content
drop), but persisted as an exclusion sidecar rather than folded inline into
a request-builder, since there's no Facebook Cataloguing pass yet to fold
it into. Never touches Raw Source Data or source_uid_index.jsonl -- identity
is permanent regardless of downstream triage status (Extraction's "no
judgment" principle, Phase 1 - Extraction.md). This only produces the list
of UIDs a future Cataloguing triage pass should skip.

Only considers UIDs actually present in source_uid_index.jsonl for the
facebook corpus -- i.e. posts not already collected via Day One (see
mint_source_uids.py's mint_facebook()) -- so this sidecar and the identity
index stay in lockstep.

Output: Archive Index/facebook_pre_pruning.jsonl
  {uid, reason}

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
OUT_PATH = ARCHAEOLOGY / "Archive" / "Archive Index" / "facebook_pre_pruning.jsonl"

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


def load_facebook_uids():
    uids = set()
    for line in SOURCE_UID_INDEX.open(encoding="utf-8"):
        r = json.loads(line)
        if r["corpus"] == "facebook":
            uids.add(r["uid"])
    return uids


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    facebook_uids = load_facebook_uids()
    print(f"{len(facebook_uids)} facebook UIDs in source_uid_index.jsonl")

    pruned = {}
    matched = 0
    for jf in sorted(FACEBOOK_POSTS_DIR.glob("your_posts*.json")):
        arr = json.loads(jf.read_text(encoding="utf-8"))
        for item in arr:
            text = "".join(d.get("post", "") for d in item.get("data", []))
            if text:
                continue
            record_hash = sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False))
            uid = mint(f"facebook:sha256:{record_hash}")
            if uid not in facebook_uids:
                continue  # already collected via Day One -- not part of this corpus's identity set
            matched += 1
            pruned[uid] = {"uid": uid, "reason": "zero_text"}

    print(f"Zero-text posts matched to a facebook UID: {matched}")
    print(f"Unique UIDs to prune: {len(pruned)}")
    print(f"Surviving (non-empty) facebook UIDs: {len(facebook_uids) - len(pruned)}")

    if not args.execute:
        print("(dry run -- nothing written)")
        return

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for p in pruned.values():
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()

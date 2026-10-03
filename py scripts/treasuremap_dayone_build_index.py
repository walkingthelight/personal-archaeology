#!/usr/bin/env python3
"""Stage 4 (final) of the Day One treasure-map pipeline.

Builds the final ranked treasure-map index from dayone_parsed.json +
dayone_manifest.json. Drops "none" classifications. Same primary-bucket
priority order and word-count-descending ranking as the LiveJournal index.
Carries the entry's original Day One `tags` through onto each record as
extra context — tags do not affect classification or ranking, they just ride
along for the human reviewer (see the design discussion in treasure_map/README.md).

Usage:
    ./treasuremap_dayone_build_index.py

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import json
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

OUT_DIR = paths.EXCAVATION_TOOLS / "treasure_map" / "dayone"
MANIFEST_PATH = OUT_DIR / "dayone_manifest.json"
PARSED_PATH = OUT_DIR / "dayone_parsed.json"
INDEX_PATH = OUT_DIR / "dayone_treasure_map.json"

BUCKET_PRIORITY = [
    "vignette",
    "story-idea",
    "premise",
    "character-concept",
    "essay-worthy",
    "poetry-lyrics",
]
TIER_GROUP = ("vignette", "story-idea", "premise")


def primary_bucket(labels):
    labels_set = set(labels)
    for b in TIER_GROUP:
        if b in labels_set:
            return b
    for b in BUCKET_PRIORITY:
        if b in labels_set:
            return b
    return None


def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed = json.loads(PARSED_PATH.read_text(encoding="utf-8"))["parsed"]

    records = []
    for custom_id, entry in manifest.items():
        block = parsed.get(custom_id)
        if not block or not block.get("classification"):
            continue
        records.append({
            "source": "Journal.json",
            "entry_id": entry["entry_id"],
            "date": entry["date"],
            "tags": entry.get("tags"),
            "classification": block["classification"],
            "primary_bucket": primary_bucket(block["classification"]),
            "excerpt": block["excerpt"],
            "rationale": block["rationale"],
            "word_count": entry["word_count"],
        })

    bucket_order = {b: i for i, b in enumerate(BUCKET_PRIORITY)}
    records.sort(key=lambda r: (bucket_order[r["primary_bucket"]], -r["word_count"]))

    INDEX_PATH.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    counts = Counter(r["primary_bucket"] for r in records)
    print(f"Total hits: {len(records)}")
    for b in BUCKET_PRIORITY:
        print(f"  {b}: {counts.get(b, 0)}")
    print(f"Wrote {INDEX_PATH}")


if __name__ == "__main__":
    main()

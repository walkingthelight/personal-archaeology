#!/usr/bin/env python3
"""Stage 4 (final) of the LiveJournal "treasure map" pipeline.

Builds the final ranked treasure-map index from treasuremap_parsed.json +
treasuremap_manifest.json. Drops "none" classifications. Computes each
record's primary_bucket via the priority order agreed for this project:
vignette > story-idea > premise (the "how developed" axis — use the highest
tier present), falling through to character-concept > essay-worthy >
poetry-lyrics for records that only carry those independent tags. Sorts by
(bucket order, word count descending) per the project's ranking decision.

Output is a flat JSON array — one record per scored unit (post or comment),
not per source file — deliberately not written back into the source
LiveJournal files (see Making_Treasure_Maps.md discussion on this point).

Usage:
    ./treasuremap_build_index.py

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

OUT_DIR = paths.EXCAVATION_TOOLS / "treasure_map"
MANIFEST_PATH = OUT_DIR / "treasuremap_manifest.json"
PARSED_PATH = OUT_DIR / "treasuremap_parsed.json"
INDEX_PATH = OUT_DIR / "treasure_map.json"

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


def make_record(post_id, comment_id, date, block, word_count):
    return {
        "source": f"{post_id}.json",
        "post_id": post_id,
        "comment_id": comment_id,
        "date": date,
        "classification": block["classification"],
        "primary_bucket": primary_bucket(block["classification"]),
        "excerpt": block["excerpt"],
        "rationale": block["rationale"],
        "word_count": word_count,
    }


def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed = json.loads(PARSED_PATH.read_text(encoding="utf-8"))["parsed"]

    records = []
    for custom_id, entry in manifest.items():
        blocks = parsed.get(custom_id, {})

        if not entry["post_context_only"]:
            block = blocks.get(f"POST:{entry['post_id']}")
            if block and block["classification"]:
                records.append(
                    make_record(entry["post_id"], None, entry["post_date"], block, entry["post_word_count"])
                )

        for c in entry["comments"]:
            block = blocks.get(f"COMMENT:{c['comment_id']}")
            if block and block["classification"]:
                records.append(
                    make_record(entry["post_id"], c["comment_id"], c["date"], block, c["word_count"])
                )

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

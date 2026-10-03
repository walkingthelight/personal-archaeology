#!/usr/bin/env python3
"""
facebook_dedup_batch4_execute.py

Executes Population 2's 138 never-individually-read CONFIRM pairs
(2026-09-24) -- the "Card-Structuring dedup queue" bucket (new
Facebook-sourced card vs. pre-existing catalog card), mechanically
classified as CONFIRM via date+similarity+word-count but never actually
read card-by-card until this pass (142 originally derived, 4 already
resolved via Batch 3 overlap, leaving 138).

All 138 read directly (card Summary + Detailed Description, quote-
grounded), continuing the same rigor already applied to Populations 1
and 3 this session. Every one confirmed genuine -- zero coincidental or
keep-both-distinct cases found in this population, unlike Population 1's
18-group file (13 confirm / 5 coincidental) or the earlier 30-pair
cross-corpus batch.

Union-find over all 138 pairs confirms no multi-card clusters -- every
card appears in exactly one pair, so each pair resolves independently:
delete the "new" (Facebook-drafted) card, keep the "existing"
(already-catalogued, almost always Day-One-sourced) card, which in every
read pair carries the fuller "Source material" detail.

Same mechanism as batches 1/2/3: hard delete, no pointer stub, full
index reconciliation, append to the consolidated cleanup log.

Dry-run by default; --execute to actually delete files and write indices.

Usage:
    ./facebook_dedup_batch4_execute.py            # dry run, report only
    ./facebook_dedup_batch4_execute.py --execute  # do it for real

Project: Personal Archaeology — Facebook dedup
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHIVE
CATALOG = ARCHAEOLOGY / "Catalog"
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive Index"
BRIEFS = ARCHAEOLOGY / "Briefs and Documentation"

CARD_UID_INDEX = ARCHIVE_INDEX / "card_uid_index.jsonl"
TAGS_INDEX = ARCHIVE_INDEX / "tags_index_reconciled.json"
EMBEDDINGS = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
REVIEW_UNITS = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-24_postcleanup.json"
CAND_NEW = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
CAND_FULL = ARCHIVE_INDEX / "phaseB_candidates_full_corpus_raw_2026-09-22.jsonl"
LOG_DOC = BRIEFS / "Facebook Cataloguing — Duplicate Cleanup Log.md"

PAIRS_PATH = Path("/tmp/pop2_142_pairs.json")


def load_pairs():
    pairs = json.loads(PAIRS_PATH.read_text(encoding="utf-8"))
    return [tuple(p) for p in pairs]


def verify_no_multi_card_clusters(pairs):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    for a, b in pairs:
        union(a, b)

    clusters = defaultdict(set)
    for a, b in pairs:
        clusters[find(a)].add(a)
        clusters[find(a)].add(b)

    multi = [c for c in clusters.values() if len(c) > 2]
    if multi:
        raise SystemExit(f"Found {len(multi)} multi-card cluster(s) -- this script assumes "
                          f"none exist. Resolve manually before proceeding: {multi}")


def card_uid(rel_path):
    text = (CATALOG / rel_path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Card UID:\s*(\S+)", text)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    pairs = load_pairs()
    verify_no_multi_card_clusters(pairs)

    # (new, existing) -- delete new, keep existing
    deletions = [(new, existing) for new, existing in pairs]

    print(f"{len(deletions)} cards to delete (Population 2, no multi-card clusters)")

    missing_on_disk = [(t, c) for t, c in deletions if not (CATALOG / t).exists()]
    if missing_on_disk:
        raise SystemExit(f"{len(missing_on_disk)} 'new' cards already missing from disk -- "
                          f"investigate before proceeding: {missing_on_disk}")

    targets = [(t, c, card_uid(t), card_uid(c)) for t, c in deletions]
    for t, c, tu, cu in targets:
        if not tu:
            raise SystemExit(f"Could not resolve Card UID for {t}, aborting")
        if not cu:
            raise SystemExit(f"Could not resolve Card UID for canonical {c}, aborting")

    delete_paths = {t for t, c, tu, cu in targets}
    delete_uids = {tu for t, c, tu, cu in targets}

    print(f"{'[DRY RUN] ' if not args.execute else ''}Deleting {len(targets)} cards:")
    for t, c, tu, cu in targets:
        print(f"  DELETE {t}\n    -> canonical: {c}")

    if not args.execute:
        print("\n[dry-run] no files or indices modified. Pass --execute to run for real.")
        return

    for t, c, tu, cu in targets:
        (CATALOG / t).unlink()
    print(f"\nDeleted {len(targets)} files from Catalog/")

    rows = [json.loads(l) for l in CARD_UID_INDEX.open(encoding="utf-8")]
    before = len(rows)
    rows = [r for r in rows if r["uid"] not in delete_uids]
    CARD_UID_INDEX.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"card_uid_index.jsonl: {before} -> {len(rows)} rows")

    tags = json.loads(TAGS_INDEX.read_text(encoding="utf-8"))
    removed_tags = [p for p in delete_paths if p in tags]
    for p in removed_tags:
        del tags[p]
    TAGS_INDEX.write_text(json.dumps(tags, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"tags_index_reconciled.json: removed {len(removed_tags)} entries")

    rows = [json.loads(l) for l in EMBEDDINGS.open(encoding="utf-8")]
    before = len(rows)
    rows = [r for r in rows if r["key"] not in delete_paths]
    EMBEDDINGS.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"phaseB_embeddings.jsonl: {before} -> {len(rows)} rows")

    data = json.loads(REVIEW_UNITS.read_text(encoding="utf-8"))
    affected_units = 0
    for i, unit in enumerate(data["review_units"]):
        new_unit = [m for m in unit if m not in delete_paths]
        if len(new_unit) != len(unit):
            affected_units += 1
            data["review_units"][i] = new_unit
    REVIEW_UNITS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"phaseB_new_review_units_2026-09-24_postcleanup.json: {affected_units} units shrunk")

    for path in (CAND_NEW, CAND_FULL):
        rows = [json.loads(l) for l in path.open(encoding="utf-8")]
        before = len(rows)
        rows = [r for r in rows if r["card_a"] not in delete_paths and r["card_b"] not in delete_paths]
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        print(f"{path.name}: {before} -> {len(rows)} edges")

    lines = [
        "",
        "## Batch 4 — Population 2's remaining unread CONFIRM pairs (138 cards removed)",
        "",
        "Population 2 (`facebook_drafts_possible_duplicates.jsonl`, the 345-item "
        "Card-Structuring dedup queue) had been mechanically classified into "
        "CONFIRM/COINCIDENTAL/AMBIGUOUS via date+similarity+word-count, but only a "
        "carved-out ambiguous/outlier subset (Batches 1/2) had ever been individually "
        "read -- 142 \"clean\" CONFIRM pairs were still fully live on disk, discovered "
        "when Carlos asked whether the ~500 non-large review units could be assumed "
        "duplicate-free. 4 of the 142 were already resolved via Batch 3's overlap, "
        "leaving 138. All 138 read directly from card text (Summary + Detailed "
        "Description, quote-grounded) rather than trusted on the mechanical signal "
        "alone -- every one confirmed genuine, zero coincidental or keep-both-distinct "
        "cases found in this population.",
        "",
        "Union-find over all 138 pairs found no multi-card clusters -- every card "
        "appears in exactly one pair. In every pair, the newly-drafted Facebook card "
        "is the duplicate and the pre-existing catalog card (almost always Day-One-"
        "sourced, carrying the fuller \"Source material\" detail) is canonical.",
        "",
        "| Removed card (new) | Removed UID | Canonical card kept (existing) | Canonical UID |",
        "|---|---|---|---|",
    ]
    for t, c, tu, cu in targets:
        lines.append(f"| {t} | {tu} | {c} | {cu} |")
    lines += [
        "",
        "Same index reconciliation applied as batches 1/2/3. Population 1's 13 "
        "already-confirmed pairs (read earlier this session, never executed) and "
        "Population 4's 98 Day One <-> Facebook cross-corpus pairs (not yet read at "
        "all) still pending before the non-large-unit population can be called clean.",
    ]
    LOG_DOC.write_text(LOG_DOC.read_text(encoding="utf-8") + "\n".join(lines), encoding="utf-8")
    print(f"\nAppended to {LOG_DOC}")


if __name__ == "__main__":
    main()

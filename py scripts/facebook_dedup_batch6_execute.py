#!/usr/bin/env python3
"""
facebook_dedup_batch6_execute.py

Executes Population 4's remaining confirmed duplicates (2026-09-24) --
the rebuilt Day One <-> Facebook cross-corpus check
(`dayone_facebook_duplicates_rebuild_candidates.jsonl`), 98 raw pairs
with both sides already carded. Of those 98, 90 turned out to already be
gone from disk -- they overlapped entirely with Batch 4's execution of
Population 2's 138 pairs (both mechanical processes independently
flagged the same underlying duplicates). That left 8 genuinely unread
pairs, all read directly from card text this session and all confirmed
genuine (no coincidental cases in this final batch).

In every pair the Day-One-sourced card carries a "Source material (Day
One, <date>)" citation in its Detailed Description and the Facebook-
sourced card does not -- consistent with the project's standing "Day One
vs. Facebook, keep Day One" default. Canonical = Day One card, delete =
Facebook card, in all 8 pairs.

Union-find confirmed no multi-card clusters among the 98 raw pairs
before narrowing to these 8.

Same mechanism as batches 1-5: hard delete, no pointer stub, full index
reconciliation, append to the consolidated cleanup log. This closes out
all four duplicate populations identified this session.

Dry-run by default; --execute to actually delete files and write indices.

Usage:
    ./facebook_dedup_batch6_execute.py            # dry run, report only
    ./facebook_dedup_batch6_execute.py --execute  # do it for real

Project: Personal Archaeology — Facebook dedup
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import json
import re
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

# (canonical = Day One card, delete = Facebook card)
PAIRS = [
    ("Essays/Self & Psychology/The Wow That Woke Me Up.md",
     "Fiction/Assorted Fiction Material/Wow, Out Loud.md"),
    ("Essays/Philosophy & Frameworks/The List I Needed to Believe (On Therapy and Self-Forgiveness).md",
     "Essays/Self & Psychology/Notes to Self, After Therapy.md"),
    ("Essays/Work, Money & Ambition/The Job of Being, Even When It's Not OK.md",
     "Essays/Self & Psychology/Parts of Us at Starbucks.md"),
    ("Essays/Media & Pop Culture Criticism/Forever and Ever Ever (On the Delight Handel Earned).md",
     "Essays/Self & Psychology/Show Facts: Notes on Singing Handel's Disco Messiah.md"),
    ("Essays/Family, Grief & Memory/Always Alive, Never \"On\" (On Ernie Lijoi).md",
     "Essays/Family, Grief & Memory/On Ernie, Who Was Always Alive.md"),
    ("Essays/Media & Pop Culture Criticism/How Paladins Become Paladins (On The Witcher, Chaos, and Casting as Choice).md",
     "Essays/Media & Pop Culture Criticism/Notes on The Witcher, Freshly Finished.md"),
    ("Essays/Self & Psychology/The Earth Splitting, Not the Weather Changing.md",
     "Essays/Self & Psychology/The Earth Splitting Under My Feet.md"),
    ("Essays/Self & Psychology/Where Shame Stores Its Spears (On Bottom-Up Processing).md",
     "Essays/Self & Psychology/Finishing the Hat, Unfinished.md"),
]


def card_uid(rel_path):
    text = (CATALOG / rel_path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Card UID:\s*(\S+)", text)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    deletions = [(delete, canonical) for canonical, delete in PAIRS]
    print(f"{len(deletions)} cards to delete (Population 4, 8 confirmed pairs)")

    missing_on_disk = [(t, c) for t, c in deletions if not (CATALOG / t).exists()]
    if missing_on_disk:
        raise SystemExit(f"{len(missing_on_disk)} cards already missing from disk -- "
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
        "## Batch 6 — Population 4's remaining unread pairs (8 cards removed) — final population closed",
        "",
        "Population 4 (`dayone_facebook_duplicates_rebuild_candidates.jsonl`, the "
        "rebuilt Day One <-> Facebook cross-corpus check) had 822 raw candidate rows, "
        "of which 98 had both a Day One card and a Facebook card already in the "
        "catalog -- the actual dual-carded duplicates needing resolution. Of those 98, "
        "90 were found already gone from disk when this batch was built: Batch 4's "
        "execution of Population 2's 138 pairs had already removed them, since both "
        "mechanical processes independently flagged the same underlying duplicates. "
        "That left 8 genuinely unread pairs, all read directly from card text and all "
        "confirmed genuine -- no coincidental cases in this final batch.",
        "",
        "In every pair the Day-One-sourced card carries a \"Source material (Day One, "
        "<date>)\" citation and the Facebook-sourced card does not, consistent with "
        "the project's standing \"Day One vs. Facebook, keep Day One\" default. "
        "Canonical = Day One card in all 8.",
        "",
        "This closes out all four duplicate populations identified this session "
        "(Population 1: 13 executed, Population 2: 138 executed, Population 3: 32 "
        "executed, Population 4: 8 executed here — 191 duplicate cards removed in "
        "total across batches 1-6). The non-large-unit review population can now be "
        "considered clean of known unresolved duplicates.",
        "",
        "| Removed card (Facebook) | Removed UID | Canonical card kept (Day One) | Canonical UID |",
        "|---|---|---|---|",
    ]
    for t, c, tu, cu in targets:
        lines.append(f"| {t} | {tu} | {c} | {cu} |")
    lines += [
        "",
        "Same index reconciliation applied as batches 1-5. Remaining follow-up work: "
        "re-run the corrected review-unit re-cluster check against the fully-cleaned "
        "data, re-mark any new isolates, then rebuild and resubmit the 29-unit Opus "
        "resonance batch and build the Sonnet pipeline for the ~500 smaller units.",
    ]
    LOG_DOC.write_text(LOG_DOC.read_text(encoding="utf-8") + "\n".join(lines), encoding="utf-8")
    print(f"\nAppended to {LOG_DOC}")


if __name__ == "__main__":
    main()

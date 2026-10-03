#!/usr/bin/env python3
"""
facebook_dedup_batch5_execute.py

Executes Population 1's confirmed duplicates (2026-09-24) -- the
18-group exact-title/same-subfolder print-time collision file
(`facebook_print_within_batch_title_duplicates.jsonl`), all read directly
from card text earlier this session (13 CONFIRM / 5 COINCIDENTAL) but
never executed until now.

1 of the 18 groups ("The Witch's Brew of Self-Awareness", 3 cards) was
already absorbed into Batch 3's multi-card cluster resolution and is
already gone from disk -- confirmed by checking its card UIDs against
the current card_uid_index before writing this script. That leaves 17
groups: 12 CONFIRM here + 5 COINCIDENTAL (kept, no action):
  - Review-Proof (two different invocations of the same recurring
    "review-proof movies" theory -- a review reaction vs. Transformers 3
    box-office numbers -- not the same specific claim)
  - The Enthusiasm Gap (two different arguments for the same buzzword --
    Obama's liberal/not-liberal-enough paradox vs. the base-suffers-most-
    yet-stays-loyal irony)
  - On the 11 O'Clock Number (a specific craft observation tied to the
    2022 Tony Awards vs. a general definition of the term, no shared
    specific claim)
  - We Are Pack (same catchphrase applied to a human baby in one card and
    a dog in the other -- entirely different subjects)
  - One Great and Huge Voice (a 2011 original musing vs. a 2025 callback
    that quotes the original in full but adds new present-day content --
    keep-both-distinct, same pattern as "Holy Fuckshit")

Every remaining CONFIRM pair is an exact same-title, same-subfolder,
same-day print collision -- the "(2)"-suffixed file is always the
duplicate, the plain-titled file is always canonical (no union-find
needed; verified no card appears in more than one of these 12 pairs).

Same mechanism as batches 1-4: hard delete, no pointer stub, full index
reconciliation, append to the consolidated cleanup log.

Dry-run by default; --execute to actually delete files and write indices.

Usage:
    ./facebook_dedup_batch5_execute.py            # dry run, report only
    ./facebook_dedup_batch5_execute.py --execute  # do it for real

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

# (canonical, delete) -- plain title kept, "(2)" title removed
PAIRS = [
    ("Essays/Work, Money & Ambition/Sold as a Growth Strategy.md",
     "Essays/Work, Money & Ambition/Sold as a Growth Strategy (2).md"),
    ("Essays/Politics, Law & Society/The Cowardice of \"Supposedly\".md",
     "Essays/Politics, Law & Society/The Cowardice of \"Supposedly\" (2).md"),
    ("Essays/Self & Psychology/Know Your Role.md",
     "Essays/Self & Psychology/Know Your Role (2).md"),
    ("Essays/Self & Psychology/Nice Ass Won't Get You Through Life.md",
     "Essays/Self & Psychology/Nice Ass Won't Get You Through Life (2).md"),
    ("Essays/Media & Pop Culture Criticism/The Dirty Christian Ethos.md",
     "Essays/Media & Pop Culture Criticism/The Dirty Christian Ethos (2).md"),
    ("Essays/Self & Psychology/The Swirling Sea of Inconstancy.md",
     "Essays/Self & Psychology/The Swirling Sea of Inconstancy (2).md"),
    ("Essays/Philosophy & Frameworks/A Hopeful Nihilism.md",
     "Essays/Philosophy & Frameworks/A Hopeful Nihilism (2).md"),
    ("Essays/Self & Psychology/Ten Days, One Person.md",
     "Essays/Self & Psychology/Ten Days, One Person (2).md"),
    ("Essays/Sports/Three Strikes Against Rodgers.md",
     "Essays/Sports/Three Strikes Against Rodgers (2).md"),
    ("Fiction/Assorted Fiction Material/Thank You Four.md",
     "Fiction/Assorted Fiction Material/Thank You Four (2).md"),
    ("Fiction/Dream Transcriptions/The Gay BFF Fights Back.md",
     "Fiction/Dream Transcriptions/The Gay BFF Fights Back (2).md"),
    ("Essays/Relationships & Love/Accept Love Where You Find It.md",
     "Essays/Relationships & Love/Accept Love Where You Find It (2).md"),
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
    print(f"{len(deletions)} cards to delete (Population 1, 12 confirmed pairs)")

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
        "## Batch 5 — Population 1's confirmed print-time title collisions (12 cards removed)",
        "",
        "Population 1 (`facebook_print_within_batch_title_duplicates.jsonl`, 18 exact "
        "same-title/same-subfolder groups from print time) was fully read earlier this "
        "session (13 CONFIRM / 5 COINCIDENTAL) but never executed. Of the 13 CONFIRM "
        "groups, 1 (\"The Witch's Brew of Self-Awareness\", 3 cards) was already "
        "absorbed into Batch 3's multi-card cluster resolution and was already gone "
        "from disk -- verified against the current card UID index before writing this "
        "script. This batch executes the remaining 12.",
        "",
        "5 groups were confirmed COINCIDENTAL and correctly left untouched: "
        "`Review-Proof` (two different invocations of the same recurring theory -- a "
        "review reaction vs. Transformers 3 box-office numbers), `The Enthusiasm Gap` "
        "(two different arguments for the same buzzword), `On the 11 O'Clock Number` "
        "(a specific craft observation tied to the 2022 Tony Awards vs. a general "
        "definition), `We Are Pack` (same catchphrase applied to a human baby in one "
        "card and a dog in the other), and `One Great and Huge Voice` (a 2011 original "
        "musing vs. a 2025 callback that quotes it in full but adds new present-day "
        "content -- keep-both-distinct, same pattern as \"Holy Fuckshit\").",
        "",
        "Every confirmed pair is a same-title, same-subfolder, same-day print "
        "collision -- the plain-titled file is canonical, the \"(2)\"-suffixed file is "
        "the duplicate.",
        "",
        "| Removed card | Removed UID | Canonical card kept | Canonical UID |",
        "|---|---|---|---|",
    ]
    for t, c, tu, cu in targets:
        lines.append(f"| {t} | {tu} | {c} | {cu} |")
    lines += [
        "",
        "Same index reconciliation applied as batches 1-4. Population 4's 98 Day One "
        "<-> Facebook cross-corpus pairs (not yet read at all) is the last population "
        "still pending before the non-large-unit population can be called clean.",
    ]
    LOG_DOC.write_text(LOG_DOC.read_text(encoding="utf-8") + "\n".join(lines), encoding="utf-8")
    print(f"\nAppended to {LOG_DOC}")


if __name__ == "__main__":
    main()

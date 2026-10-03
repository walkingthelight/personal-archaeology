#!/usr/bin/env python3
"""
facebook_dedup_batch1_execute.py

Executes the first confirmed batch of the Facebook/Day One duplicate
cleanup (2026-09-24): 24 Facebook-sourced cards confirmed as genuine
duplicates of an existing Day One-sourced card (delete Facebook, keep Day
One), plus one reversed case ("Stat Block for a Paladin" / "Stat Block,
Level 35" -- Carlos: the Day One copy dropped a sentence intentionally,
keep the fuller Facebook copy, delete the Day One one instead).

Per Carlos's 2026-09-23 addendum decision: NO pointer stubs. Non-canonical
duplicates are hard-deleted -- an explicit, scoped exception to the
archive's no-deletion convention, justified because this script also
writes one consolidated reference document recording exactly what was
removed and why, so nothing is actually lost track of.

For each deleted card, reconciles every live index that references it:
  - card_uid_index.jsonl (row removed)
  - tags_index_reconciled.json (row removed, only applies to original-
    corpus cards -- none of the 24 new Facebook cards are in this file,
    confirmed by direct check before writing this script)
  - phaseB_embeddings.jsonl (row removed)
  - phaseB_new_review_units_2026-09-22.json (card removed from its unit's
    member list; units are not deleted even if they shrink)
  - phaseB_candidates_new_cards_2026-09-22.jsonl (any edge touching the
    card dropped)
  - phaseB_candidates_full_corpus_raw_2026-09-22.jsonl (same)

Does NOT touch frozen historical artifacts (facebook_drafts_structured
.jsonl, facebook_drafts_possible_duplicates.jsonl, etc.) -- established
precedent (2026-09-08 Project Log entry) treats these as point-in-time
records, not live indices.

Writes `Facebook Cataloguing -- Duplicate Cleanup Log.md` (Briefs and
Documentation/) recording every removed card and its canonical survivor.

Dry-run by default; --execute to actually delete files and write indices.

Usage:
    ./facebook_dedup_batch1_execute.py            # dry run, report only
    ./facebook_dedup_batch1_execute.py --execute  # do it for real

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
REVIEW_UNITS = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-22.json"
CAND_NEW = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
CAND_FULL = ARCHIVE_INDEX / "phaseB_candidates_full_corpus_raw_2026-09-22.jsonl"
LOG_DOC = BRIEFS / "Facebook Cataloguing — Duplicate Cleanup Log.md"

# (card to delete, canonical card kept)
DELETIONS = [
    ("Essays/Media & Pop Culture Criticism/What Really Drives Us: On Nolan's Batman.md",
     "Essays/Media & Pop Culture Criticism/The Joker's Purpose (On What Nolan's Batman Is Actually About).md"),
    ("Essays/Media & Pop Culture Criticism/Mindful, Demure, and Imposed.md",
     "Essays/Media & Pop Culture Criticism/On \"Mindful, Demure\" (The Danger Behind a Look You Didn't Choose).md"),
    ("Essays/Politics, Law & Society/Who Owns the Data That My Data Creates?.md",
     "Essays/Politics, Law & Society/Who Owns the Assumption? (On Data, Metadata, and the Zuckerberg Testimony).md"),
    ("Essays/Media & Pop Culture Criticism/The Book of Le Cage.md",
     "Essays/Media & Pop Culture Criticism/The Delicious Delay (On Le Cage Aux Folles's Book).md"),
    ("Essays/Media & Pop Culture Criticism/Genre-Hopping as Storytelling: Agatha All Along.md",
     "Essays/Media & Pop Culture Criticism/Agatha Drop The Genre Beat.md"),
    ("Essays/Media & Pop Culture Criticism/Decoding the Halftime Show.md",
     "Essays/Politics, Law & Society/He Did the Thing (On the Politics Hiding Inside a Halftime Show).md"),
    ("Essays/Philosophy & Frameworks/Watching or Performing?.md",
     "Essays/Media & Pop Culture Criticism/Do I Know How You Have Sex, or How You Want Me To Watch It.md"),
    ("Essays/Self & Psychology/What 20-Year-Old Carlos Missed.md",
     "Essays/Media & Pop Culture Criticism/What Twenty-Year-Old Carlos Missed (On Music as the Feeling You Weren't Allowed).md"),
    ("Essays/Writing, Voice & Craft/Twelve Drafts and a High C.md",
     "Essays/Queer Identity & Bear Culture/Pink Pony Club, Twelve Drafts Later.md"),
    ("Essays/Work, Money & Ambition/Apple's Margins, Taxes, and the R&D Question.md",
     "Essays/Work, Money & Ambition/Handling My Shit (On Apple's Cash Flow as a Checkbook).md"),
    ("Essays/Self & Psychology/Dissonance and Attraction.md",
     "Essays/Self & Psychology/Not for Novices (On the Dissonance Between Body and Personality).md"),
    ("Essays/Self & Psychology/Carlos-Heroin.md",
     "Fiction/Standalone Premises/Carlos-Heroin.md"),
    ("Essays/Self & Psychology/Watching Myself Not Watching Myself.md",
     "Essays/Self & Psychology/The Recording I Forgot to Stop (On Watching Myself Think).md"),
    ("Essays/Politics, Law & Society/The Muscle of the Republic.md",
     "Essays/Politics, Law & Society/Non-Stop (On Hamilton, the Federalist Papers, and Running Out of Time).md"),
    ("Essays/Work, Money & Ambition/Apple's Checkbook, As Told By Apple.md",
     "Essays/Work, Money & Ambition/Handling My Shit (On Apple's Cash Flow as a Checkbook).md"),
    ("Essays/Politics, Law & Society/Cops and the Police: A Distinction With Consequences.md",
     "Essays/Politics, Law & Society/The Uniform You Choose to Animate (On Cops, The Police, and the Space Between Options and Choices).md"),
    ("Essays/Queer Identity & Bear Culture/More Than the Concerts.md",
     "Essays/Queer Identity & Bear Culture/More Than the Concerts (On Why a Gay Men's Chorus Is Worth Your Money).md"),
    ("Essays/Media & Pop Culture Criticism/Non-Stop: The Best Song of Its Type Since Tonight.md",
     "Essays/Politics, Law & Society/Non-Stop (On Hamilton, the Federalist Papers, and Running Out of Time).md"),
    ("Essays/Politics, Law & Society/Clusterfuck Press Conference.md",
     "Essays/Politics, Law & Society/Yelling Into the Fouled Air (On Trump's First Press Conference).md"),
    ("Essays/Politics, Law & Society/Selling Knowledge, Not Data.md",
     "Essays/Politics, Law & Society/Live-Tweeting the Zuckerberg Hearing (On Frameworks That No Longer Fit).md"),
    ("Essays/Politics, Law & Society/On Senators and Fine Print.md",
     "Essays/Politics, Law & Society/Live-Tweeting the Zuckerberg Hearing (On Frameworks That No Longer Fit).md"),
    ("Essays/Self & Psychology/Writing Out Loud.md",
     "Essays/Politics, Law & Society/Writing Out Loud (On Teaching Language, Not Policy).md"),
    ("Essays/Self & Psychology/\"There vs. Here\".md",
     "Essays/Self & Psychology/Before the Words (On Why Trauma Steals Language).md"),
    ("Essays/Self & Psychology/Empty Processing Cycles.md",
     "Essays/Philosophy & Frameworks/A Note to Myself (On the Machinery That Won't Idle).md"),
    # reversed case -- delete the Day One side, keep Facebook
    ("Fiction/Speculative & Game Premises/Stat Block, Level 35.md",
     "Fiction/Standalone Premises/Stat Block for a Paladin.md"),
]


def card_uid(rel_path):
    text = (CATALOG / rel_path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Card UID:\s*(\S+)", text)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    targets = [(t, c, card_uid(t), card_uid(c)) for t, c in DELETIONS]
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

    # 1. delete the .md files
    for t, c, tu, cu in targets:
        (CATALOG / t).unlink()
    print(f"\nDeleted {len(targets)} files from Catalog/")

    # 2. card_uid_index.jsonl
    rows = [json.loads(l) for l in CARD_UID_INDEX.open(encoding="utf-8")]
    before = len(rows)
    rows = [r for r in rows if r["uid"] not in delete_uids]
    CARD_UID_INDEX.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"card_uid_index.jsonl: {before} -> {len(rows)} rows")

    # 3. tags_index_reconciled.json (only Stat Block, Level 35 is present)
    tags = json.loads(TAGS_INDEX.read_text(encoding="utf-8"))
    removed_tags = [p for p in delete_paths if p in tags]
    for p in removed_tags:
        del tags[p]
    TAGS_INDEX.write_text(json.dumps(tags, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"tags_index_reconciled.json: removed {removed_tags}")

    # 4. phaseB_embeddings.jsonl
    rows = [json.loads(l) for l in EMBEDDINGS.open(encoding="utf-8")]
    before = len(rows)
    rows = [r for r in rows if r["key"] not in delete_paths]
    EMBEDDINGS.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"phaseB_embeddings.jsonl: {before} -> {len(rows)} rows")

    # 5. review units -- remove the card from any unit's member list
    data = json.loads(REVIEW_UNITS.read_text(encoding="utf-8"))
    affected_units = 0
    for i, unit in enumerate(data["review_units"]):
        new_unit = [m for m in unit if m not in delete_paths]
        if len(new_unit) != len(unit):
            affected_units += 1
            data["review_units"][i] = new_unit
    REVIEW_UNITS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"phaseB_new_review_units_2026-09-22.json: {affected_units} units shrunk")

    # 6. candidate edge files -- drop any edge touching a deleted card
    for path in (CAND_NEW, CAND_FULL):
        rows = [json.loads(l) for l in path.open(encoding="utf-8")]
        before = len(rows)
        rows = [r for r in rows if r["card_a"] not in delete_paths and r["card_b"] not in delete_paths]
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        print(f"{path.name}: {before} -> {len(rows)} edges")

    # 7. write the consolidated log doc
    lines = [
        "# Facebook Cataloguing — Duplicate Cleanup Log",
        "",
        "**Last Modified Date:** 2026-09-24",
        "**Modified By:** Claude Code",
        "**Status:** Batch 1 executed. Record of every card removed in this cleanup pass and its canonical survivor — per Carlos's 2026-09-23 decision, non-canonical duplicates are hard-deleted (an explicit, scoped exception to the archive's no-deletion convention), with this document as the record of what was removed and why, rather than a per-file pointer stub.",
        "",
        "## What this resolves",
        "",
        "Root cause and full investigation: `Facebook Cataloguing — Duplicate Cleanup Rebuild — Findings and Proposed Plan (Standby).md`. Two gaps found: (a) a same-batch exact-title check scoped to same-subfolder that missed cross-subfolder duplicates, and (b) a Day One↔Facebook cross-corpus check whose similarity comparison ran on raw, mojibake-corrupted Facebook text against clean Day One text, silently suppressing real matches. Both fixed by rebuilding candidate generation on clean text (`dayone_facebook_duplicates_rebuild.py`, `facebook_same_batch_dedup_dryrun.py`), then reading the actual raw source text for every ambiguous candidate — word-count delta alone wasn't sufficient (confirmed and reversed by direct read in several cases; see `dayone_fb_33_verdicts.md`).",
        "",
        "## Batch 1 — Day One ↔ Facebook cross-corpus duplicates (25 cards removed)",
        "",
        "| Removed card | Removed UID | Canonical card kept | Canonical UID |",
        "|---|---|---|---|",
    ]
    for t, c, tu, cu in targets:
        lines.append(f"| {t} | {tu} | {c} | {cu} |")
    lines += [
        "",
        "One reversed case: `Stat Block, Level 35.md` (Day One) was removed instead of its Facebook counterpart — Carlos confirmed the Day One copy's missing sentence was an intentional edit, not the fuller source, so the Facebook copy (`Stat Block for a Paladin.md`) is canonical here.",
        "",
        "Two 3-card clusters collapsed to one canonical card each: `Handling My Shit` (absorbed both `Apple's Margins, Taxes, and the R&D Question` and `Apple's Checkbook, As Told By Apple` — a Day One entry combining two separate Facebook posts) and `Non-Stop (On Hamilton, the Federalist Papers, and Running Out of Time)` (absorbed both `The Muscle of the Republic` and `Non-Stop: The Best Song of Its Type Since Tonight`, same pattern).",
        "",
        "**Index reconciliation applied:** `card_uid_index.jsonl`, `tags_index_reconciled.json` (only the reversed Day One case was present there), `phaseB_embeddings.jsonl`, `phaseB_new_review_units_2026-09-22.json` (card removed from its unit's member list, units not deleted), `phaseB_candidates_new_cards_2026-09-22.jsonl` and `phaseB_candidates_full_corpus_raw_2026-09-22.jsonl` (every edge touching a removed card dropped). Frozen historical artifacts (`facebook_drafts_structured.jsonl`, `facebook_drafts_possible_duplicates.jsonl`, etc.) were not touched — established precedent (2026-09-08) treats these as point-in-time records, not live indices.",
        "",
        "## What this does not do",
        "",
        "- Does not resolve the remaining ~39-40 unclassified cross-corpus candidates (Facebook↔OhLife, Facebook↔LiveJournal, and other combinations) — those are being read the same way, separately.",
        "- Does not re-run the Phase B review-unit clustering for units that shrank — worth doing once the full cleanup (this batch + the remaining ~40) is done, per the existing sequencing decision.",
        "- Does not touch the 6 \"keep both\" pairs or the 2 coincidental pairs from the same 33-pair read — those stay live, unchanged.",
    ]
    LOG_DOC.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nWrote {LOG_DOC}")


if __name__ == "__main__":
    main()

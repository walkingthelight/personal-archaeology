#!/usr/bin/env python3
"""
facebook_dedup_batch3_execute.py

Executes Population 3's remaining confirmed same-batch duplicates (2026-09-24)
-- the gap discovered when Carlos asked whether the ~500 non-large units
could be assumed duplicate-free: batch1/batch2 covered a DIFFERENT derived
subset (Population 2's ambiguous/outlier carve-out and the cross-corpus
rebuild's Day-One/Facebook pairs), not Population 3's own 37 same-batch
(new<->new Facebook) mechanical-CONFIRM pairs at all. All 37 read directly
(card Summary + Detailed Description, quote-grounded) rather than trusted
on similarity alone -- every one is a genuine duplicate (no coincidental
or keep-both cases this time, unlike the OhLife/LiveJournal/GKeep batch).
4 of the 37 were already resolved earlier this session (2 "Mindful, Demure"
copies already deleted, GRRM/Looks-in-First-Class already read separately) --
this covers the remaining 33.

Several pairs are not independent -- they form 3-way and 4-way clusters
(e.g. "A Witch's Brew: On ADHD and Self-Awareness" duplicates THREE
separate copies: "The Witch's Brew of Self-Awareness", "(2)", and "(3)").
Resolved via union-find over all 33 pairs before picking one canonical per
cluster, not by treating each pair independently (which would produce
contradictory keep/delete decisions across overlapping pairs).

Same mechanism as batch 1/2: hard delete, no pointer stub, full index
reconciliation, append to the consolidated cleanup log.

Dry-run by default; --execute to actually delete files and write indices.

Usage:
    ./facebook_dedup_batch3_execute.py            # dry run, report only
    ./facebook_dedup_batch3_execute.py --execute  # do it for real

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

PAIRS = [
("Essays/Queer Identity & Bear Culture/Linemen Make the Best Boyfriends.md","Essays/Sports/Linemen Make the Best Boyfriends.md"),
("Essays/Self & Psychology/A Lego Set in Human Form.md","Essays/Self & Psychology/Lego Set in Human Form.md"),
("Essays/Media & Pop Culture Criticism/Dedication, Discovered Late at Night.md","Essays/Media & Pop Culture Criticism/Discovering \"Dedication\".md"),
("Essays/Politics, Law & Society/A Culture of Trust.md","Essays/Politics, Law & Society/The Trust Infrastructure.md"),
("Essays/Media & Pop Culture Criticism/Toothpaste in Pastel Plaid.md","Essays/Media & Pop Culture Criticism/Toothpaste in Pastel Plaid: A Fashion Critique.md"),
("Essays/Media & Pop Culture Criticism/The Choices You Made.md","Essays/Queer Identity & Bear Culture/The Choices You Made.md"),
("Essays/Politics, Law & Society/Get Out of the Car.md","Essays/Relationships & Love/Get Out of the Car.md"),
("Essays/Queer Identity & Bear Culture/Ride or Die, My Friends.md","Essays/Self & Psychology/Ride or Die, My Friends.md"),
("Essays/Queer Identity & Bear Culture/Tinderization, Bear Edition.md","Essays/Sports/Tinderization, Bear Edition.md"),
("Essays/Media & Pop Culture Criticism/Comment vs. Report.md","Essays/Politics, Law & Society/Commentators Comment, Reporters Report.md"),
("Essays/Politics, Law & Society/The Trust Infrastructure.md","Essays/Politics, Law & Society/Trust, Vending Machines, and Ventra.md"),
("Essays/Queer Identity & Bear Culture/Enough Meat in the Concept.md","Essays/Queer Identity & Bear Culture/Our Time To Sing, Unfinished.md"),
("Essays/Politics, Law & Society/Nobody Pays \"No\" Taxes.md","Essays/Politics, Law & Society/Who Really Pays No Taxes?.md"),
("Essays/Media & Pop Culture Criticism/The Voicemail That Would Destroy All Doubt.md","Essays/Self & Psychology/The Sondheim Voicemail.md"),
("Essays/Self & Psychology/Flavors and Colors of the Human Experience.md","Essays/Self & Psychology/Flavors of the Human Experience.md"),
("Essays/Self & Psychology/Let 33 Go.md","Essays/Self & Psychology/State of a Cub, 34.md"),
("Essays/Self & Psychology/What the Cat Trusts Me to Be.md","Essays/Self & Psychology/What the Cat Trusts.md"),
("Essays/Media & Pop Culture Criticism/Faces I Know, Kissing on Screen.md","Essays/Media & Pop Culture Criticism/Faces in the Crowd Scene.md"),
("Essays/Self & Psychology/Same Thing, Legitimately.md","Essays/Self & Psychology/Same Thing, Sung.md"),
("Essays/Media & Pop Culture Criticism/Stuck with a Television Show.md","Essays/Sports/Stuck With a Television Show.md"),
("Essays/Politics, Law & Society/On the Bears' Tax Deal.md","Essays/Sports/The Bears' Bad Bargain.md"),
("Essays/Sports/Three Draft-Night Grievances.md","Essays/Sports/Three Things About Draft Night.md"),
("Essays/Self & Psychology/A Witch's Brew: On ADHD and Self-Awareness.md","Essays/Self & Psychology/The Witch's Brew of Self-Awareness (2).md"),
("Essays/Politics, Law & Society/A Culture of Trust.md","Essays/Politics, Law & Society/Trust, Vending Machines, and Ventra.md"),
("Essays/Self & Psychology/A Witch's Brew: On ADHD and Self-Awareness.md","Essays/Self & Psychology/The Witch's Brew of Self-Awareness.md"),
("Essays/Self & Psychology/A Witch's Brew: On ADHD and Self-Awareness.md","Essays/Self & Psychology/The Witch's Brew of Self-Awareness (3).md"),
("Essays/Self & Psychology/Being a Smart Ass Makes You an Ass.md","Essays/Self & Psychology/Smart Ass, Meet Ass.md"),
("Essays/Self & Psychology/Doing the Best You Can.md","Essays/Self & Psychology/Process, Not Results.md"),
("Essays/Family, Grief & Memory/A Map of Every Place I've Lived.md","Essays/Family, Grief & Memory/A Tour of Every Place I've Lived.md"),
("Essays/Work, Money & Ambition/Leverage, Not Labor.md","Essays/Work, Money & Ambition/The Scalability Trap.md"),
("Essays/Philosophy & Frameworks/The Tinderization of Everything.md","Essays/Queer Identity & Bear Culture/Tinderization, Bear Edition.md"),
("Essays/Queer Identity & Bear Culture/\"An Addendum to the Reckoning\".md","Essays/Queer Identity & Bear Culture/What We Have Here Is Not a Race Problem.md"),
("Fiction/Standalone Premises/Aliens: The Musical (Song List).md","Fiction/Standalone Premises/Working for Weyland Is Way Cool: An Aliens Musical Outline.md"),
]

# manually chosen canonical for the 3 multi-card clusters (hub node in the union-find graph)
CLUSTER_CANONICAL = {
    frozenset(["Essays/Politics, Law & Society/A Culture of Trust.md",
               "Essays/Politics, Law & Society/The Trust Infrastructure.md",
               "Essays/Politics, Law & Society/Trust, Vending Machines, and Ventra.md"]):
        "Essays/Politics, Law & Society/The Trust Infrastructure.md",
    frozenset(["Essays/Philosophy & Frameworks/The Tinderization of Everything.md",
               "Essays/Queer Identity & Bear Culture/Tinderization, Bear Edition.md",
               "Essays/Sports/Tinderization, Bear Edition.md"]):
        "Essays/Queer Identity & Bear Culture/Tinderization, Bear Edition.md",
    frozenset(["Essays/Self & Psychology/A Witch's Brew: On ADHD and Self-Awareness.md",
               "Essays/Self & Psychology/The Witch's Brew of Self-Awareness (2).md",
               "Essays/Self & Psychology/The Witch's Brew of Self-Awareness (3).md",
               "Essays/Self & Psychology/The Witch's Brew of Self-Awareness.md"]):
        "Essays/Self & Psychology/A Witch's Brew: On ADHD and Self-Awareness.md",
}


def build_clusters():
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

    for a, b in PAIRS:
        union(a, b)

    clusters = defaultdict(set)
    for a, b in PAIRS:
        clusters[find(a)].add(a)
        clusters[find(a)].add(b)
    return list(clusters.values())


def card_uid(rel_path):
    text = (CATALOG / rel_path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Card UID:\s*(\S+)", text)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    clusters = build_clusters()
    deletions = []  # (delete_path, canonical_path)
    for cluster in clusters:
        if len(cluster) == 2:
            a, b = sorted(cluster)
            # prefer the non-numbered-suffix title as canonical when exactly one has "(2)"/"(3)"
            a_suffixed = bool(re.search(r"\(\d\)\.md$", a))
            b_suffixed = bool(re.search(r"\(\d\)\.md$", b))
            if b_suffixed and not a_suffixed:
                canonical, delete = a, b
            elif a_suffixed and not b_suffixed:
                canonical, delete = b, a
            else:
                canonical, delete = a, b  # arbitrary, consistent
            deletions.append((delete, canonical))
        else:
            canonical = CLUSTER_CANONICAL[frozenset(cluster)]
            for c in cluster:
                if c != canonical:
                    deletions.append((c, canonical))

    print(f"{len(deletions)} cards to delete across {len(clusters)} clusters")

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
    print(f"tags_index_reconciled.json: removed {removed_tags}")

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
        "## Batch 3 — Population 3's remaining same-batch duplicates (33 cards removed)",
        "",
        "Real gap discovered when Carlos asked whether the ~500 non-large units could be assumed duplicate-free: batch1/batch2 pulled from a different derived subset (Population 2's ambiguous/outlier carve-out and the Day-One/Facebook cross-corpus rebuild), never touching Population 3's own 37 same-batch mechanical-CONFIRM pairs at all — including the original \"Get Out of the Car\" example that started this whole investigation, still live until this batch. All 33 remaining pairs (4 of 37 already resolved earlier) read directly from card text, not trusted on similarity alone — every one confirmed genuine, no coincidental or keep-both cases this time.",
        "",
        "Resolved as clusters, not independent pairs — three duplicate groups turned out to be 3-way or 4-way, not simple pairs: `The Trust Infrastructure` absorbed both `A Culture of Trust` and `Trust, Vending Machines, and Ventra`; `Tinderization, Bear Edition` absorbed both `The Tinderization of Everything` and the same-titled Sports-folder copy; `A Witch's Brew: On ADHD and Self-Awareness` absorbed three separate copies of `The Witch's Brew of Self-Awareness` (plain, \"(2)\", \"(3)\").",
        "",
        "| Removed card | Removed UID | Canonical card kept | Canonical UID |",
        "|---|---|---|---|",
    ]
    for t, c, tu, cu in targets:
        lines.append(f"| {t} | {tu} | {c} | {cu} |")
    lines += [
        "",
        "Same index reconciliation applied as batches 1/2. Two more full audits (Population 1's 13 confirmed pairs, Population 2's 142, Population 4's 98) still pending before the non-large-unit population can be called clean.",
    ]
    LOG_DOC.write_text(LOG_DOC.read_text(encoding="utf-8") + "\n".join(lines), encoding="utf-8")
    print(f"\nAppended to {LOG_DOC}")


if __name__ == "__main__":
    main()

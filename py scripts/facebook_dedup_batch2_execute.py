#!/usr/bin/env python3
"""
facebook_dedup_batch2_execute.py

Executes the second confirmed batch of the Facebook cross-corpus
duplicate cleanup (2026-09-24): 20 Facebook-sourced cards confirmed as
duplicates of an existing OhLife/LiveJournal/Day-One-sourced card, plus
one reversed case ("Difficulty Tier" -- the GKeep note's own citation
says it was "posted originally as a Facebook pitch," so GKeep is the
saved copy, not the original; keep Facebook, delete GKeep).

Same mechanism as batch 1 (facebook_dedup_batch1_execute.py): hard
delete, no pointer stub, full index reconciliation, append to the
consolidated `Facebook Cataloguing -- Duplicate Cleanup Log.md`.

Two of the twenty also get an Idea Date correction on the card being
KEPT, per Carlos's diagnosis (2026-09-24): his repost ritual was
FB Memories resurfaces an old post -> copy/paste into Day One or OhLife
that day, backdating the entry to the original post's date -- a ritual
error-prone to an off-by-one-year typo. Two of the four ~365-day-gap
pairs found in this batch have no corroborating sibling post to confirm
the kept card's existing date is already right, so those two get
corrected to the Facebook date, using the exact convention already
established by `apply_dayone_facebook_date_corrections.py`: an inserted
"Idea Date updated to match FB." line directly after `Source Word
Count(s):`, metadata-only (Card Modified Date NOT bumped). The other two
~365-day pairs in this batch (My Internet Prime / In Defense of
Everyone Writing) have same-day/1-day SIBLING Facebook posts matching
the same existing card -- independent confirmation the existing card's
date is already correct -- so those get NO date correction.

Dry-run by default; --execute to actually delete files and write indices.

Usage:
    ./facebook_dedup_batch2_execute.py            # dry run, report only
    ./facebook_dedup_batch2_execute.py --execute  # do it for real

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

DELETIONS = [
    ("Essays/Media & Pop Culture Criticism/On the Premises Beneath Fat-Shaming.md",
     "Essays/Media & Pop Culture Criticism/A Show About Fat People vs. A Show With Fat People In It.md"),
    ("Essays/Queer Identity & Bear Culture/Fabulous and Dangerous.md",
     "Essays/Queer Identity & Bear Culture/On the Pirouette as a Weapon (Fabulousness and the Deployment of Power).md"),
    ("Essays/Media & Pop Culture Criticism/Winning vs. Losing Yourself: Power, Sex, and Two Shows.md",
     "Essays/Relationships & Love/Sex as Power vs. Sex as Losing Yourself.md"),
    ("Fiction/Assorted Fiction Material/The Things That Were His.md",
     "Fiction/Assorted Fiction Material/The Things Titan Kept.md"),
    ("Essays/Self & Psychology/My Internet Prime Was the Time of Embarrassments.md",
     "Essays/Philosophy & Frameworks/The Internet Was My Generation's Zeitgeist Problem.md"),
    ("Essays/Self & Psychology/My Internet Prime.md",
     "Essays/Philosophy & Frameworks/The Internet Was My Generation's Zeitgeist Problem.md"),
    ("Essays/Queer Identity & Bear Culture/The Coming-Out Letter, Fifteen Years Later.md",
     "Essays/Queer Identity & Bear Culture/A 1999 Campus Essay on Harvey Milk and Coming Out.md"),
    ("Essays/Queer Identity & Bear Culture/Profile vs. Practice.md",
     "Essays/Philosophy & Frameworks/What You Say vs. What You Do (On Profile Identity).md"),
    ("Essays/Queer Identity & Bear Culture/The Small Talk Experiment.md",
     "Essays/Queer Identity & Bear Culture/Small Talk With Strangers (On Gay Culture's Thin Foundation).md"),
    ("Fiction/Dream Transcriptions/The House That Was a Dimension.md",
     "Fiction/Dream Transcriptions/The House of Light (A Dream).md"),
    ("Essays/Race, Language & Latino Identity/My Father's Son: On Reading Junot Diaz.md",
     "Essays/Race, Language & Latino Identity/Reading Junot Díaz (On Fear, Inheritance, and the Dominican Male Game).md"),
    ("Essays/Writing, Voice & Craft/In Defense of Everyone Writing.md",
     "Essays/Media & Pop Culture Criticism/We Write More, Not Worse (On Hamilton's Letters).md"),
    ("Essays/Politics, Law & Society/Booties, Big Brother, and Google Glass.md",
     "Essays/Politics, Law & Society/Google Glass and the Diffuse Surveillance State.md"),
    ("Essays/Philosophy & Frameworks/Planting a Flag: On Being Online.md",
     "Essays/Philosophy & Frameworks/Planting a Flag (On Social Media as Identity, Not Transaction).md"),
    ("Essays/Writing, Voice & Craft/In Defense of \"omg lol\".md",
     "Essays/Media & Pop Culture Criticism/We Write More, Not Worse (On Hamilton's Letters).md"),
    ("Essays/Media & Pop Culture Criticism/On Clarity, Mariah Carey, and the Art of the Lyric.md",
     "Essays/Media & Pop Culture Criticism/We Belong Together as Free Verse.md"),
    ("Essays/Queer Identity & Bear Culture/A Wrestling Match, and a Worthy One.md",
     "Essays/Queer Identity & Bear Culture/The Normal Heart and the Inadequacy of Caring.md"),
    ("Essays/Family, Grief & Memory/The Glorious Past, Given Back.md",
     "Essays/Philosophy & Frameworks/The Past, Wrapped as a Present.md"),
    ("Essays/Self & Psychology/Messages in Bottles.md",
     "Essays/Relationships & Love/Messages in Bottles (On Communication Mismatches).md"),
    ("Essays/Relationships & Love/You Are Mine, I Am Yours.md",
     "Essays/Media & Pop Culture Criticism/You Are Mine (On Ygritte and Romantic Surrender).md"),
    # reversed case -- Facebook is the original, GKeep the saved copy
    ("Fiction/Speculative & Game Premises/Difficulty Tier (Game Show).md",
     "Fiction/Standalone Premises/Difficulty Tier.md"),
]

# canonical card path -> corrected Idea Date (from Facebook), per Carlos's backdating-typo diagnosis
DATE_CORRECTIONS = {
    "Essays/Race, Language & Latino Identity/Reading Junot Díaz (On Fear, Inheritance, and the Dominican Male Game).md": "2013-05-15",
    "Essays/Media & Pop Culture Criticism/You Are Mine (On Ygritte and Romantic Surrender).md": "2013-05-17",
}


def card_uid(rel_path):
    text = (CATALOG / rel_path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Card UID:\s*(\S+)", text)
    return m.group(1) if m else None


def apply_date_correction(rel_path, new_date):
    p = CATALOG / rel_path
    text = p.read_text(encoding="utf-8", errors="replace")
    old_date_m = re.search(r"Idea Date:\s*(\S+)", text)
    old_date = old_date_m.group(1) if old_date_m else None
    text = re.sub(r"(Idea Date:\s*)\S+", rf"\g<1>{new_date}", text, count=1)
    # insert the note line right after Source Word Count(s): line, matching established convention
    text = re.sub(
        r"(Source Word Count\(s\):.*\n)",
        r"\1Idea Date updated to match FB.\n",
        text, count=1,
    )
    p.write_text(text, encoding="utf-8")
    return old_date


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
    print(f"\nDate corrections ({len(DATE_CORRECTIONS)}):")
    for c, d in DATE_CORRECTIONS.items():
        print(f"  {c} -> Idea Date: {d}")

    if not args.execute:
        print("\n[dry-run] no files or indices modified. Pass --execute to run for real.")
        return

    for t, c, tu, cu in targets:
        (CATALOG / t).unlink()
    print(f"\nDeleted {len(targets)} files from Catalog/")

    for c, new_date in DATE_CORRECTIONS.items():
        old = apply_date_correction(c, new_date)
        print(f"Corrected {c}: Idea Date {old} -> {new_date}")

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
    print(f"phaseB_new_review_units_2026-09-22.json: {affected_units} units shrunk")

    for path in (CAND_NEW, CAND_FULL):
        rows = [json.loads(l) for l in path.open(encoding="utf-8")]
        before = len(rows)
        rows = [r for r in rows if r["card_a"] not in delete_paths and r["card_b"] not in delete_paths]
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        print(f"{path.name}: {before} -> {len(rows)} edges")

    lines = [
        "",
        "## Batch 2 — cross-corpus duplicates outside Day One/Facebook (21 cards removed)",
        "",
        "Read from the drafted card text (Summary + Detailed Description, quote-grounded) since OhLife/LiveJournal/GKeep don't have a unified raw-text extraction like Facebook/Day One. Confirmed by date-gap analysis: 10 same-day, 3 one-day-apart, and 4 near-exactly-365-days-apart (Facebook's own \"On This Day\" memory-resurface feature, same pattern found in Batch 1) — including one pair (\"Fabulous and Dangerous\") 5,478 days apart, almost exactly 15 years, the same resurface mechanism at a longer interval.",
        "",
        "| Removed card | Removed UID | Canonical card kept | Canonical UID |",
        "|---|---|---|---|",
    ]
    for t, c, tu, cu in targets:
        lines.append(f"| {t} | {tu} | {c} | {cu} |")
    lines += [
        "",
        "One reversed case: `Difficulty Tier (Game Show).md` (GKeep) was removed instead of its Facebook counterpart — its own citation states it was \"posted originally as a Facebook pitch,\" making GKeep the saved copy, not the original.",
        "",
        "Two 3-card clusters: `The Internet Was My Generation's Zeitgeist Problem` absorbed both `My Internet Prime Was the Time of Embarrassments` and `My Internet Prime` (two separate annual Facebook reposts of the same OhLife original); `We Write More, Not Worse` absorbed both `In Defense of Everyone Writing` and `In Defense of \"omg lol\"` (same pattern).",
        "",
        "**Idea Date corrections (Carlos's backdating-typo diagnosis, 2026-09-24):** his repost ritual was to copy an FB-Memories-resurfaced post into Day One/OhLife the same day, backdating the entry to the original post's date — a manual step prone to an off-by-one-year typo. Applied only where no corroborating sibling post confirmed the existing date was already correct:",
        "",
        "| Corrected card | Old Idea Date | New Idea Date (from Facebook) |",
        "|---|---|---|",
    ]
    for c, d in DATE_CORRECTIONS.items():
        lines.append(f"| {c} | (see file history) | {d} |")
    lines += [
        "",
        "Not corrected: `The Internet Was My Generation's Zeitgeist Problem` and `We Write More, Not Worse` — each has a same-day/one-day-apart sibling Facebook post (deleted above) confirming its existing date is already right; the ~365-day-apart sibling in each 3-card cluster is a genuine separate later repost, not a dating error.",
        "",
        "Two Facebook comments checked for a possible verbatim-repost match (\"Object Constancy and the ADHD Mind,\" \"Object Constancy\") — searched all Facebook posts mentioning object constancy; found three, two already carded as separate distinct essays (`Arrivals and Departures: A Theory of Object Constancy`, `The Second Sock`) and one trivial one-liner never carded. None match either comment verbatim. Both comments left live, unresolved — appear to be genuinely unique despite Carlos's recollection of a repost.",
        "",
        "Same index reconciliation applied as Batch 1: `card_uid_index.jsonl`, `tags_index_reconciled.json`, `phaseB_embeddings.jsonl`, `phaseB_new_review_units_2026-09-22.json`, both candidate-edge files. Frozen historical artifacts untouched.",
    ]
    LOG_DOC.write_text(LOG_DOC.read_text(encoding="utf-8") + "\n".join(lines), encoding="utf-8")
    print(f"\nAppended to {LOG_DOC}")


if __name__ == "__main__":
    main()

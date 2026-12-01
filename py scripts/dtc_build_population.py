#!/usr/bin/env python3
"""Step 1 of the Draft+Tag Combined (DTC) pass.

Scope, per Carlos's 2026-08-22 decisions (reframing the original
"raw-source tagging" brief section to mean "the triage hits, not the
true raw corpus" — see JTI_Entry_Tagging_Project_Brief.md):

- LiveJournal backlog: the 290 treasure_map.json hits never touched by
  any catalog-card work, MINUS the 152 poetry-lyrics (out of scope,
  earmarked for a future dedicated poetry process, untouched here).
- DayOne: scoped to specific named journals via --dayone-journals (see
  dayone_reconcile_journals.py, which resolves each DayOne hit's
  originating journal — Main Journal, Musings, Pithy, Just The Ideas,
  My Dream Theater, Texts I Didn't Send, Conversations, or unmatched).
  Carlos's 2026-08-22 call: run Main Journal + Musings now; Pithy/Just
  The Ideas/My Dream Theater/Texts I Didn't Send/Conversations/unmatched
  are "a unique situation" and held for a future pass. Poetry-lyrics
  excluded regardless of journal, same as LiveJournal.

Both sources share the same 6-bucket treasure-map taxonomy and split into
three treatment tracks, each merging drafting + scoring + tagging into
ONE call (same "no reason to pay for two reads of the source when
nothing's sunk yet" logic that originally justified fiction_scoring's
merged design — nothing is sunk for any of this material):

- "fiction_full": vignette, character-concept — draft + the existing
  5-axis fiction rubric (plot/characters/setting/development/wit) + tag.
- "essay_full": essay-worthy — draft + a FRESH 3-score rubric
  (coherence/completeness/clarity). Confirmed before scoping this: only
  2 of the 58 LJ essay-worthy gap entries have a legacy score in
  essay_worthy_summaries.json at all (DayOne has none whatsoever), so
  this is really a fresh scoring pass, not reuse of sunk work.
- "reduced": premise, story-idea — draft only (title/summary/
  detailed_description/open_questions), explicitly NO scoring axis
  (Carlos's call — no rubric exists for these content types).

poetry-lyrics is excluded entirely, on both sources.

Usage:
    ./dtc_build_population.py             # build, write output
    ./dtc_build_population.py --dry-run   # report counts only

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

WORKING_FOLDER = paths.WORKING_FOLDER
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
JSON_WORK = ARCHIVE_DIR / "Excavation Tools"
TREASURE_MAP_PATH = JSON_WORK / "treasure_map" / "treasure_map.json"
TREASUREMAP_REQUESTS_PATH = JSON_WORK / "treasure_map" / "treasuremap_requests.json"
DAYONE_TREASURE_MAP_PATH = JSON_WORK / "treasure_map" / "dayone" / "dayone_treasure_map.json"
DAYONE_REQUESTS_PATH = JSON_WORK / "treasure_map" / "dayone" / "dayone_requests.json"
DAYONE_MASTER_PATH = ARCHIVE_DIR / "Archive Index" / "dayone_master.json"

IDEAS_DIR = ARCHIVE_DIR / "Catalog"

BATCHING_DIR = ARCHIVE_DIR / "Archive Index"
FICTION_SCORING_POPULATION_PATH = BATCHING_DIR / "fiction_scoring_population.json"
ESSAY_DRAFT_POPULATION_PATH = BATCHING_DIR / "essay_draft_population.json"

OUT_DIR = BATCHING_DIR
POPULATION_PATH = OUT_DIR / "dtc_population.json"
AUDIT_PATH = OUT_DIR / "dtc_build_population_audit.json"

BACKTICK_ID_RE = re.compile(r"`(\d{4,7})`")

TRACK_BY_BUCKET = {
    "vignette": "fiction_full",
    "character-concept": "fiction_full",
    "essay-worthy": "essay_full",
    "premise": "reduced",
    "story-idea": "reduced",
    "poetry-lyrics": None,  # excluded
}


def lj_already_touched():
    """post_ids already covered by the existing catalog-card tagging pass
    (fiction/essay staged drafts, or backtick-cited in an integrated .md
    card) — same logic used to compute the 290-entry backlog gap."""
    fiction_pop = json.loads(FICTION_SCORING_POPULATION_PATH.read_text(encoding="utf-8"))
    essay_pop = json.loads(ESSAY_DRAFT_POPULATION_PATH.read_text(encoding="utf-8"))
    staged_ids = {r["post_id"] for r in fiction_pop} | {r["post_id"] for r in essay_pop}

    md_cited = set()
    for p in [_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        for m in BACKTICK_ID_RE.finditer(p.read_text(encoding="utf-8")):
            md_cited.add(int(m.group(1)))

    return staged_ids | md_cited


def collect_lj():
    hits = json.loads(TREASURE_MAP_PATH.read_text(encoding="utf-8"))
    by_post = {}
    for r in hits:
        by_post.setdefault(r["post_id"], r)

    touched = lj_already_touched()
    lj_requests = json.loads(TREASUREMAP_REQUESTS_PATH.read_text(encoding="utf-8"))
    text_by_custom_id = {r["custom_id"]: r["params"]["messages"][0]["content"] for r in lj_requests}

    records = []
    excluded_poetry = 0
    no_source_text = []
    for post_id, rec in by_post.items():
        if post_id in touched:
            continue
        bucket = rec["primary_bucket"]
        track = TRACK_BY_BUCKET.get(bucket)
        if track is None:
            excluded_poetry += 1
            continue
        custom_id = f"post_{post_id}"
        text = text_by_custom_id.get(custom_id)
        if text is None:
            no_source_text.append(post_id)
            continue
        records.append(
            {
                "source": "livejournal",
                "key": post_id,
                "bucket": bucket,
                "track": track,
                "date": rec.get("date"),
                "text": text,
            }
        )
    return records, excluded_poetry, no_source_text


def collect_dayone(journal_filter):
    hits = json.loads(DAYONE_TREASURE_MAP_PATH.read_text(encoding="utf-8"))
    dayone_requests = json.loads(DAYONE_REQUESTS_PATH.read_text(encoding="utf-8"))
    text_by_custom_id = {r["custom_id"]: r["params"]["messages"][0]["content"] for r in dayone_requests}

    journal_by_uuid = {}
    if journal_filter is not None:
        master = json.loads(DAYONE_MASTER_PATH.read_text(encoding="utf-8"))
        journal_by_uuid = {e["uuid"]: e["journal"] for e in master}

    records = []
    excluded_poetry = 0
    excluded_journal = 0
    no_source_text = []
    for rec in hits:
        bucket = rec["primary_bucket"]
        track = TRACK_BY_BUCKET.get(bucket)
        if track is None:
            excluded_poetry += 1
            continue
        entry_id = rec["entry_id"]
        if journal_filter is not None and journal_by_uuid.get(entry_id) not in journal_filter:
            excluded_journal += 1
            continue
        custom_id = f"entry_{entry_id}"
        text = text_by_custom_id.get(custom_id)
        if text is None:
            no_source_text.append(entry_id)
            continue
        records.append(
            {
                "source": "dayone",
                "key": entry_id,
                "bucket": bucket,
                "track": track,
                "date": rec.get("date"),
                "text": text,
            }
        )
    return records, excluded_poetry, excluded_journal, no_source_text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument(
        "--dayone-journals", nargs="*", default=None,
        help="restrict DayOne to these resolved journal names (e.g. 'Main Journal' 'Musings'); "
             "omit to include all DayOne journals",
    )
    args = ap.parse_args()

    journal_filter = set(args.dayone_journals) if args.dayone_journals is not None else None

    lj_records, lj_poetry_excluded, lj_no_text = collect_lj()
    dayone_records, dayone_poetry_excluded, dayone_journal_excluded, dayone_no_text = collect_dayone(journal_filter)

    population = lj_records + dayone_records

    print(f"LiveJournal backlog: {len(lj_records)} in scope, {lj_poetry_excluded} poetry-lyrics excluded, {len(lj_no_text)} missing source text")
    print(f"DayOne: {len(dayone_records)} in scope, {dayone_poetry_excluded} poetry-lyrics excluded, "
          f"{dayone_journal_excluded} excluded by journal filter, {len(dayone_no_text)} missing source text")
    print(f"Total population: {len(population)}")

    by_track = {}
    for r in population:
        by_track.setdefault((r["source"], r["track"]), 0)
        by_track[(r["source"], r["track"])] += 1
    for (source, track), n in sorted(by_track.items()):
        print(f"  {source} / {track}: {n}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    POPULATION_PATH.write_text(json.dumps(population, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {POPULATION_PATH}")

    audit = {
        "lj_in_scope": len(lj_records),
        "lj_poetry_excluded": lj_poetry_excluded,
        "lj_no_source_text": lj_no_text,
        "dayone_in_scope": len(dayone_records),
        "dayone_poetry_excluded": dayone_poetry_excluded,
        "dayone_no_source_text": dayone_no_text,
    }
    AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {AUDIT_PATH}")


if __name__ == "__main__":
    main()

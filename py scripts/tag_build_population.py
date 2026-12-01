#!/usr/bin/env python3
"""Step 1 of the JTI Entry Tagging pass (catalog cards only — see
JTI_Entry_Tagging_Project_Brief.md in _Personal Archaeology/Briefs and
Documentation/). Raw-source (Raw_Source_Data/) tagging is a separate,
later pass per that brief's resolved §7.2 answer (kept fully separate from
this one, not folded into the treasure-map triage call).

Builds the tagging population from two sources:

1. Already-catalogued .md cards — every file under Ideas/Fiction/*/ and
   Ideas/Essays/*/. Keyed by path relative to Ideas/ (not bare filename —
   one real collision exists: "The JustUs League of America.md" lives in
   both Standalone Premises and Sketch & Comedy Pitches as two genuinely
   different files, so a bare-filename key would collide). Form/category
   is already known deterministically from the folder path here — the
   model is not asked to (re)classify these, same "don't ask the model for
   what we can already compute" principle as provenance injection
   elsewhere in this pipeline.

2. Staged (not-yet-integrated) drafts — sourced from
   fiction_scoring_parsed.json / essay_draft_parsed.json's "parsed" dict
   directly (the full drafting-pass output, keyed by "post_<id>"), not
   from the "clean" fiction_worthy_summaries.json/essay_drafts.json files.
   That dict is a strict superset: it includes every record the
   quote-verbatim checker flagged as well as the fully clean ones — only
   true parse failures/errored calls (7 fiction, 6 essay) have no
   reconstructable content at all and are skipped. Tagging doesn't depend
   on quote-verbatim accuracy the way the draft-review pass does, so a
   flagged quote doesn't make an entry untaggable (Carlos's call,
   2026-08-22, after the low-population-count review surfaced that 896 of
   3,208 candidate records were being silently excluded for a reason that
   doesn't actually apply to this pass). The deterministic
   "**Source material (...)**" provenance line is reconstructed here from
   each source population file's own `date` field, same as
   fiction_scoring_build_index.py/essay_draft_build_index.py do for the
   clean output, so staged entries look the same to the tagging model
   whether they came from the clean file or the flagged one.

   Excludes any post_id already backtick-cited in an existing .md card or
   anywhere in story_idea_inventory.md (same dedup convention as
   fiction_scoring_build_population.py) — those have already been
   integrated since the draft pass ran, so the .md version gets tagged
   directly instead. For staged essay records, Form/subfolder is NOT yet
   known (no placement decision made) — that's a genuine open judgment
   call the tagging model makes fresh; carries the essay's already-known
   `shape` value through (from essay_draft_population.json, itself copied
   from the earlier essay_scoring pass) as a hint field for the
   index-build step to use instead of re-asking the model, same override
   principle as #1's category.

Usage:
    ./tag_build_population.py             # build, write output
    ./tag_build_population.py --dry-run    # report counts only

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

WORKING_FOLDER = paths.WORKING_FOLDER
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
IDEAS_DIR = ARCHIVE_DIR / "Catalog"

BATCHING_DIR = ARCHIVE_DIR / "Archive Index"
INVENTORY_PATH = BATCHING_DIR / "story_idea_inventory.md"
FICTION_SCORING_POPULATION_PATH = BATCHING_DIR / "fiction_scoring_population.json"
FICTION_SCORING_PARSED_PATH = BATCHING_DIR / "fiction_scoring_parsed.json"
ESSAY_DRAFT_POPULATION_PATH = BATCHING_DIR / "essay_draft_population.json"
ESSAY_DRAFT_PARSED_PATH = BATCHING_DIR / "essay_draft_parsed.json"

OUT_DIR = BATCHING_DIR
POPULATION_PATH = OUT_DIR / "tag_population.json"
AUDIT_PATH = OUT_DIR / "tag_build_population_audit.json"

BACKTICK_ID_RE = re.compile(r"`(\d{4,7})`")
TOP_LEVELS = ["Fiction", "Essays"]

OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]
SOURCE_TYPE_LABEL = "LiveJournal"


def formatted_date(raw_date):
    """'2003-05-29 20:10:57' -> '05.29.2003'. Same as
    fiction_scoring_build_index.py/essay_draft_build_index.py."""
    try:
        return datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%m.%d.%Y")
    except ValueError:
        return f"?{raw_date}"


def with_provenance(detailed_description, raw_date):
    line = f"**Source material ({SOURCE_TYPE_LABEL}, {formatted_date(raw_date)}):**"
    return f"{line}\n\n{detailed_description}"


def collect_md_cards():
    records = []
    collisions = {}
    seen_names = {}
    for top_level in TOP_LEVELS:
        top_dir = IDEAS_DIR / top_level
        if not top_dir.is_dir():
            continue
        for path in sorted(top_dir.rglob("*.md")):
            subfolder = path.parent.name
            rel_key = str(path.relative_to(IDEAS_DIR))
            text = path.read_text(encoding="utf-8")
            records.append(
                {
                    "collection": "catalog_card_md",
                    "key": rel_key,
                    "top_level": top_level,
                    "subfolder": subfolder,
                    "category": f"{top_level}/{subfolder}",
                    "text": text,
                }
            )
            seen_names.setdefault(path.name, []).append(rel_key)

    for name, keys in seen_names.items():
        if len(keys) > 1:
            collisions[name] = keys
    return records, collisions


def ids_from_md_files():
    hits = {}
    for path in sorted([_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        text = path.read_text(encoding="utf-8")
        for m in BACKTICK_ID_RE.finditer(text):
            pid = int(m.group(1))
            hits.setdefault(pid, []).append(str(path.relative_to(IDEAS_DIR)))
    return hits


def ids_from_inventory():
    if not INVENTORY_PATH.exists():
        return {}
    text = INVENTORY_PATH.read_text(encoding="utf-8")
    return {int(m.group(1)): True for m in BACKTICK_ID_RE.finditer(text)}


def assemble_staged_text(title, summary, detailed_description, questions):
    lines = [f"Title: {title}", f"Summary: {summary}", "", detailed_description, "", "Open Questions:"]
    for i, q in enumerate(questions, start=1):
        if q:
            lines.append(f"{i}. {q}")
    return "\n".join(lines)


def collect_staged_collection(population_path, parsed_path, top_level, custom_id_prefix, shape_lookup=None):
    """Shared logic for fiction_scoring_* and essay_draft_*: join the
    scoring/draft pass's own population (for post_id/date, and shape where
    applicable) against its parsed.json's "parsed" dict (for the actual
    drafted content), keeping every post_id that has ANY parseable record —
    clean or flagged — and only dropping true errors/parse-failures."""
    population = json.loads(population_path.read_text(encoding="utf-8"))
    parsed = json.loads(parsed_path.read_text(encoding="utf-8"))["parsed"]

    by_post = {}
    for rec in population:
        by_post.setdefault(rec["post_id"], rec)  # first date/metadata wins if duplicated

    records = []
    no_content = []
    for post_id, rec in by_post.items():
        custom_id = f"{custom_id_prefix}{post_id}"
        drafted = parsed.get(custom_id)
        if drafted is None:
            no_content.append(post_id)
            continue
        questions = [drafted.get(f"open_question_{i}") for i in range(1, 6)]
        description = with_provenance(drafted["detailed_description"], rec["date"])
        text = assemble_staged_text(drafted["title"], drafted["summary"], description, questions)
        records.append(
            {
                "collection": "catalog_card_staged",
                "post_id": post_id,
                # 418 post_ids were independently classified into BOTH a
                # fiction bucket (vignette/character-concept) AND
                # essay-worthy by the treasure-map triage pass, and drafted
                # separately by each pipeline — same underlying LJ post,
                # two genuinely different drafts. post_id alone can't be
                # the tags_index.json key here (it would collide and one
                # draft would silently overwrite the other), so the key is
                # qualified by top_level.
                "key": f"{top_level}/{post_id}",
                "top_level": top_level,
                "known_shape": shape_lookup(rec) if shape_lookup else None,
                "text": text,
            }
        )
    return records, no_content


def collect_staged(already_covered):
    fiction_records, fiction_no_content = collect_staged_collection(
        FICTION_SCORING_POPULATION_PATH, FICTION_SCORING_PARSED_PATH, "Fiction", "post_"
    )
    essay_records, essay_no_content = collect_staged_collection(
        ESSAY_DRAFT_POPULATION_PATH, ESSAY_DRAFT_PARSED_PATH, "Essays", "post_", shape_lookup=lambda rec: rec.get("shape")
    )

    all_records = fiction_records + essay_records
    no_content = fiction_no_content + essay_no_content

    skipped = [r["key"] for r in all_records if r["post_id"] in already_covered]
    records = [r for r in all_records if r["post_id"] not in already_covered]
    return records, skipped, no_content


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    args = ap.parse_args()

    md_records, collisions = collect_md_cards()
    print(f"Existing .md catalog cards: {len(md_records)}")
    if collisions:
        print(f"  WARNING: {len(collisions)} filename collision(s) across subfolders (keyed by relative path, not affected): {collisions}")

    file_hits = ids_from_md_files()
    inventory_hits = ids_from_inventory()
    already_covered = set(file_hits) | set(inventory_hits)

    staged_records, skipped, no_content = collect_staged(already_covered)
    print(f"Staged records (fiction_scoring_parsed.json + essay_draft_parsed.json, clean+flagged): {len(staged_records)}")
    print(f"Staged records skipped as already-integrated (post_id cited in an .md card or the inventory): {len(skipped)}")
    print(f"Staged post_ids with no parseable content at all (true errors, excluded — nothing to tag): {len(no_content)}")

    population = md_records + staged_records
    print(f"Total population: {len(population)}")
    by_top_level = {}
    for r in population:
        by_top_level.setdefault(r["top_level"], 0)
        by_top_level[r["top_level"]] += 1
    for tl, n in sorted(by_top_level.items()):
        print(f"  {tl}: {n}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    POPULATION_PATH.write_text(json.dumps(population, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {POPULATION_PATH}")

    audit = {
        "md_card_count": len(md_records),
        "filename_collisions": collisions,
        "staged_count": len(staged_records),
        "staged_skipped_already_integrated": sorted(skipped),
        "staged_no_content_excluded": sorted(no_content),
    }
    AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {AUDIT_PATH}")


if __name__ == "__main__":
    main()

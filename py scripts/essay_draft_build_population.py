#!/usr/bin/env python3
"""Step 1 of the Essay Draft pass.

Unlike vignette/character-concept (fiction_scoring_*), essays already have a
completed scoring pass — essay_worthy_summaries.json (coherence/completeness/
clarity/composite/summary/shape/quote_density/suggested_category/
suggested_title, one record per unique post_id). This pass doesn't re-score;
it reads that file and re-runs the dedup check fresh (some of its 1,869
entries have likely been catalogued by the live-chat process since the
scoring pass ran), producing the population that still needs a full draft:
title, one-line summary, detailed description, five open questions.

Dedup convention matches fiction_scoring_build_population.py /
essay_scoring_build_population.py: a post_id counts as already-covered if
it's backtick-cited in an existing Ideas/Essays/*.md file, or cited
anywhere in the current story_idea_inventory.md.

Usage:
    ./essay_draft_build_population.py             # build, write output
    ./essay_draft_build_population.py --dry-run    # report counts only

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
ESSAY_WORTHY_SUMMARIES_PATH = JSON_WORK / "treasure_map" / "essay_worthy_summaries.json"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = OUT_DIR / "essay_draft_population.json"
AUDIT_PATH = OUT_DIR / "essay_draft_exclusion_audit.json"

CATALOG_DIR = ARCHIVE_DIR / "Catalog"
ESSAYS_DIR = CATALOG_DIR / "Essays"
INVENTORY_PATH = OUT_DIR / "story_idea_inventory.md"

BACKTICK_ID_RE = re.compile(r"`(\d{4,7})`")


def ids_from_essay_files():
    """post_id -> list of file paths citing it (backtick convention)."""
    hits = {}
    for path in sorted(ESSAYS_DIR.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for m in BACKTICK_ID_RE.finditer(text):
            pid = int(m.group(1))
            hits.setdefault(pid, []).append(str(path.relative_to(CATALOG_DIR)))
    return hits


def ids_from_inventory():
    """post_id -> True if cited anywhere in the current inventory changelog."""
    if not INVENTORY_PATH.exists():
        return {}
    text = INVENTORY_PATH.read_text(encoding="utf-8")
    return {int(m.group(1)): True for m in BACKTICK_ID_RE.finditer(text)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    args = ap.parse_args()

    scored = json.loads(ESSAY_WORTHY_SUMMARIES_PATH.read_text(encoding="utf-8"))
    unique_posts = {r["post_id"] for r in scored}
    print(f"Scored essay-worthy records: {len(scored)}")
    print(f"Unique post_ids among them: {len(unique_posts)}")

    file_hits = ids_from_essay_files()
    inventory_hits = ids_from_inventory()
    already_covered = set(file_hits) | set(inventory_hits)

    relevant_covered = already_covered & unique_posts
    print(f"Already-covered ids from Ideas/Essays/*.md backtick citations: {len(file_hits)}")
    print(f"Already-covered ids cited anywhere in story_idea_inventory.md: {len(inventory_hits)}")
    print(f"Already-covered ids that are actually in the scored pool: {len(relevant_covered)}")

    population = [r for r in scored if r["post_id"] not in already_covered]
    print(f"Population records surviving (still need a draft): {len(population)}")

    by_shape = {}
    for r in population:
        by_shape.setdefault(r["shape"], 0)
        by_shape[r["shape"]] += 1
    for shape, n in sorted(by_shape.items(), key=lambda kv: -kv[1]):
        print(f"  {shape}: {n}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    POPULATION_PATH.write_text(json.dumps(population, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {POPULATION_PATH}")

    audit = {
        "scored_total": len(scored),
        "scored_unique_posts": len(unique_posts),
        "already_covered_unique_posts": len(relevant_covered),
        "population_records": len(population),
        "covered_ids_from_essay_files": {
            str(pid): paths for pid, paths in sorted(file_hits.items()) if pid in unique_posts
        },
        "covered_ids_from_inventory": sorted(pid for pid in inventory_hits if pid in unique_posts),
    }
    AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {AUDIT_PATH}")


if __name__ == "__main__":
    main()

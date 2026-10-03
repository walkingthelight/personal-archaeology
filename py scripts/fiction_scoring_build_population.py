#!/usr/bin/env python3
"""Step 1 of the Fiction Scoring pass (vignette + character-concept buckets).

Mirrors essay_scoring_build_population.py's pattern, applied to the two
treasure_map.json buckets that have no scored/summarized subset yet
(unlike essay-worthy, which already has essay_worthy_summaries.json).

Builds the scoring population: every treasure_map.json record whose
primary_bucket is "vignette" or "character-concept", minus every post_id
already cited (backtick post-id convention) in an already-written
Ideas/Fiction/*.md file.

Reads treasure_map.json (read-only, JSON Work/treasure_map/). Writes
outputs to the JTI Batching folder, not back into treasure_map/ — this is a
separate, newer pipeline and treasure_map/ stays untouched reference data.

Usage:
    ./fiction_scoring_build_population.py             # build, write output
    ./fiction_scoring_build_population.py --dry-run    # report counts only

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

OUT_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = OUT_DIR / "fiction_scoring_population.json"
AUDIT_PATH = OUT_DIR / "fiction_scoring_exclusion_audit.json"

CATALOG_DIR = ARCHIVE_DIR / "Catalog"
FICTION_DIR = CATALOG_DIR / "Fiction"
INVENTORY_PATH = OUT_DIR / "story_idea_inventory.md"

BUCKETS = {"vignette", "character-concept"}
BACKTICK_ID_RE = re.compile(r"`(\d{4,7})`")


def ids_from_fiction_files():
    """post_id -> list of file paths citing it (backtick convention)."""
    hits = {}
    for path in sorted(FICTION_DIR.rglob("*.md")):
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
    ap.add_argument(
        "--bucket",
        choices=sorted(BUCKETS),
        default=None,
        help="restrict to one bucket instead of both (useful for sample runs)",
    )
    args = ap.parse_args()

    treasure_map = json.loads(TREASURE_MAP_PATH.read_text(encoding="utf-8"))
    wanted_buckets = {args.bucket} if args.bucket else BUCKETS
    candidates = [r for r in treasure_map if r["primary_bucket"] in wanted_buckets]
    unique_posts = {r["post_id"] for r in candidates}

    print(f"Candidate records ({'/'.join(sorted(wanted_buckets))}): {len(candidates)}")
    print(f"Unique post_ids among them: {len(unique_posts)}")

    file_hits = ids_from_fiction_files()
    inventory_hits = ids_from_inventory()
    already_covered = set(file_hits) | set(inventory_hits)

    relevant_covered = already_covered & unique_posts
    print(f"Already-covered ids from Ideas/Fiction/*.md backtick citations: {len(file_hits)}")
    print(f"Already-covered ids cited anywhere in story_idea_inventory.md: {len(inventory_hits)}")
    print(f"Already-covered ids that are actually in the candidate pool: {len(relevant_covered)}")

    population = [r for r in candidates if r["post_id"] not in already_covered]
    population_unique = {r["post_id"] for r in population}

    print(f"Population records surviving: {len(population)}")
    print(f"Population unique post_ids: {len(population_unique)}")

    by_bucket = {}
    for r in population:
        by_bucket.setdefault(r["primary_bucket"], set()).add(r["post_id"])
    for bucket, ids in sorted(by_bucket.items()):
        print(f"  {bucket}: {len(ids)}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    POPULATION_PATH.write_text(json.dumps(population, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {POPULATION_PATH}")

    audit = {
        "candidate_total_records": len(candidates),
        "candidate_unique_posts": len(unique_posts),
        "already_covered_unique_posts": len(relevant_covered),
        "population_records": len(population),
        "population_unique_posts": len(population_unique),
        "covered_ids_from_fiction_files": {
            str(pid): paths for pid, paths in sorted(file_hits.items()) if pid in unique_posts
        },
        "covered_ids_from_inventory": sorted(pid for pid in inventory_hits if pid in unique_posts),
    }
    AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {AUDIT_PATH}")


if __name__ == "__main__":
    main()

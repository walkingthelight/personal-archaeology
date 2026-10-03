#!/usr/bin/env python3
"""Step 1 of the Essay-Worthy Backlog Scoring project (Part C — see
Essay_Scoring_Backlog_Brief.md, JSON Work/JSON Work folder, section 11).

Builds the scoring population: every treasure_map.json record classified
essay-worthy, minus every post_id already "covered" — either because it's
cited (backtick post-id convention) in an already-written Ideas/Essays/*.md
file, or because it was explicitly read-and-held/excluded/folded in an
essay-worthy-batch changelog paragraph in any of the three story idea
inventory files (current + two dated snapshots).

Usage:
    ./essay_scoring_build_population.py             # build, write output
    ./essay_scoring_build_population.py --dry-run    # report counts only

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
OUT_DIR = JSON_WORK / "treasure_map"
POPULATION_PATH = OUT_DIR / "essay_scoring_population.json"
AUDIT_PATH = OUT_DIR / "essay_scoring_exclusion_audit.json"

CATALOG_DIR = ARCHIVE_DIR / "Catalog"
ESSAYS_DIR = CATALOG_DIR / "Essays"
ARCHIVE_INDEX_DIR = ARCHIVE_DIR / "Archive Index"
INVENTORY_FILES = [
    ARCHIVE_INDEX_DIR / "story_idea_inventory.md",
    ARCHIVE_INDEX_DIR / "2026.07.04 story_idea_inventory.md",
    ARCHIVE_INDEX_DIR / "2026.08.31 story_idea_inventory.md",
]

BACKTICK_ID_RE = re.compile(r"`(\d{4,7})`")
PARAGRAPH_SPLIT_RE = re.compile(r"(?=^\*Updated )", re.MULTILINE)


def ids_from_essay_files():
    """post_id -> list of file paths citing it (backtick convention)."""
    hits = {}
    for path in sorted(ESSAYS_DIR.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for m in BACKTICK_ID_RE.finditer(text):
            pid = int(m.group(1))
            hits.setdefault(pid, []).append(str(path.relative_to(CATALOG_DIR)))
    return hits


def ids_from_changelog_paragraphs():
    """post_id -> list of 'file.md#paragraph-first-line' provenance strings.

    Only paragraphs whose header line (the '*Updated ...' line) mentions
    essay-worthy are scanned, matching the brief's original batch-changelog
    exclusion instruction (Section 3.2b), re-run against all three inventory
    files rather than just the original 2026.07.04 snapshot (Section 11).
    """
    hits = {}
    for path in INVENTORY_FILES:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        paragraphs = PARAGRAPH_SPLIT_RE.split(text)
        for para in paragraphs:
            header_line = para.split("\n", 1)[0]
            if "essay-worthy" not in header_line.lower():
                continue
            header_snippet = header_line.strip()[:80]
            for m in BACKTICK_ID_RE.finditer(para):
                pid = int(m.group(1))
                hits.setdefault(pid, []).append(f"{path.name}: {header_snippet}")
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    args = ap.parse_args()

    treasure_map = json.loads(TREASURE_MAP_PATH.read_text(encoding="utf-8"))
    essay_worthy = [r for r in treasure_map if "essay-worthy" in r["classification"]]
    unique_posts = {r["post_id"] for r in essay_worthy}

    print(f"Essay-worthy records (post+comment level): {len(essay_worthy)}")
    print(f"Unique post_ids among them: {len(unique_posts)}")

    file_hits = ids_from_essay_files()
    changelog_hits = ids_from_changelog_paragraphs()

    already_covered = set(file_hits) | set(changelog_hits)
    print(f"Already-covered ids from Essays/*.md backtick citations: {len(file_hits)}")
    print(f"Already-covered ids from essay-worthy changelog paragraphs: {len(changelog_hits)}")
    print(f"Already-covered ids (union): {len(already_covered)}")

    # Restrict the audit/exclusion set to ids that actually matter (i.e. ones
    # that would otherwise be in the essay-worthy population) — a covered id
    # from a non-LJ-essay-worthy source (e.g. a Fiction file quoting a year)
    # is irrelevant noise, not a real exclusion.
    relevant_covered = already_covered & unique_posts
    print(f"Already-covered ids that are actually in the essay-worthy pool: {len(relevant_covered)}")

    population = [r for r in essay_worthy if r["post_id"] not in already_covered]
    population_unique_posts = {r["post_id"] for r in population}

    print(f"Population records surviving: {len(population)}")
    print(f"Population unique post_ids: {len(population_unique_posts)}")
    print("(sanity check target: ~1,954 unique post_ids per current changelog status)")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    POPULATION_PATH.write_text(json.dumps(population, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {POPULATION_PATH}")

    audit = {
        "essay_worthy_total_records": len(essay_worthy),
        "essay_worthy_unique_posts": len(unique_posts),
        "already_covered_unique_posts": len(relevant_covered),
        "population_records": len(population),
        "population_unique_posts": len(population_unique_posts),
        "covered_ids_from_essay_files": {
            str(pid): paths for pid, paths in sorted(file_hits.items()) if pid in unique_posts
        },
        "covered_ids_from_changelog": {
            str(pid): paras for pid, paras in sorted(changelog_hits.items()) if pid in unique_posts
        },
    }
    AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {AUDIT_PATH}")


if __name__ == "__main__":
    main()

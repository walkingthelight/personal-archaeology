#!/usr/bin/env python3
"""Step 5 (final) of the JTI Entry Tagging pass (catalog cards only).

Joins tag_population.json + tag_manifest.json + tag_parsed.json into the
three deliverables from JTI_Entry_Tagging_Project_Brief.md §4, written to
JTI Batching/ (not _Personal Archaeology/Archive Catalog/ — that folder is
empty; the brief's paths describe a planned reorg that hasn't happened,
confirmed with Carlos 2026-08-22):

- tags_index.json — keyed by filename (catalog_card_md entries, relative
  to Ideas/) or post_id (catalog_card_staged entries) — same join keys
  used everywhere else in this pipeline. Only records with no unresolved
  problems are included; anything flagged/errored goes to tag_pending.json
  for review/retry instead, same conservative policy as the drafting
  passes.
- tag_candidates_queue.json — every motif/person candidate proposed by any
  parsed record (clean OR flagged — a candidate proposal is usually still
  valid even if some other field on that record had an issue), for the
  batch review step (brief §5.4). Not merged into tags_index.json's
  canonical fields.
- persons_index.json — the seeded canonical registry (aliases/relationship
  are human-curated, never touched here) gets each matched person's
  `entries` list updated with every catalog key that tagged them.

Deterministic overrides applied here, never trusted from the model even
though it was asked for them uniformly (same principle as provenance
injection in the drafting passes — don't ask the model to guess what's
already known):
- catalog_card_md entries: category is replaced with the real folder path.
- catalog_card_staged Fiction entries + catalog_card_md Fiction entries:
  shape is forced to null (Fiction has no shape axis).
- catalog_card_staged Essay entries with a known_shape from the earlier
  essay_scoring pass: shape is replaced with that value.

Lineage entries are checked against the real corpus (every actual .md stem
under Ideas/) — a lineage filename the model invented that doesn't
actually exist is a real fabrication risk (same spirit as the drafting
pass's quote-verbatim check, just for filenames instead of quotes) and is
flagged, not silently kept.

Usage:
    ./tag_build_index.py             # build and write all three files
    ./tag_build_index.py --dry-run   # report counts, write nothing

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

WORKING_FOLDER = paths.WORKING_FOLDER
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
IDEAS_DIR = ARCHIVE_DIR / "Catalog"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = OUT_DIR / "tag_population.json"
MANIFEST_PATH = OUT_DIR / "tag_manifest.json"
PARSED_PATH = OUT_DIR / "tag_parsed.json"
STATE_PATH = OUT_DIR / "tag_batch_state.json"

TAGS_INDEX_PATH = OUT_DIR / "tags_index.json"
CANDIDATES_QUEUE_PATH = OUT_DIR / "tag_candidates_queue.json"
PERSONS_INDEX_PATH = OUT_DIR / "persons_index.json"
PENDING_PATH = OUT_DIR / "tag_pending.json"

TODAY = datetime.date.today().isoformat()


def real_md_stems():
    return {p.stem for p in [_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    args = ap.parse_args()

    population = json.loads(POPULATION_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    parsed = parsed_data["parsed"]
    # tag_fetch_results.py's own field-level validation (required fields,
    # 1-5 quality range, category/shape/status/provenance against their
    # real closed enums) — a custom_id landing here means the model's
    # response had a real problem beyond just lineage. Confirmed necessary
    # on the full run: without checking this, 3 responses with raw model
    # reasoning leaked into category/shape/status/provenance (a self-
    # correction gone wrong) would have been written into tags_index.json
    # as if clean, since this function's own checks only ever covered
    # lineage.
    fetch_flagged = parsed_data.get("flagged", {})

    if STATE_PATH.exists():
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if state.get("sample"):
            sample_keys = list(manifest.keys())[: state["sample"]]
            manifest = {k: manifest[k] for k in sample_keys}
            print(f"(sample run detected: restricting to the {len(manifest)} manifest entries actually submitted)")

    pop_by_key = {}
    for rec in population:
        if rec["collection"] == "catalog_card_md":
            pop_by_key[("md", rec["key"])] = rec
        else:
            pop_by_key[("staged", rec["key"])] = rec

    real_stems = real_md_stems()

    tags_index = {}
    pending = []
    motif_candidates = []
    person_candidates = []

    for custom_id, manifest_entry in manifest.items():
        model_record = parsed.get(custom_id)
        if model_record is None:
            pending.append({"custom_id": custom_id, "key": manifest_entry["key"], "reason": "errored_or_missing"})
            continue

        is_md = manifest_entry["collection"] == "catalog_card_md"
        top_level = manifest_entry["top_level"]

        category = manifest_entry["known_category"] if is_md else model_record["category"]

        if top_level == "Fiction":
            shape = None
        elif not is_md and manifest_entry.get("known_shape"):
            shape = manifest_entry["known_shape"]
        else:
            shape = model_record["shape"]

        bad_lineage = [name for name in model_record["lineage"] if name not in real_stems]
        good_lineage = [name for name in model_record["lineage"] if name in real_stems]

        problems = list(fetch_flagged.get(custom_id, []))
        if bad_lineage:
            problems.append(f"lineage names not found in real catalog: {bad_lineage}")

        entry = {
            "collection": "catalog_card",
            "category": category,
            "quality": {
                "structure": model_record["quality_structure"],
                "developed": model_record["quality_developed"],
                "wit": model_record["quality_wit"],
            },
            "shape": shape,
            "motifs": model_record["motifs"],
            "provenance": model_record["provenance"],
            "lineage": good_lineage,
            "status": model_record["status"],
            "persons": model_record["persons"],
            "tagged_date": TODAY,
        }

        if problems:
            pending.append({"custom_id": custom_id, "key": manifest_entry["key"], "reason": "flagged", "problems": problems, "entry": entry})
        else:
            tags_index[str(manifest_entry["key"])] = entry

        for term in model_record["motif_candidates"]:
            motif_candidates.append({"term": term, "proposed_by": manifest_entry["key"], "date": TODAY})
        for cand in model_record["person_candidates"]:
            person_candidates.append(
                {
                    "name_as_written": cand["name_as_written"],
                    "proposed_by": manifest_entry["key"],
                    "context_snippet": cand["context_snippet"],
                    "date": TODAY,
                }
            )

    print(f"Manifest entries: {len(manifest)}")
    print(f"tags_index.json entries (clean): {len(tags_index)}")
    print(f"Pending (flagged/errored): {len(pending)}")
    print(f"Motif candidates proposed: {len(motif_candidates)}")
    print(f"Person candidates proposed: {len(person_candidates)}")

    # persons_index.json: seeded, human-curated aliases/relationship stay
    # untouched — only append this run's tagged entries to each matched
    # person's `entries` list.
    persons_index = json.loads(PERSONS_INDEX_PATH.read_text(encoding="utf-8")) if PERSONS_INDEX_PATH.exists() else {}
    for key, entry in tags_index.items():
        for pid in entry["persons"]:
            if pid not in persons_index:
                print(f"  WARNING: model produced unknown canonical person id {pid!r} on {key!r} — not in persons_index.json, skipping entries-list update")
                continue
            if key not in persons_index[pid]["entries"]:
                persons_index[pid]["entries"].append(key)

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    TAGS_INDEX_PATH.write_text(json.dumps(tags_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {TAGS_INDEX_PATH}")

    PENDING_PATH.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PENDING_PATH}")

    existing_queue = json.loads(CANDIDATES_QUEUE_PATH.read_text(encoding="utf-8")) if CANDIDATES_QUEUE_PATH.exists() else {"motif_candidates": [], "person_candidates": []}
    existing_queue["motif_candidates"].extend(motif_candidates)
    existing_queue["person_candidates"].extend(person_candidates)
    CANDIDATES_QUEUE_PATH.write_text(json.dumps(existing_queue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {CANDIDATES_QUEUE_PATH}")

    PERSONS_INDEX_PATH.write_text(json.dumps(persons_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PERSONS_INDEX_PATH}")


if __name__ == "__main__":
    main()

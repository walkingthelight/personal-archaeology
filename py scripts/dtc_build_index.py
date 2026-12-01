#!/usr/bin/env python3
"""Step 5 (final) of the Draft+Tag Combined (DTC) pass.

Writes two kinds of output from one merged draft+score+tag pass:
- dtc_drafts.json — the new catalog-card draft content (title/summary/
  detailed_description/open_questions, plus whichever rubric the entry's
  track carries — fiction 5-axis, essay 3-score, or none for "reduced"),
  in the same shape as fiction_worthy_summaries.json/essay_drafts.json.
  Deterministic provenance line prepended from the population's own
  known source+date (LiveJournal vs Day One) — never asked of the model.
- tags_index.json / persons_index.json / tag_candidates_queue.json —
  updated exactly like tag_build_index.py does for the catalog-card
  tagging pass, same schema, same lineage-against-real-filenames
  validation, same fetch-time-flagged-problems check.

Keyed by "{Form top_level}/{source identifier}" in tags_index.json (e.g.
"Fiction/705905" for an LJ post, "Essays/E0AC58402F804435BA45617B53A4B164"
for a Day One entry) — Form/top_level comes from the model's own category
call (nothing pre-exists to override it from, unlike the original tagging
pass's already-placed .md cards). provenance is deterministic (source is
already known from dtc_population.json), never model-derived.

Usage:
    ./dtc_build_index.py             # build and write all outputs
    ./dtc_build_index.py --dry-run   # report counts, write nothing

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
POPULATION_PATH = OUT_DIR / "dtc_population.json"
MANIFEST_PATH = OUT_DIR / "dtc_manifest.json"
PARSED_PATH = OUT_DIR / "dtc_parsed.json"
STATE_PATH = OUT_DIR / "dtc_batch_state.json"

DRAFTS_PATH = OUT_DIR / "dtc_drafts.json"
PENDING_PATH = OUT_DIR / "dtc_pending.json"
TAGS_INDEX_PATH = OUT_DIR / "tags_index.json"
CANDIDATES_QUEUE_PATH = OUT_DIR / "tag_candidates_queue.json"
PERSONS_INDEX_PATH = OUT_DIR / "persons_index.json"

TODAY = datetime.date.today().isoformat()
SOURCE_LABEL = {"livejournal": "LiveJournal", "dayone": "Day One"}


def formatted_date(raw_date):
    try:
        return datetime.datetime.strptime(raw_date[:10], "%Y-%m-%d").strftime("%m.%d.%Y")
    except ValueError:
        return f"?{raw_date}"


def with_provenance(detailed_description, source, raw_date):
    label = SOURCE_LABEL[source]
    date_str = formatted_date(raw_date) if raw_date else "date unknown"
    line = f"**Source material ({label}, {date_str}):**"
    return f"{line}\n\n{detailed_description}"


def real_md_stems():
    return {p.stem for p in [_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]}


def top_level_from_category(category):
    # "Fiction: X" / "Essays: Y" -> "Fiction" / "Essays"
    if category.startswith("Fiction"):
        return "Fiction"
    if category.startswith("Essays"):
        return "Essays"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    args = ap.parse_args()

    population = json.loads(POPULATION_PATH.read_text(encoding="utf-8"))
    pop_by_key = {(r["source"], r["key"]): r for r in population}

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    parsed = parsed_data["parsed"]
    fetch_flagged = parsed_data.get("flagged", {})

    if STATE_PATH.exists():
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if state.get("sample"):
            sample_keys = list(manifest.keys())[: state["sample"]]
            manifest = {k: manifest[k] for k in sample_keys}
            print(f"(sample run detected: restricting to the {len(manifest)} manifest entries actually submitted)")

    real_stems = real_md_stems()

    drafts = []
    tags_index = json.loads(TAGS_INDEX_PATH.read_text(encoding="utf-8")) if TAGS_INDEX_PATH.exists() else {}
    pending = []
    motif_candidates = []
    person_candidates = []

    for custom_id, m in manifest.items():
        model_record = parsed.get(custom_id)
        pop_rec = pop_by_key[(m["source"], m["key"])]

        if model_record is None:
            pending.append({"custom_id": custom_id, "key": m["key"], "source": m["source"], "reason": "errored_or_missing"})
            continue

        problems = list(fetch_flagged.get(custom_id, []))

        bad_lineage = [name for name in model_record["lineage"] if name not in real_stems]
        good_lineage = [name for name in model_record["lineage"] if name in real_stems]
        if bad_lineage:
            problems.append(f"lineage names not found in real catalog: {bad_lineage}")

        top_level = top_level_from_category(model_record["category"])
        if top_level is None:
            problems.append(f"category doesn't map to a known top-level: {model_record['category']!r}")

        if problems:
            pending.append({
                "custom_id": custom_id, "key": m["key"], "source": m["source"],
                "reason": "flagged", "problems": problems,
            })
            continue

        # --- draft record ---
        description = with_provenance(model_record["detailed_description"], m["source"], m.get("date"))
        draft = {
            "source": m["source"],
            "key": m["key"],
            "bucket": m["bucket"],
            "track": m["track"],
            "date": m.get("date"),
            "title": model_record["title"],
            "summary": model_record["summary"],
            "detailed_description": description,
            "open_questions": [model_record[f"open_question_{i}"] for i in range(1, 6)],
        }
        if m["track"] == "fiction_full":
            for axis in ("plot", "characters", "setting", "development", "wit"):
                draft[axis] = model_record[axis]
                draft[f"{axis}_justification"] = model_record[f"{axis}_justification"]
        elif m["track"] == "essay_full":
            for axis in ("coherence", "completeness", "clarity"):
                draft[axis] = model_record[axis]
        drafts.append(draft)

        # --- tags_index.json entry ---
        tag_key = f"{top_level}/{m['key']}"
        tags_index[tag_key] = {
            "collection": "catalog_card",
            "category": model_record["category"],
            "quality": {
                "structure": model_record["quality_structure"],
                "developed": model_record["quality_developed"],
                "wit": model_record["quality_wit"],
            },
            "shape": model_record["shape"],
            "motifs": model_record["motifs"],
            "provenance": [m["source"]],
            "lineage": good_lineage,
            "status": model_record["status"],
            "persons": model_record["persons"],
            "tagged_date": TODAY,
        }

        for term in model_record["motif_candidates"]:
            motif_candidates.append({"term": term, "proposed_by": tag_key, "date": TODAY})
        for cand in model_record["person_candidates"]:
            person_candidates.append({
                "name_as_written": cand["name_as_written"], "proposed_by": tag_key,
                "context_snippet": cand["context_snippet"], "date": TODAY,
            })

    print(f"Manifest entries: {len(manifest)}")
    print(f"Drafts written (clean): {len(drafts)}")
    print(f"Pending (flagged/errored): {len(pending)}")
    print(f"Motif candidates proposed: {len(motif_candidates)}")
    print(f"Person candidates proposed: {len(person_candidates)}")

    persons_index = json.loads(PERSONS_INDEX_PATH.read_text(encoding="utf-8")) if PERSONS_INDEX_PATH.exists() else {}
    for tag_key, entry in tags_index.items():
        for pid in entry["persons"]:
            if pid not in persons_index:
                print(f"  WARNING: unknown canonical person id {pid!r} on {tag_key!r} — skipping entries-list update")
                continue
            if tag_key not in persons_index[pid]["entries"]:
                persons_index[pid]["entries"].append(tag_key)

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    DRAFTS_PATH.write_text(json.dumps(drafts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {DRAFTS_PATH}")

    PENDING_PATH.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PENDING_PATH}")

    TAGS_INDEX_PATH.write_text(json.dumps(tags_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {TAGS_INDEX_PATH}")

    existing_queue = json.loads(CANDIDATES_QUEUE_PATH.read_text(encoding="utf-8")) if CANDIDATES_QUEUE_PATH.exists() else {"motif_candidates": [], "person_candidates": []}
    existing_queue["motif_candidates"].extend(motif_candidates)
    existing_queue["person_candidates"].extend(person_candidates)
    CANDIDATES_QUEUE_PATH.write_text(json.dumps(existing_queue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {CANDIDATES_QUEUE_PATH}")

    PERSONS_INDEX_PATH.write_text(json.dumps(persons_index, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PERSONS_INDEX_PATH}")


if __name__ == "__main__":
    main()

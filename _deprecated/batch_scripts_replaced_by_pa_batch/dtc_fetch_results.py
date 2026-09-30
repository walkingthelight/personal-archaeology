#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' dtc fetch` (pa/batch/runner.py + pa/passes/dtc.py).
# Verified byte-identical to this script's output by tests/test_dtc_equivalence.py (golden files generated from this file); the one deliberate difference is noted in CHANGELOG.md. Moved from: py scripts/dtc_fetch_results.py.
"""Step 4 of the Draft+Tag Combined (DTC) pass.

Track-aware parser: fiction_full/essay_full/reduced each expect a
different field set (manifest.json's "track" per custom_id says which).
Every lesson learned from the catalog-card tagging pass is applied from
the start here, not discovered again:
- Reject outright any response with more than one ===ENTRY: marker (model
  self-correction leaving its uncorrected first draft in place).
- Only "core" fields are required — motif_candidate_1..5/person_candidate_
  1..8 are optional (a model that's done listing candidates sometimes
  just stops instead of writing "none" into every remaining slot).
- category/shape/status validated against real enums, not just presence.
- motifs (both canonical tags and proposed candidates) validated for
  *shape* — must look like a lowercase-hyphenated term, never a sentence,
  title, or name. This was only caught after the fact in the tagging
  pass's own candidate-review cleanup; caught from the start here.
- lineage and candidate fields use "|", not comma.

provenance is never parsed from the model at all — it's known
deterministically from which source file the entry came from, and is
injected in dtc_build_index.py, same "don't ask the model to guess what's
already known" principle as every deterministic field in this pipeline.

Usage:
    ./dtc_fetch_results.py             # poll until done, then parse
    ./dtc_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

WORKING_FOLDER = Path("/Users/carlosdeleon/_Claude Working Folder")
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
IDEAS_DIR = ARCHIVE_DIR / "Catalog"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
STATE_PATH = OUT_DIR / "dtc_batch_state.json"
MANIFEST_PATH = OUT_DIR / "dtc_manifest.json"
PARSED_PATH = OUT_DIR / "dtc_parsed.json"

SHAPE_VALUES = {"single-thesis-essay", "day-narrative", "quote-heavy", "meme-or-qa-format", "punditry", "other"}
STATUS_RE = re.compile(r"^(standalone|flagged-for-review|cross-ref-pending|superseded-by:.+)$")
MOTIF_SHAPE_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

DRAFT_COMMON_FIELDS = ["title", "summary", "detailed_description"] + [f"open_question_{i}" for i in range(1, 6)]

FICTION_RUBRIC_FIELDS = ["plot", "plot_justification", "characters", "characters_justification",
                          "setting", "setting_justification", "development", "development_justification",
                          "wit", "wit_justification"]
ESSAY_RUBRIC_FIELDS = ["coherence", "completeness", "clarity"]

TAG_COMMON_FIELDS = ["category", "quality_structure", "quality_developed", "quality_wit",
                     "motifs", "lineage", "status", "persons"]

MOTIF_CANDIDATE_FIELDS = [f"motif_candidate_{i}" for i in range(1, 6)]
PERSON_CANDIDATE_FIELDS = [f"person_candidate_{i}" for i in range(1, 9)]
CANDIDATE_FIELDS = MOTIF_CANDIDATE_FIELDS + PERSON_CANDIDATE_FIELDS

TRACK_FIELDS = {
    "fiction_full": DRAFT_COMMON_FIELDS + FICTION_RUBRIC_FIELDS + TAG_COMMON_FIELDS + CANDIDATE_FIELDS,
    "essay_full": DRAFT_COMMON_FIELDS + ESSAY_RUBRIC_FIELDS + TAG_COMMON_FIELDS + ["shape"] + CANDIDATE_FIELDS,
    "reduced": DRAFT_COMMON_FIELDS + TAG_COMMON_FIELDS + CANDIDATE_FIELDS,
}

TRACK_QUALITY_INT_FIELDS = {
    "fiction_full": ["plot", "characters", "setting", "development", "wit", "quality_structure", "quality_developed", "quality_wit"],
    "essay_full": ["coherence", "completeness", "clarity", "quality_structure", "quality_developed", "quality_wit"],
    "reduced": ["quality_structure", "quality_developed", "quality_wit"],
}


def valid_categories():
    out = set()
    for top_level in ("Fiction", "Essays"):
        top_dir = IDEAS_DIR / top_level
        if not top_dir.is_dir():
            continue
        for sub in top_dir.iterdir():
            if sub.is_dir():
                out.add(f"{top_level}: {sub.name}")
    return out


VALID_CATEGORIES = valid_categories()


def split_list(raw, sep=","):
    raw = raw.strip()
    if not raw or raw.lower() in ("none", "n/a", "null"):
        return []
    return [item.strip() for item in raw.split(sep) if item.strip()]


def parse_motif_candidates(values):
    return [v for f in MOTIF_CANDIDATE_FIELDS if (v := values.get(f, "").strip()) and v.lower() not in ("none", "n/a", "null")]


def parse_person_candidates(values):
    out = []
    for f in PERSON_CANDIDATE_FIELDS:
        raw = values.get(f, "").strip()
        if not raw or raw.lower() in ("none", "n/a", "null"):
            continue
        if "|" in raw:
            name, context = raw.split("|", 1)
            out.append({"name_as_written": name.strip(), "context_snippet": context.strip()})
        else:
            out.append({"name_as_written": raw, "context_snippet": ""})
    return out


def parse_response_text(text, track):
    if text.count("===ENTRY:") > 1:
        return None, ["response contains more than one ===ENTRY: block — likely mid-answer self-correction, discarding entirely"]

    fields = TRACK_FIELDS[track]
    field_marker_re = re.compile(r"(?<![a-zA-Z_])(" + "|".join(fields) + r")\s*:\s*", re.IGNORECASE)

    ordered = []
    seen = set()
    for m in field_marker_re.finditer(text):
        field = m.group(1).lower()
        if field in seen:
            continue
        seen.add(field)
        ordered.append((field, m.start(), m.end()))
    ordered.sort(key=lambda t: t[1])

    values = {}
    for i, (field, marker_start, val_start) in enumerate(ordered):
        val_end = ordered[i + 1][1] if i + 1 < len(ordered) else len(text)
        raw_val = text[val_start:val_end].strip()
        raw_val = re.sub(r"[,\s]+$", "", raw_val)
        values[field] = raw_val

    core_fields = [f for f in fields if f not in CANDIDATE_FIELDS]
    missing = [f for f in core_fields if f not in values]
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = {"track": track}

    for f in ("title", "summary", "detailed_description"):
        record[f] = values[f].strip()
        if not record[f]:
            problems.append(f"{f} is empty")

    for i in range(1, 6):
        f = f"open_question_{i}"
        record[f] = values[f].strip()
        if not record[f]:
            problems.append(f"{f} is empty")

    if track == "fiction_full":
        for f in ("plot_justification", "characters_justification", "setting_justification",
                   "development_justification", "wit_justification"):
            record[f] = values[f].strip()
    if track == "essay_full":
        pass  # no justification fields for essay rubric

    for f in TRACK_QUALITY_INT_FIELDS[track]:
        try:
            n = int(re.match(r"\d+", values[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {values[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    record["category"] = values["category"].strip()
    if not record["category"]:
        problems.append("category is empty")
    elif record["category"] not in VALID_CATEGORIES:
        problems.append(f"category not a recognized value: {record['category']!r}")

    if track == "essay_full":
        shape_raw = values["shape"].strip()
        record["shape"] = None if shape_raw.lower() in ("n/a", "none", "") else shape_raw
        if record["shape"] is not None and record["shape"] not in SHAPE_VALUES:
            problems.append(f"shape not a recognized value: {record['shape']!r}")
    else:
        record["shape"] = None

    record["motifs"] = split_list(values["motifs"])
    bad_motif_shape = [m for m in record["motifs"] if not MOTIF_SHAPE_RE.match(m)]
    if bad_motif_shape:
        problems.append(f"motifs not shaped like hyphenated tags: {bad_motif_shape}")

    record["lineage"] = split_list(values["lineage"], sep="|")

    record["status"] = values["status"].strip()
    if not record["status"]:
        problems.append("status is empty")
    elif not STATUS_RE.match(record["status"]):
        problems.append(f"status not a recognized value: {record['status']!r}")

    record["persons"] = split_list(values["persons"])

    record["motif_candidates"] = parse_motif_candidates(values)
    bad_candidate_shape = [m for m in record["motif_candidates"] if not MOTIF_SHAPE_RE.match(m)]
    if bad_candidate_shape:
        problems.append(f"motif_candidates not shaped like hyphenated tags: {bad_candidate_shape}")

    record["person_candidates"] = parse_person_candidates(values)

    return record, problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--poll-interval", type=int, default=60, help="seconds between status checks")
    ap.add_argument("--no-wait", action="store_true", help="check status once, exit instead of polling")
    args = ap.parse_args()

    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    client = anthropic.Anthropic()
    batch_id = state["batch_id"]

    while True:
        batch = client.messages.batches.retrieve(batch_id)
        print(f"status: {batch.processing_status} — {batch.request_counts}")
        if batch.processing_status == "ended":
            break
        if args.no_wait:
            print("not ended yet; exiting (--no-wait)")
            return
        time.sleep(args.poll_interval)

    parsed = {}
    flagged = {}
    errors = []
    for result in client.messages.batches.results(batch_id):
        custom_id = result.custom_id
        if result.result.type != "succeeded":
            errors.append({"custom_id": custom_id, "type": result.result.type})
            continue
        track = manifest[custom_id]["track"]
        text = "".join(b.text for b in result.result.message.content if b.type == "text")
        record, problems = parse_response_text(text, track)
        if record is None:
            errors.append({"custom_id": custom_id, "type": "parse_failed", "problems": problems, "raw_text": text})
            continue

        parsed[custom_id] = record
        if problems:
            flagged[custom_id] = problems

    requested_ids = set(manifest.keys())
    if state.get("sample"):
        requested_ids = set(list(manifest.keys())[: state["sample"]])
    responded_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
    missing = sorted(requested_ids - responded_ids)

    print(f"Succeeded + parsed: {len(parsed)}")
    print(f"Parsed but flagged with problems: {len(flagged)}")
    print(f"Errored/parse-failed calls: {len(errors)}")
    print(f"Missing entirely (no response at all): {len(missing)}")
    if missing:
        print("First few missing:", missing[:10])
    if flagged:
        print("First few flagged:")
        for cid, probs in list(flagged.items())[:5]:
            print(f"  {cid}: {probs}")

    out = {"parsed": parsed, "flagged": flagged, "errors": errors, "missing": missing}
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

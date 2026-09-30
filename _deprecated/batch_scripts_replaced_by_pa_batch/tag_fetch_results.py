#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' tag fetch` (pa/passes/tag.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/tag_fetch_results.py.
"""Step 4 of the JTI Entry Tagging pass (catalog cards only).

Polls the batch created by tag_submit_batch.py until it ends, then parses
the plain-text delimited output (marker-scan parser, same approach as
fiction_scoring_fetch_results.py/essay_draft_fetch_results.py — robust to
a field running onto the same line as the next one).

No quote-verbatim checking here (unlike the drafting passes) — this pass
doesn't ask the model to quote the source, only to classify/match against
reference lists, so there's nothing to verify against the source text the
same way. Validation: required fields present, quality scores parseable
1-5 ints, and category/shape/status/provenance are checked against their
real closed enums (not just "non-empty") — confirmed necessary on the full
3,082-entry run, where a handful of responses leaked raw model reasoning
("Essays: Self & Psychology or Relationships & Love. It's about...")
directly into these fields instead of a clean enum value. Any response
containing more than one ===ENTRY: block is rejected outright rather than
parsed at all — that pattern means the model caught itself mid-answer and
restarted, and the contamination isn't reliably confined to fields after
the restart marker.

Usage:
    ./tag_fetch_results.py             # poll until done, then parse
    ./tag_fetch_results.py --no-wait   # check status once, exit if not ended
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
STATE_PATH = OUT_DIR / "tag_batch_state.json"
MANIFEST_PATH = OUT_DIR / "tag_manifest.json"
PARSED_PATH = OUT_DIR / "tag_parsed.json"

SHAPE_VALUES = {"single-thesis-essay", "day-narrative", "quote-heavy", "meme-or-qa-format", "punditry", "other"}
PROVENANCE_VALUES = {"livejournal", "dayone", "ohlife", "gkeep", "vlog", "chat-pitch"}
STATUS_RE = re.compile(r"^(standalone|flagged-for-review|cross-ref-pending|superseded-by:.+)$")


def valid_categories():
    """{'Fiction: Speculative & Game Premises', ...} — read live from the
    real folder names, same ground-truth-over-hardcoding approach as
    tag_build_requests.py's real_subfolders()."""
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

MOTIF_CANDIDATE_FIELDS = [f"motif_candidate_{i}" for i in range(1, 6)]
PERSON_CANDIDATE_FIELDS = [f"person_candidate_{i}" for i in range(1, 9)]

FIELDS = [
    "category",
    "quality_structure",
    "quality_developed",
    "quality_wit",
    "shape",
    "motifs",
    "provenance",
    "lineage",
    "status",
    "persons",
    *MOTIF_CANDIDATE_FIELDS,
    *PERSON_CANDIDATE_FIELDS,
]

FIELD_MARKER_RE = re.compile(
    r"(?<![a-zA-Z_])(" + "|".join(FIELDS) + r")\s*:\s*",
    re.IGNORECASE,
)

QUALITY_FIELDS = ["quality_structure", "quality_developed", "quality_wit"]


def split_list(raw, sep=","):
    raw = raw.strip()
    if not raw or raw.lower() in ("none", "n/a", "null"):
        return []
    return [item.strip() for item in raw.split(sep) if item.strip()]


def parse_motif_candidates(values):
    out = []
    for f in MOTIF_CANDIDATE_FIELDS:
        raw = values.get(f, "").strip()
        if raw and raw.lower() not in ("none", "n/a", "null"):
            out.append(raw)
    return out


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


def parse_response_text(text):
    """Returns (record_dict, list_of_problems). record_dict is None if any
    required field is entirely missing (not just malformed), or if the
    response contains more than one ===ENTRY:...=== marker."""
    # A second ===ENTRY: marker means the model caught itself mid-answer
    # and restarted with a corrected block (confirmed on real output: one
    # entry showed a first draft using an invented motif term, followed by
    # "Note: ...correcting below" and a full second ===ENTRY: block with
    # the right term). A naive first-field-wins parse would silently keep
    # the model's OWN uncorrected draft. Worse, on at least one entry the
    # contamination wasn't confined to a clean two-block split at all —
    # raw deliberation text ("Essays: Self & Psychology or Relationships &
    # Love. It's about...") leaked directly into category/shape/lineage
    # even before any restart marker appeared. Since the damage isn't
    # reliably confined to fields after the marker, the whole response is
    # untrustworthy — reject outright rather than trying to salvage any
    # field from it, and let it go through the normal retry path instead.
    if text.count("===ENTRY:") > 1:
        return None, ["response contains more than one ===ENTRY: block — likely mid-answer self-correction, discarding entirely"]

    ordered = []
    seen = set()
    for m in FIELD_MARKER_RE.finditer(text):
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

    # Candidate slots are optional in practice: a model that's done listing
    # real candidates sometimes stops instead of writing "none" into every
    # remaining unused slot (confirmed on 4 real entries, all with a clean
    # end_turn and reasonable output length — not truncation). An absent
    # trailing slot is unambiguous (no more candidates) so only the core
    # schema fields are actually required.
    core_fields = [f for f in FIELDS if f not in MOTIF_CANDIDATE_FIELDS and f not in PERSON_CANDIDATE_FIELDS]
    missing = [f for f in core_fields if f not in values]
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = {}

    record["category"] = values["category"].strip()
    if not record["category"]:
        problems.append("category is empty")
    elif record["category"] not in VALID_CATEGORIES:
        problems.append(f"category not a recognized value: {record['category']!r}")

    for f in QUALITY_FIELDS:
        try:
            n = int(re.match(r"\d+", values[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {values[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    shape_raw = values["shape"].strip()
    record["shape"] = None if shape_raw.lower() in ("n/a", "none", "") else shape_raw
    if record["shape"] is not None and record["shape"] not in SHAPE_VALUES:
        problems.append(f"shape not a recognized value: {record['shape']!r}")

    record["motifs"] = split_list(values["motifs"])
    record["provenance"] = split_list(values["provenance"])
    if not record["provenance"]:
        problems.append("provenance is empty")
    else:
        bad_provenance = [p for p in record["provenance"] if p not in PROVENANCE_VALUES]
        if bad_provenance:
            problems.append(f"provenance not recognized: {bad_provenance}")
    record["lineage"] = split_list(values["lineage"], sep="|")

    record["status"] = values["status"].strip()
    if not record["status"]:
        problems.append("status is empty")
    elif not STATUS_RE.match(record["status"]):
        problems.append(f"status not a recognized value: {record['status']!r}")

    record["persons"] = split_list(values["persons"])
    record["motif_candidates"] = parse_motif_candidates(values)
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
        text = "".join(b.text for b in result.result.message.content if b.type == "text")
        record, problems = parse_response_text(text)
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

    out = {
        "parsed": parsed,
        "flagged": flagged,
        "errors": errors,
        "missing": missing,
    }
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

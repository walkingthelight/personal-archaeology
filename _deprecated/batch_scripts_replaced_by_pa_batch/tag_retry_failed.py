#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' tag retry` (pa/passes/tag.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/tag_retry_failed.py.
"""Retry pass for the JTI Entry Tagging pipeline (catalog cards only).

Mirrors treasuremap_retry_failed.py's pattern: entries that came back
parse_failed (per tag_fetch_results.py) get re-sent as individual
real-time (non-batch) calls with a larger max_tokens, and successful
results are merged back into tag_parsed.json's "parsed" dict, removed from
"errors".

Root cause confirmed on the full 3,082-entry run: 26 responses hit
max_tokens=2048 mid-output, always while still writing "none" into unused
person_candidate_N slots near the end of the schema — thinking + the
actual content pushed a handful of entries (longer motif lists, more real
candidates) over the cap. Unlike treasuremap's bundled post+comment calls,
every tagging request is exactly one entry, so there's no per-request unit
count to size max_tokens against — just retry at a flat larger ceiling
(4096, double the original, comfortably above the ~615-token measured
average output).

Usage:
    ./tag_retry_failed.py                              # retry everything currently in "errors"
    ./tag_retry_failed.py --custom-id card_staged_fiction_1413739
"""

import argparse
import json
import re
from pathlib import Path

import anthropic

WORKING_FOLDER = Path("/Users/carlosdeleon/_Claude Working Folder")
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
IDEAS_DIR = ARCHIVE_DIR / "Catalog"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
REQUESTS_PATH = OUT_DIR / "tag_requests.json"
PARSED_PATH = OUT_DIR / "tag_parsed.json"

RETRY_MAX_TOKENS = 4096

# --- Parser, copy-pasted verbatim from tag_fetch_results.py (this
# codebase's established no-shared-lib convention — see INVENTORY.md) ---

SHAPE_VALUES = {"single-thesis-essay", "day-narrative", "quote-heavy", "meme-or-qa-format", "punditry", "other"}
PROVENANCE_VALUES = {"livejournal", "dayone", "ohlife", "gkeep", "vlog", "chat-pitch"}
STATUS_RE = re.compile(r"^(standalone|flagged-for-review|cross-ref-pending|superseded-by:.+)$")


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

    # Candidate slots are optional in practice — see tag_fetch_results.py's
    # matching comment. Only the core schema fields are actually required.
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


# --- end copy-pasted parser ---


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--custom-id", nargs="*", help="retry only these custom_ids instead of everything in errors")
    args = ap.parse_args()

    requests = {r["custom_id"]: r for r in json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))}
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))

    if args.custom_id:
        targets = set(args.custom_id)
    else:
        targets = {e["custom_id"] for e in parsed_data["errors"]}

    print(f"Retrying {len(targets)} custom_id(s): {sorted(targets)}")

    client = anthropic.Anthropic()
    still_failing = []
    for custom_id in sorted(targets):
        params = dict(requests[custom_id]["params"])
        params["max_tokens"] = RETRY_MAX_TOKENS

        response = client.messages.create(**params)
        text = "".join(b.text for b in response.content if b.type == "text")
        record, problems = parse_response_text(text)

        print(f"  {custom_id}: stop_reason={response.stop_reason} "
              f"output_tokens={response.usage.output_tokens} record={'ok' if record else 'FAILED'} "
              f"problems={problems}")

        if record is not None:
            parsed_data["parsed"][custom_id] = record
            # A retry can supersede an earlier flag from the original
            # fetch (or clear one entirely, or introduce a new one) — the
            # stale entry must not linger, since tag_build_index.py trusts
            # this dict as-is. Missed on the first version of this script:
            # a retried record's NEW problems (or lack of them) never
            # overwrote the OLD flagged-entry, so 6 already-fixed records
            # kept showing their pre-retry problems downstream.
            if problems:
                parsed_data.setdefault("flagged", {})[custom_id] = problems
            else:
                parsed_data.get("flagged", {}).pop(custom_id, None)
        else:
            still_failing.append({"custom_id": custom_id, "type": "parse_failed", "problems": problems, "raw_text": text})

    resolved = targets - {e["custom_id"] for e in still_failing}
    parsed_data["errors"] = [e for e in parsed_data["errors"] if e["custom_id"] not in resolved] + still_failing

    PARSED_PATH.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResolved: {len(resolved)}. Still failing: {len(still_failing)}.")
    if still_failing:
        print([e["custom_id"] for e in still_failing])
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

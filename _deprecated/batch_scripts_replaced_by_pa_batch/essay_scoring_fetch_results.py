#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' essay_scoring fetch` (pa/batch/runner.py + pa/passes/essay_scoring.py).
# Verified byte-identical to this script's output by tests/test_essay_scoring_equivalence.py (golden files generated from this file). Moved from: py scripts/essay_scoring_fetch_results.py.
"""Step 4 of the Essay-Worthy Backlog Scoring project (Part C).

Polls the batch created by essay_scoring_submit_batch.py until it ends,
then parses the plain-text delimited output into structured records and
validates every submitted custom_id got a complete, parseable block back
(anti-truncation check, same spirit as treasuremap_fetch_results.py).

Each response is a single block (one post per call, unlike the original
classification pass's multi-block-per-call design), so the parser scans
line-by-line for known field labels rather than requiring the
===SCORE:<id>=== header — the model sometimes drops headers on
single-block calls when there's nothing to disambiguate.

Usage:
    ./essay_scoring_fetch_results.py             # poll until done, then parse
    ./essay_scoring_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/treasure_map"
)
STATE_PATH = OUT_DIR / "essay_scoring_batch_state.json"
MANIFEST_PATH = OUT_DIR / "essay_scoring_manifest.json"
PARSED_PATH = OUT_DIR / "essay_scoring_parsed.json"

FIELDS = [
    "coherence",
    "completeness",
    "clarity",
    "summary",
    "shape",
    "quote_density",
    "suggested_category",
    "suggested_title",
]
# Marker-scan parser rather than one-regex-per-line-per-field: a long summary
# sentence occasionally runs the model's own line break together with the
# next field on the same line (e.g. "...revealing choice., shape: day-narrative"
# instead of a clean newline before "shape:") — confirmed in the first full
# batch run, where every ^field:$-anchored regex silently missed the
# same-line field. Scanning for field-name markers anywhere in the text and
# slicing between consecutive markers is robust to either layout.
FIELD_MARKER_RE = re.compile(
    r"(?<![a-zA-Z_])(" + "|".join(FIELDS) + r")\s*:\s*",
    re.IGNORECASE,
)

VALID_SHAPES = {
    "single-thesis-essay",
    "day-narrative",
    "meme-or-qa-format",
    "quote-heavy",
    "punditry",
    "other",
}


def parse_response_text(text):
    """Returns (record_dict, list_of_problems). record_dict is None if any
    required field is entirely missing (not just malformed)."""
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
        raw_val = re.sub(r"[,\s]+$", "", raw_val)  # trailing ", " leftover before a same-line next marker
        values[field] = raw_val

    missing = [f for f in FIELDS if f not in values]
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = dict(values)

    for f in ("coherence", "completeness", "clarity"):
        try:
            n = int(re.match(r"\d+", record[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {record[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    try:
        qd = int(re.match(r"\d+", record["quote_density"]).group())
    except (AttributeError, ValueError):
        problems.append(f"quote_density not parseable as int: {record['quote_density']!r}")
        qd = None
    if qd is not None and not (0 <= qd <= 100):
        problems.append(f"quote_density out of 0-100 range: {qd}")
    record["quote_density"] = qd

    shape_norm = record["shape"].strip().lower()
    if shape_norm not in VALID_SHAPES:
        problems.append(f"shape not in valid set: {record['shape']!r}")
    record["shape"] = shape_norm

    if None in (record["coherence"], record["completeness"], record["clarity"]):
        record["composite"] = None
    else:
        record["composite"] = record["coherence"] + record["completeness"] + record["clarity"]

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
        # a --sample run only submitted the first N custom_ids from the manifest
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
        print("First few flagged:", list(flagged.items())[:5])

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

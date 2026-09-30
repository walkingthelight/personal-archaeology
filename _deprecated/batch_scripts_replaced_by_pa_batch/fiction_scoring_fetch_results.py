#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' fiction_scoring fetch` (pa/batch/runner.py + pa/passes/fiction_scoring.py; quote check in pa/batch/quotes.py).
# Verified byte-identical to this script's output by tests/test_drafting_passes_equivalence.py (golden files generated from this file). Moved from: py scripts/fiction_scoring_fetch_results.py.
"""Step 4 of the Fiction Scoring pass (vignette + character-concept buckets).

Polls the batch created by fiction_scoring_submit_batch.py until it ends,
then parses the plain-text delimited output into structured records
(marker-scan parser, same approach as essay_scoring_fetch_results.py —
robust to the model occasionally running a field onto the same line as the
next one), and verifies every quoted span embedded in detailed_description
is a genuine verbatim substring of the source post.

Score justifications no longer carry quotes (one-sentence editorial
reasoning instead, per Carlos's feedback) and aren't checked here — but
detailed_description is explicitly instructed to quote the source "directly
and often" and is meant to substitute for the source text, so its quotes
are the ones that actually matter to verify. A fabricated quote there is
worse than one in a discarded evidence field would have been: it's the
field Claude (the desktop review pass) is meant to trust without reopening
the source post.

Verification approach (same as the earlier evidence-field checker, just
retargeted): extract every double-quoted span from detailed_description,
split each span on internal ellipses (the model legitimately excerpts
non-adjacent parts of a longer quote this way — confirmed against real
output in the scoring-pass version of this check), and verify each
resulting segment is a normalized substring of the source text. A mismatch
is flagged, not dropped — the rest of the entry may still be sound, and a
human should look rather than silently lose the whole record.

Usage:
    ./fiction_scoring_fetch_results.py             # poll until done, then parse
    ./fiction_scoring_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

WORKING_FOLDER = Path("/Users/carlosdeleon/_Claude Working Folder")
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
TREASUREMAP_REQUESTS_PATH = ARCHIVE_DIR / "Excavation Tools" / "treasure_map" / "treasuremap_requests.json"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
STATE_PATH = OUT_DIR / "fiction_scoring_batch_state.json"
MANIFEST_PATH = OUT_DIR / "fiction_scoring_manifest.json"
PARSED_PATH = OUT_DIR / "fiction_scoring_parsed.json"

SCORE_FIELDS = ["plot", "characters", "setting", "development", "wit"]
JUSTIFICATION_FIELDS = [f"{f}_justification" for f in SCORE_FIELDS]
OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]

FIELDS = ["title", "category", "summary"]
for f in SCORE_FIELDS:
    FIELDS.append(f)
    FIELDS.append(f"{f}_justification")
FIELDS.append("detailed_description")
FIELDS.extend(OPEN_QUESTION_FIELDS)

FIELD_MARKER_RE = re.compile(
    r"(?<![a-zA-Z_])(" + "|".join(FIELDS) + r")\s*:\s*",
    re.IGNORECASE,
)

# Quote marks are stripped EVERYWHERE in the string, not just at the
# boundaries (originally boundary-only; widened after the essay batch showed
# ~960 false-positive flags out of 1,562 with the boundary-only version).
# Two confirmed real-output reasons quote marks appear off-boundary:
# (1) trailing sentence punctuation — the model places a comma/period inside
# a closing quote mark per standard convention even when the source's actual
# next character differs (source "live straight." vs. model's "live
# straight,", both verbatim up to that point); (2) nested/scare quotes — the
# model, already inside its own outer double-quoted excerpt, renders a
# nested quoted term with single quotes even when the source used double
# quotes for it (source: 'no longer deemed "for children."'; model: 'no
# longer deemed 'for children,'') — same words, different quote-mark style.
# Stripping quote characters everywhere is safe here: it's applied
# identically to both the candidate segment and the source text, so it only
# discards formatting, never content — the words still have to match.
ALL_QUOTES_RE = re.compile(r'["\'‘’“”]')
TRAILING_PUNCT_RE = re.compile(r"[\s,.;:!?]+$")
LEADING_PUNCT_RE = re.compile(r"^[\s,.;:!?]+")
WHITESPACE_RE = re.compile(r"\s+")
QUOTED_SPAN_RE = re.compile(r'"([^"]*)"')
ELLIPSIS_RE = re.compile(r"\.\.\.|…")

# Skip spans too short to be meaningfully "checked" as fabrication risk —
# a lone word like "IronyBear" reused as its own quoted name isn't the kind
# of factual claim this check exists to catch, and short common phrases
# occasionally collide with unrelated source text by coincidence.
MIN_CHECKABLE_LEN = 8


SLASH_LINEBREAK_RE = re.compile(r"\s+/\s+")


def normalize_for_match(text):
    # A " / " with spaces on both sides is how the model represents a real
    # line break when quoting a poem/lyric inside a field that can't contain
    # embedded newlines (confirmed against real output: source had genuine
    # "\n"-separated lines, model quoted "line / line / line"). A bare "/"
    # with no surrounding spaces (he/she, and/or) is left alone.
    text = SLASH_LINEBREAK_RE.sub(" ", text)
    text = ALL_QUOTES_RE.sub("", text)
    text = LEADING_PUNCT_RE.sub("", text)
    text = TRAILING_PUNCT_RE.sub("", text)
    return WHITESPACE_RE.sub(" ", text).strip()


def quoted_segments(text):
    """Every double-quoted span in `text`, each further split on internal
    ellipses, trimmed, and filtered to segments actually worth checking."""
    spans = QUOTED_SPAN_RE.findall(text)
    segments = []
    for span in spans:
        segments.extend(s.strip() for s in ELLIPSIS_RE.split(span) if s.strip())
    return [s for s in segments if len(normalize_for_match(s)) >= MIN_CHECKABLE_LEN]


def verify_detailed_description(detailed_description, source_text):
    """Returns a list of problems for any quoted segment in
    detailed_description that isn't a verbatim (whitespace/quote-mark
    normalized) substring of source_text."""
    problems = []
    norm_source = normalize_for_match(source_text).lower()
    for seg in quoted_segments(detailed_description):
        norm_seg = normalize_for_match(seg).lower()
        if norm_seg not in norm_source:
            problems.append(f"detailed_description quote not found verbatim in source: {seg!r}")
    return problems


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
        raw_val = re.sub(r"[,\s]+$", "", raw_val)
        values[field] = raw_val

    missing = [f for f in FIELDS if f not in values]
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = dict(values)

    for f in SCORE_FIELDS:
        try:
            n = int(re.match(r"\d+", record[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {record[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    if record["category"].strip().lower() != "fiction":
        problems.append(f"category not 'Fiction': {record['category']!r}")

    for f in ("title", "summary", "detailed_description", *JUSTIFICATION_FIELDS, *OPEN_QUESTION_FIELDS):
        if not record[f].strip():
            problems.append(f"{f} is empty")

    return record, problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--poll-interval", type=int, default=60, help="seconds between status checks")
    ap.add_argument("--no-wait", action="store_true", help="check status once, exit instead of polling")
    args = ap.parse_args()

    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    treasuremap_requests = json.loads(TREASUREMAP_REQUESTS_PATH.read_text(encoding="utf-8"))
    text_by_custom_id = {r["custom_id"]: r["params"]["messages"][0]["content"] for r in treasuremap_requests}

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

        source_text = text_by_custom_id.get(custom_id, "")
        problems = list(problems)
        if source_text:
            problems += verify_detailed_description(record["detailed_description"], source_text)
        else:
            problems.append("source text not found for detailed_description quote verification")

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

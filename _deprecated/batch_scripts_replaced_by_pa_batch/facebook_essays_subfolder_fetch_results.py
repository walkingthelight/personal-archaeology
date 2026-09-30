#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' facebook_essays_subfolder fetch` (pa/passes/facebook_essays_subfolder.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/facebook_essays_subfolder_fetch_results.py.
"""Polls the Facebook Essay Subfolder Classification batch (Call A + Call B
combined), parses the plain-text output, and runs the §5 safeguards from
`Facebook Cataloguing — Essay Subfolder Classification — Spec for Code.md`:

- Reject multi-marker/self-correcting responses outright (same rule as the
  tagging pass, same reason -- Pass 2's single most consequential parsing
  bug).
- Call A: validate `subfolder` against the real 11-name enum, exact match
  including punctuation/ampersand (`Family, Grief & Memory` has a literal
  comma -- never split on it, the whole remaining line is the value).
- Both calls: `sub_label` must be present whenever it's expected (Call A
  only when subfolder is Self & Psychology; Call B always) and absent
  otherwise.
- Anti-truncation check: every requested uid must produce a parsed record.
- Real per-unit token usage pulled from the batch result, not estimated.

No mechanical quote audit here (§5: nothing to verify against source for a
pure classification/labeling task) -- flagged records get a human look
instead.

Usage:
    ./facebook_essays_subfolder_fetch_results.py             # poll until done, then parse
    ./facebook_essays_subfolder_fetch_results.py --no-wait    # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/facebook_essays_subfolder"
)
STATE_PATH = OUT_DIR / "test_wave_batch_state.json"
MANIFEST_PATH = OUT_DIR / "test_wave_manifest.json"
CALL_A_POPULATION_PATH = OUT_DIR / "test_wave_callA.jsonl"
CALL_B_POPULATION_PATH = OUT_DIR / "test_wave_callB.jsonl"
PARSED_PATH = OUT_DIR / "test_wave_parsed.jsonl"
REPORT_PATH = OUT_DIR / "test_wave_report.json"

KNOWN_SUBFOLDERS = {
    "Family, Grief & Memory", "Media & Pop Culture Criticism", "Philosophy & Frameworks",
    "Politics, Law & Society", "Queer Identity & Bear Culture", "Race, Language & Latino Identity",
    "Relationships & Love", "Self & Psychology", "Sports", "Work, Money & Ambition", "Writing, Voice & Craft",
}
SUB_LABEL_SEED_VOCAB = {
    "adhd-neurodivergence", "attachment-relational-psychology", "shame-guilt-self-worth",
    "body-image-size", "anxiety-emotional-regulation", "grief-loss-processing",
    "identity-self-concept", "dating-singleness-psychology", "addiction-recovery-coping",
    "loneliness-isolation",
}

MARKER_RE = re.compile(r"===UID:([0-9a-fA-F-]+)===")
SINGLE_LINE_FIELDS = {"subfolder", "sub_label", "misfile_flag"}
MULTILINE_FIELDS = {"rationale"}
FIELD_LINE_RE = re.compile(r"^(subfolder|sub_label|misfile_flag|rationale):\s*(.*)$")

# Confirmed-real contamination pattern (4/491 in the Call B full run, before
# this prompt tightening): the model sometimes writes a misfile_flag line
# that talks through the possibility and then rejects it -- text present,
# but not a genuine flag. Filtered out of any downstream action list.
NEGATION_RE = re.compile(
    r"\b(no misfile|no clear misfile|no flag needed|so no\b|not a misfile|"
    r"still fits|stays (a )?(defensible|fine)|defensible|"
    r"does not (need|require) (a )?flag)\b",
    re.IGNORECASE,
)


def is_genuine_misfile(text):
    if not text or text.strip().lower() == "none":
        return False  # a second contamination pattern: the model writing the literal word "none" instead of omitting the line
    return not NEGATION_RE.search(text)


def normalize_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_block(block_text):
    lines = block_text.split("\n")
    record = {"subfolder": None, "sub_label": None, "misfile_flag": None, "rationale": None}
    problems = []
    current_field = None
    buffer = []

    def flush():
        if current_field in MULTILINE_FIELDS:
            record[current_field] = normalize_ws(" ".join(buffer))

    for line in lines:
        m = FIELD_LINE_RE.match(line)
        if m:
            flush()
            field, value = m.group(1), m.group(2)
            if field in SINGLE_LINE_FIELDS:
                record[field] = value.strip()
                current_field = None
            else:
                current_field = field
                buffer = [value]
            continue
        if current_field:
            buffer.append(line)
        elif line.strip():
            problems.append(f"unrecognized line: {line.strip()[:80]!r}")
    flush()
    return record, problems


def validate_record(call, record, problems):
    if call == "A":
        if not record["subfolder"]:
            problems.append("missing subfolder")
        elif record["subfolder"] not in KNOWN_SUBFOLDERS:
            problems.append(f"invalid subfolder: {record['subfolder']!r}")

        is_self_psych = record["subfolder"] == "Self & Psychology"
        if is_self_psych and not record["sub_label"]:
            problems.append("subfolder=Self & Psychology but sub_label missing")
        if not is_self_psych and record["sub_label"]:
            problems.append(f"sub_label present ({record['sub_label']!r}) but subfolder is not Self & Psychology")
        if record["misfile_flag"] and not is_genuine_misfile(record["misfile_flag"]):
            problems.append(f"misfile_flag contains self-negating language (informational, not fatal): {record['misfile_flag']!r}")
    else:  # call B
        if not record["sub_label"]:
            problems.append("missing sub_label")
        if record["subfolder"]:
            problems.append(f"unexpected subfolder field in Call B response: {record['subfolder']!r}")

    if record["sub_label"] and record["sub_label"] not in SUB_LABEL_SEED_VOCAB:
        problems.append(f"NEW sub_label not in seed vocab (informational, not fatal): {record['sub_label']!r}")

    if not record["rationale"]:
        problems.append("missing rationale")


def parse_response_text(text, uid, call):
    markers = MARKER_RE.findall(text)
    if len(markers) > 1:
        return None, [f"multi-marker response ({len(markers)} markers) -- rejected outright"]

    if len(markers) == 0:
        # Matches the tagging pass's own observed leniency requirement: the
        # model sometimes drops the ===UID:=== header or echoes the user
        # turn's own labels. Since each call scores exactly one known unit,
        # a missing header carries no ambiguity.
        body = re.sub(r"^(UID|TITLE|SUMMARY|DETAILED DESCRIPTION):.*\n", "", text, flags=re.MULTILINE)
    else:
        body = text.split("===UID:" + markers[0] + "===", 1)[1]

    field_restated = {}
    for field in SINGLE_LINE_FIELDS | MULTILINE_FIELDS:
        count = len(re.findall(rf"^{field}:", body, re.MULTILINE))
        if count > 1:
            field_restated[field] = count
    if field_restated:
        return None, [f"field(s) restated -- self-correcting response, rejected: {field_restated}"]

    record, problems = parse_block(body)
    validate_record(call, record, problems)
    # informational-only problems (new-vocab note) shouldn't block a real flag count downstream --
    # separated at aggregation time by prefix, kept together here for a single human read.
    record["uid"] = uid
    return record, problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--poll-interval", type=int, default=20)
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--state", default=None)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--parsed-out", default=None)
    ap.add_argument("--report-out", default=None)
    args = ap.parse_args()

    state_path = Path(args.state) if args.state else STATE_PATH
    manifest_path = Path(args.manifest) if args.manifest else MANIFEST_PATH
    parsed_out = Path(args.parsed_out) if args.parsed_out else PARSED_PATH
    report_out = Path(args.report_out) if args.report_out else REPORT_PATH

    state = json.loads(state_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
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

    records = []
    errors = []
    total_input_tokens = total_output_tokens = 0
    for result in client.messages.batches.results(batch_id):
        custom_id = result.custom_id
        m_entry = manifest[custom_id]
        uid, call = m_entry["uid"], m_entry["call"]
        if result.result.type != "succeeded":
            errors.append({"custom_id": custom_id, "uid": uid, "call": call, "type": result.result.type})
            continue
        msg = result.result.message
        text = "".join(b.text for b in msg.content if b.type == "text")
        usage = msg.usage
        total_input_tokens += usage.input_tokens
        total_output_tokens += usage.output_tokens

        record, problems = parse_response_text(text, uid, call)
        row = {
            "uid": uid, "call": call, "custom_id": custom_id, **m_entry,
            "record": record, "problems": problems,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "raw_text": text,
        }
        records.append(row)

    requested = {m["uid"]: m["call"] for m in manifest.values()}
    got_uids = {r["uid"] for r in records} | {e["uid"] for e in errors}
    missing = set(requested) - got_uids

    INFORMATIONAL_MARKERS = ("NEW sub_label not in seed vocab", "self-negating language")

    def real_problems(r):
        return [p for p in r["problems"] if not any(m in p for m in INFORMATIONAL_MARKERS)]

    clean = [r for r in records if not real_problems(r)]
    flagged = [r for r in records if real_problems(r)]
    new_vocab = [r for r in records if r["record"] and any("NEW sub_label" in p for p in r["problems"])]
    call_a = [r for r in records if r["call"] == "A"]
    call_b = [r for r in records if r["call"] == "B"]
    a_self_psych = [r for r in call_a if r["record"] and r["record"].get("subfolder") == "Self & Psychology"]
    a_misfile_flags = [r for r in call_a if r["record"] and is_genuine_misfile(r["record"].get("misfile_flag"))]
    misfile_flags = [r for r in call_b if r["record"] and is_genuine_misfile(r["record"].get("misfile_flag"))]

    n = len(records)
    print()
    print("=== Test wave results ===")
    print(f"Requested: {len(requested)}  Succeeded: {n}  API errors: {len(errors)}  Missing: {len(missing)}")
    print(f"Call A: {len(call_a)}  Call B: {len(call_b)}")
    print(f"Clean (no real problems): {len(clean)}  Flagged: {len(flagged)}")
    print(f"Call A units landing in Self & Psychology: {len(a_self_psych)} of {len(call_a)}")
    print(f"Proposed sub_labels NOT in the 10-term seed vocab: {len(new_vocab)}")
    print(f"Call A misfile_flags raised (genuine, negation-filtered): {len(a_misfile_flags)}")
    print(f"Call B misfile_flags raised (genuine, negation-filtered): {len(misfile_flags)}")
    if n:
        print(f"Avg input tokens/unit: {total_input_tokens/n:.0f}  Avg output tokens/unit: {total_output_tokens/n:.0f}")
        print(f"Total input tokens: {total_input_tokens}  Total output tokens: {total_output_tokens}")
    if missing:
        print(f"MISSING uids: {sorted(missing)}")
    if flagged:
        print("\n=== Flagged units (real problems) ===")
        for r in flagged:
            print(f"  [{r['call']}] {r['uid']} -> {real_problems(r)}")
    if new_vocab:
        print("\n=== New sub_label proposals (not in seed vocab) ===")
        for r in new_vocab:
            print(f"  [{r['call']}] {r['uid']} -> {r['record']['sub_label']!r}  (rationale: {r['record']['rationale']})")
    if a_misfile_flags:
        print("\n=== Call A misfile_flags (advisory -- corrects the subfolder pick) ===")
        for r in a_misfile_flags:
            print(f"  {r['uid']} (picked {r['record']['subfolder']!r}) -> {r['record']['misfile_flag']}")
    if misfile_flags:
        print("\n=== Call B misfile_flags (advisory) ===")
        for r in misfile_flags:
            print(f"  {r['uid']} [{r.get('filename')}] -> {r['record']['misfile_flag']}")

    report = {
        "requested": len(requested), "succeeded": n, "errors": len(errors), "missing": sorted(missing),
        "call_a": len(call_a), "call_b": len(call_b),
        "clean": len(clean), "flagged": len(flagged),
        "call_a_self_psychology": len(a_self_psych), "new_sub_labels": len(new_vocab),
        "call_a_misfile_flags": len(a_misfile_flags), "call_b_misfile_flags": len(misfile_flags),
        "total_input_tokens": total_input_tokens, "total_output_tokens": total_output_tokens,
        "avg_input_tokens": total_input_tokens / n if n else 0,
        "avg_output_tokens": total_output_tokens / n if n else 0,
    }
    report_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with parsed_out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nWrote {parsed_out}")
    print(f"Wrote {report_out}")


if __name__ == "__main__":
    main()

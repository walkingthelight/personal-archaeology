#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' facebook_vignette fetch` (pa/passes/facebook_vignette.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/facebook_vignette_fetch_results.py.
"""Polls the Vignette Subcategory Classification batch, parses the plain-text
output, and runs the house safeguards: reject multi-marker/self-correcting
responses outright, require both fields present, anti-truncation check
(every requested uid produces a record), real measured token usage. No
quote audit (pure labeling task, nothing to verify against source, per
spec §3/§5) -- but do read a sample of rationales for actual quality, not
just parse success.

Usage:
    ./facebook_vignette_fetch_results.py             # poll until done, then parse
    ./facebook_vignette_fetch_results.py --no-wait    # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/facebook_vignette_subcategory"
)
STATE_PATH = OUT_DIR / "vignette_prototype_batch_state.json"
MANIFEST_PATH = OUT_DIR / "vignette_prototype_manifest.json"
PARSED_PATH = OUT_DIR / "vignette_prototype_parsed.jsonl"
REPORT_PATH = OUT_DIR / "vignette_prototype_report.json"

MARKER_RE = re.compile(r"===UID:([0-9a-fA-F-]+)===")
FIELD_LINE_RE = re.compile(r"^(proposed_label|rationale):\s*(.*)$")


def normalize_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_block(block_text):
    lines = block_text.split("\n")
    record = {"proposed_label": None, "rationale": None}
    problems = []
    current_field = None
    buffer = []
    first_content_line_seen = False

    def flush():
        if current_field == "rationale":
            record["rationale"] = normalize_ws(" ".join(buffer))

    for line in lines:
        m = FIELD_LINE_RE.match(line)
        # Lenient fallback (confirmed real in the prototype, 1/25): the model
        # occasionally drops the "proposed_label:" prefix on an otherwise
        # well-formed response, writing the bare label as the block's first
        # line before a correctly-prefixed "rationale:" line. Treat exactly
        # that one shape as the label rather than flagging a recoverable
        # response as missing data.
        if not m and not first_content_line_seen and line.strip() and record["proposed_label"] is None:
            first_content_line_seen = True
            record["proposed_label"] = line.strip()
            continue
        if line.strip():
            first_content_line_seen = True
        if m:
            flush()
            field, value = m.group(1), m.group(2)
            if field == "proposed_label":
                record["proposed_label"] = value.strip()
                current_field = None
            else:
                current_field = "rationale"
                buffer = [value]
            continue
        if current_field:
            buffer.append(line)
        elif line.strip():
            problems.append(f"unrecognized line: {line.strip()[:80]!r}")
    flush()
    return record, problems


def parse_response_text(text, uid):
    markers = MARKER_RE.findall(text)
    if len(markers) > 1:
        return None, [f"multi-marker response ({len(markers)} markers) -- rejected outright"]

    if len(markers) == 0:
        body = re.sub(r"^(UID|TITLE|SUMMARY|DETAILED DESCRIPTION):.*\n", "", text, flags=re.MULTILINE)
    else:
        body = text.split("===UID:" + markers[0] + "===", 1)[1]

    for field in ("proposed_label", "rationale"):
        count = len(re.findall(rf"^{field}:", body, re.MULTILINE))
        if count > 1:
            return None, [f"{field} restated {count} times -- self-correcting response, rejected"]

    record, problems = parse_block(body)
    if not record["proposed_label"]:
        problems.append("missing proposed_label")
    if not record["rationale"]:
        problems.append("missing rationale")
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
        uid, corpus = m_entry["uid"], m_entry["corpus"]
        if result.result.type != "succeeded":
            errors.append({"custom_id": custom_id, "uid": uid, "corpus": corpus, "type": result.result.type})
            continue
        msg = result.result.message
        text = "".join(b.text for b in msg.content if b.type == "text")
        usage = msg.usage
        total_input_tokens += usage.input_tokens
        total_output_tokens += usage.output_tokens

        record, problems = parse_response_text(text, uid)
        row = {
            "uid": uid, "corpus": corpus, "custom_id": custom_id,
            "record": record, "problems": problems,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "raw_text": text,
        }
        records.append(row)

    requested = {m["uid"] for m in manifest.values()}
    got_uids = {r["uid"] for r in records} | {e["uid"] for e in errors}
    missing = requested - got_uids

    clean = [r for r in records if not r["problems"]]
    flagged = [r for r in records if r["problems"]]

    n = len(records)
    print()
    print("=== Vignette results ===")
    print(f"Requested: {len(requested)}  Succeeded: {n}  API errors: {len(errors)}  Missing: {len(missing)}")
    print(f"Clean: {len(clean)}  Flagged: {len(flagged)}")
    if n:
        print(f"Avg input tokens/unit: {total_input_tokens/n:.0f}  Avg output tokens/unit: {total_output_tokens/n:.0f}")
        print(f"Total input tokens: {total_input_tokens}  Total output tokens: {total_output_tokens}")
    if missing:
        print(f"MISSING uids: {sorted(missing)}")
    if flagged:
        print("\n=== Flagged units ===")
        for r in flagged:
            print(f"  {r['uid']} [{r['corpus']}] -> {r['problems']}")
    print("\n=== Proposed labels ===")
    for r in records:
        if r["record"] and r["record"].get("proposed_label"):
            print(f"  [{r['corpus']}] {r['record']['proposed_label']!r} -- {r['record']['rationale']}")

    report = {
        "requested": len(requested), "succeeded": n, "errors": len(errors), "missing": sorted(missing),
        "clean": len(clean), "flagged": len(flagged),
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

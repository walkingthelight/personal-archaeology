#!/usr/bin/python3
"""Stage 3 of the production Resonance-by-API pass.

Polls the batch created by phaseB_resonance_submit_batch.py until it ends,
then parses each result according to its unit's shape (Shape A: cluster
review, list of found links + a completion count; Shape B: a single
confirm/reject judgment on one pre-identified pair).

Two real truncation checks are applied:
  1. Standard: every submitted custom_id got a real completion block back,
     not a max_tokens cutoff mid-thinking (also checked directly via
     `stop_reason == "max_tokens"`).
  2. Shape-A-specific (spec's Fix 4): the completion block's stated
     `links_confirmed` count is checked against the ACTUAL number of
     ===LINK=== blocks present in the raw output.

CORRECTED after the production run: `cards_considered` is NOT a truncation
signal at any magnitude, despite the spec's original expectation that it
would be. The 5-unit validation batch showed a benign off-by-1 undercount;
the full production run then showed off-by-2-through-8 gaps on larger
clusters that were first treated as real truncation and sent through
`phaseB_resonance_retry_failed.py` at 64,000 max_tokens (vs. the original
~13k-20k) -- every retried unit finished at a small fraction of that budget
(max observed 13,265/64,000) and the SAME discrepancy persisted regardless.
That rules out truncation conclusively: the model is simply unreliable at
self-reporting a raw count of cards read, worsening with cluster size,
unrelated to whether its actual analysis is complete. Recorded as an
informational note now, never gates anything.

Usage:
    ./phaseB_resonance_fetch_results.py             # poll until done, then parse
    ./phaseB_resonance_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
STATE_PATH = OUT_DIR / "resonance_batch_state.json"
MANIFEST_PATH = OUT_DIR / "resonance_manifest.json"
PARSED_PATH = OUT_DIR / "resonance_parsed.json"

SHAPE_A_TYPES = {
    "main_partition_cluster", "giant_subcluster_small_medium",
    "giant_residual_theme_batch", "tier2_secondary_cluster", "tag_motif_cluster",
}
SHAPE_B_TYPES = {"tier3_micro_cluster"}

LINK_BLOCK_RE = re.compile(
    r"===LINK===\s*\n(.*?)(?=\n===LINK===|\n===COMPLETION===|\Z)", re.DOTALL
)
COMPLETION_RE = re.compile(
    r"===COMPLETION===\s*\ncards_considered:\s*(\d+)\s*\nlinks_confirmed:\s*(\d+)"
)


def parse_shape_a(text, unit_size):
    link_blocks = LINK_BLOCK_RE.findall(text)
    links = []
    for block in link_blocks:
        a = re.search(r"card_a:\s*(.+)", block)
        b = re.search(r"card_b:\s*(.+)", block)
        sm = re.search(r"shared_mechanism:\s*(.+)", block)
        conf = re.search(r"confidence:\s*(high|medium|low)", block, re.IGNORECASE)
        links.append({
            "card_a": a.group(1).strip() if a else None,
            "card_b": b.group(1).strip() if b else None,
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        })

    completion_match = COMPLETION_RE.search(text)
    completion = None
    if completion_match:
        completion = {
            "cards_considered": int(completion_match.group(1)),
            "links_confirmed": int(completion_match.group(2)),
        }

    problems = []
    notes = []
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    else:
        # cards_considered is NEVER a reliable truncation signal, at any
        # magnitude -- proven, not assumed. The 5-unit validation batch
        # showed a consistent off-by-1 undercount with no real truncation
        # (links_confirmed matched the actual LINK-block count; the full
        # member list was verified as sent). The production run's retry
        # pass then showed off-by-2-through-8 discrepancies on larger
        # clusters that PERSISTED even after re-running each one directly
        # with 64,000 max_tokens (vs. the original ~13k-20k) -- every retried
        # unit finished at a small fraction of that budget (max observed
        # 13,265/64,000), proving the gap isn't a budget/truncation issue at
        # all. It's the model being unreliable at self-reporting a raw count
        # of items read, worsening with cluster size, unrelated to whether
        # the actual analysis (the LINK blocks) is complete. Recorded as an
        # informational note regardless of size; never gates anything.
        diff = abs(completion["cards_considered"] - unit_size)
        if diff > 0:
            notes.append(f"cards_considered={completion['cards_considered']} vs unit size {unit_size} "
                         f"(off by {diff} -- known unreliable self-report, not treated as truncation)")
        if completion["links_confirmed"] != len(links):
            problems.append(f"links_confirmed={completion['links_confirmed']} != actual LINK blocks parsed ({len(links)}) -- Fix 4 check")
    for i, link in enumerate(links):
        if not link["card_a"] or not link["card_b"] or not link["shared_mechanism"]:
            problems.append(f"link #{i} missing a required field: {link}")

    return links, completion, problems, notes


def parse_shape_b(text):
    v = re.search(r"verdict:\s*(confirm|reject)", text, re.IGNORECASE)
    sm = re.search(r"shared_mechanism:\s*(.+)", text)
    conf = re.search(r"confidence:\s*(high|medium|low)", text, re.IGNORECASE)

    verdict = v.group(1).lower() if v else None
    record = {
        "verdict": verdict,
        "shared_mechanism": sm.group(1).strip() if sm else None,
        "confidence": conf.group(1).lower() if conf else None,
    }

    problems = []
    if verdict is None:
        problems.append("no verdict found -- likely truncated or malformed")
    elif verdict == "confirm" and not record["shared_mechanism"]:
        problems.append("verdict=confirm but shared_mechanism missing (required when confirming)")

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
        unit_info = manifest.get(custom_id)
        if unit_info is None:
            errors.append({"custom_id": custom_id, "type": "not_in_manifest"})
            continue

        if result.result.type != "succeeded":
            errors.append({"custom_id": custom_id, "type": result.result.type})
            continue

        message = result.result.message
        if message.stop_reason == "max_tokens":
            errors.append({"custom_id": custom_id, "type": "max_tokens_truncated",
                            "usage": {"input_tokens": message.usage.input_tokens,
                                      "output_tokens": message.usage.output_tokens}})
            continue

        text = "".join(b.text for b in message.content if b.type == "text")
        unit_type = unit_info["unit_type"]

        if unit_type in SHAPE_A_TYPES:
            links, completion, problems, notes = parse_shape_a(text, unit_info["size"])
            record = {"unit_type": unit_type, "links": links, "completion": completion, "notes": notes}
        elif unit_type in SHAPE_B_TYPES:
            record, problems = parse_shape_b(text)
            record["unit_type"] = unit_type
            record["members"] = unit_info["members"]
        else:
            errors.append({"custom_id": custom_id, "type": f"unknown_unit_type:{unit_type}"})
            continue

        parsed[custom_id] = record
        if problems:
            flagged[custom_id] = {"problems": problems, "raw_text": text}

    requested_ids = set(manifest.keys())
    if state.get("sample"):
        requested_ids = set(list(manifest.keys())[: state["sample"]])
    responded_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
    missing = sorted(requested_ids - responded_ids)

    print(f"\nSucceeded + parsed: {len(parsed)}")
    print(f"Parsed but flagged with problems: {len(flagged)}")
    print(f"Errored/truncated calls: {len(errors)}")
    print(f"Missing entirely (no response at all): {len(missing)}")
    if missing:
        print("First few missing:", missing[:10])
    if errors:
        print("First few errors:")
        for e in errors[:5]:
            print(f"  {e}")
    if flagged:
        print("First few flagged:")
        for cid, info in list(flagged.items())[:5]:
            print(f"  {cid}: {info['problems']}")

    total_links_confirmed = sum(len(r["links"]) for r in parsed.values() if r.get("unit_type") in SHAPE_A_TYPES)
    total_shape_b_confirms = sum(1 for r in parsed.values() if r.get("verdict") == "confirm")
    zero_link_units = sum(1 for r in parsed.values() if r.get("unit_type") in SHAPE_A_TYPES and len(r["links"]) == 0)
    shape_a_unit_count = sum(1 for r in parsed.values() if r.get("unit_type") in SHAPE_A_TYPES)

    print(f"\nShape A links confirmed (raw, across {shape_a_unit_count} parsed units): {total_links_confirmed}")
    print(f"Shape A units with zero confirmed links: {zero_link_units} / {shape_a_unit_count}")
    print(f"Shape B pairs confirmed: {total_shape_b_confirms}")

    out = {
        "parsed": parsed,
        "flagged": flagged,
        "errors": errors,
        "missing": missing,
        "summary": {
            "total_links_confirmed_shape_a": total_links_confirmed,
            "shape_b_confirms": total_shape_b_confirms,
            "shape_a_zero_link_units": zero_link_units,
            "shape_a_unit_count": shape_a_unit_count,
        },
    }
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

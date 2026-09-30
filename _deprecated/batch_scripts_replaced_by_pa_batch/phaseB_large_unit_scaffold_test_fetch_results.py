#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' resonance_large_unit_scaffold_test fetch` (pa/passes/resonance_large_unit_scaffold_test.py; runner in pa/batch/). (the scaffold test is a finished experiment: `pa_batch.py resonance_large_unit_scaffold_test fetch`)
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/phaseB_large_unit_scaffold_test_fetch_results.py.
"""Polls the §3 large-unit scaffold test batch until it ends, then parses
each of the 4 results (Shape C: ===VERDICT:<n>=== blocks against a
numbered pair list, per `phaseB_large_unit_scaffold_test_build_requests.py`).

Checks the four axes §7 finalized for this test:
  1. Recall -- does every submitted pair (1..edge_count, no gaps, no dupes)
     get an explicit ===VERDICT:<n>=== block? This is the real structural
     check (matching a pair index against the manifest's edge list), not
     the model's self-reported `pairs_reviewed` count -- the original
     production pass already proved a self-reported count is not a
     reliable truncation signal on its own.
  2. Output completeness -- stop_reason != "max_tokens", and a real
     ===COMPLETION=== block present at all (its absence is the strongest
     truncation signal).
  3. Precision -- not scored mechanically; this script surfaces every
     confirmed pair's shared_mechanism text for a human/Desktop read,
     particularly unit 481's, against the specific-claim rubric.
  4. Recall/precision by model -- results are kept separate per custom_id
     (unit x model) so Opus 5.5 vs Sonnet 5 can be compared directly.

Usage:
    ./phaseB_large_unit_scaffold_test_fetch_results.py             # poll until done, then parse
    ./phaseB_large_unit_scaffold_test_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
STATE_PATH = OUT_DIR / "large_unit_scaffold_test_batch_state.json"
MANIFEST_PATH = OUT_DIR / "large_unit_scaffold_test_manifest.json"
PARSED_PATH = OUT_DIR / "large_unit_scaffold_test_parsed.json"

VERDICT_BLOCK_RE = re.compile(
    r"===VERDICT:(\d+)===\s*\n(.*?)(?=\n===VERDICT:|\n===COMPLETION===|\Z)", re.DOTALL
)
COMPLETION_RE = re.compile(
    r"===COMPLETION===\s*\npairs_reviewed:\s*(\d+)\s*\npairs_confirmed:\s*(\d+)"
)


def parse_shape_c(text, expected_edge_count):
    blocks = VERDICT_BLOCK_RE.findall(text)
    verdicts = {}
    for n_str, block in blocks:
        n = int(n_str)
        v = re.search(r"verdict:\s*(confirm|reject)", block, re.IGNORECASE)
        sm = re.search(r"shared_mechanism:\s*(.+)", block)
        conf = re.search(r"confidence:\s*(high|medium|low)", block, re.IGNORECASE)
        verdicts[n] = {
            "verdict": v.group(1).lower() if v else None,
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        }

    completion_match = COMPLETION_RE.search(text)
    completion = None
    if completion_match:
        completion = {
            "pairs_reviewed": int(completion_match.group(1)),
            "pairs_confirmed": int(completion_match.group(2)),
        }

    problems = []
    expected_indices = set(range(1, expected_edge_count + 1))
    got_indices = set(verdicts.keys())
    missing_indices = sorted(expected_indices - got_indices)
    extra_indices = sorted(got_indices - expected_indices)
    if missing_indices:
        problems.append(f"{len(missing_indices)} pair(s) never got a verdict block "
                         f"(missing indices, first 20): {missing_indices[:20]}")
    if extra_indices:
        problems.append(f"verdict blocks for out-of-range indices: {extra_indices[:20]}")
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    else:
        actual_confirmed = sum(1 for v in verdicts.values() if v["verdict"] == "confirm")
        if completion["pairs_confirmed"] != actual_confirmed:
            problems.append(f"pairs_confirmed={completion['pairs_confirmed']} != actual confirm-verdict "
                             f"blocks parsed ({actual_confirmed})")
        if completion["pairs_reviewed"] != len(verdicts):
            problems.append(f"pairs_reviewed={completion['pairs_reviewed']} != actual VERDICT blocks parsed "
                             f"({len(verdicts)}) -- self-report mismatch, informational")
    for n, v in verdicts.items():
        if v["verdict"] is None:
            problems.append(f"pair #{n} block present but no parseable verdict")
        elif v["verdict"] == "confirm" and not v["shared_mechanism"]:
            problems.append(f"pair #{n} verdict=confirm but shared_mechanism missing")

    return verdicts, completion, problems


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
        print(f"status: {batch.processing_status} -- {batch.request_counts}")
        if batch.processing_status == "ended":
            break
        if args.no_wait:
            print("not ended yet; exiting (--no-wait)")
            return
        time.sleep(args.poll_interval)

    parsed = {}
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
        truncated = message.stop_reason == "max_tokens"
        text = "".join(b.text for b in message.content if b.type == "text")

        verdicts, completion, problems = parse_shape_c(text, unit_info["edge_count"])
        if truncated:
            problems.insert(0, f"stop_reason=max_tokens -- output_tokens={message.usage.output_tokens}/"
                                f"{unit_info['max_tokens']}")

        confirmed_pairs = []
        for n, v in verdicts.items():
            if v["verdict"] == "confirm":
                edge = unit_info["edges"][n - 1]
                confirmed_pairs.append({
                    "pair_index": n, "card_a": edge["card_a"], "card_b": edge["card_b"],
                    "shared_mechanism": v["shared_mechanism"], "confidence": v["confidence"],
                })

        parsed[custom_id] = {
            "unit_index": unit_info["unit_index"], "model": unit_info["model"],
            "edge_count": unit_info["edge_count"], "verdicts_parsed": len(verdicts),
            "confirmed_count": len(confirmed_pairs), "confirmed_pairs": confirmed_pairs,
            "completion": completion, "problems": problems,
            "stop_reason": message.stop_reason,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens},
        }

    print(f"\nSucceeded + parsed: {len(parsed)} / {len(manifest)}")
    print(f"Errored calls: {len(errors)}")
    if errors:
        for e in errors:
            print(f"  {e}")

    for custom_id, r in sorted(parsed.items()):
        status = "CLEAN" if not r["problems"] else "FLAGGED"
        print(f"\n[{status}] {custom_id} (unit {r['unit_index']}, {r['model']}): "
              f"{r['verdicts_parsed']}/{r['edge_count']} verdicts parsed, "
              f"{r['confirmed_count']} confirmed, stop_reason={r['stop_reason']}, "
              f"output_tokens={r['usage']['output_tokens']}")
        for p in r["problems"]:
            print(f"    PROBLEM: {p}")

    out = {"parsed": parsed, "errors": errors}
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

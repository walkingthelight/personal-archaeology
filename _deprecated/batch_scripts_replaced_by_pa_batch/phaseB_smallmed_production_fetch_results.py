#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' resonance_smallmed fetch` (pa/passes/resonance_smallmed.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/phaseB_smallmed_production_fetch_results.py.
"""
phaseB_smallmed_production_fetch_results.py

Polls the 478-request production small/medium resonance batch until it
ends, then parses each result. Two shapes, per
`phaseB_smallmed_production_build_requests.py`:
  - Shape A (3-49 card clusters): zero or more ===LINK=== blocks plus a
    ===COMPLETION=== block (cards_considered / links_confirmed).
  - Shape B (2-card units): a single verdict: confirm|reject block, no
    LINK/COMPLETION structure.

Writes `smallmed_production_parsed.json` -- confirmed links only, ready
for the same human/Desktop precision spot-check and write-back
(`step2_apply_reciprocal_edits.py`) the large-unit pass uses. This
script does NOT apply write-back itself.

Usage:
    ./phaseB_smallmed_production_fetch_results.py             # poll until done, then parse
    ./phaseB_smallmed_production_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa.passes.resonance import parse_shape_a_members as parse_shape_a, parse_shape_b_links as parse_shape_b  # noqa: E402

ARCHIVE_INDEX = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
STATE_PATH = ARCHIVE_INDEX / "smallmed_production_batch_state.json"
MANIFEST_PATH = ARCHIVE_INDEX / "smallmed_production_manifest.json"
PARSED_PATH = ARCHIVE_INDEX / "smallmed_production_parsed.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--poll-interval", type=int, default=90, help="seconds between status checks")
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

        if unit_info["shape"] == "A":
            links, completion, problems = parse_shape_a(text, unit_info)
        else:
            links, completion, problems = parse_shape_b(text, unit_info)

        if truncated:
            problems.insert(0, f"stop_reason=max_tokens -- output_tokens={message.usage.output_tokens}/"
                                f"{unit_info['max_tokens']}")

        parsed[custom_id] = {
            "unit_index": unit_info["unit_index"], "shape": unit_info["shape"], "size": unit_info["size"],
            "confirmed_count": len(links), "confirmed_links": links,
            "completion": completion, "problems": problems, "stop_reason": message.stop_reason,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens},
        }

    print(f"\nSucceeded + parsed: {len(parsed)} / {len(manifest)}")
    print(f"Errored calls: {len(errors)}")
    if errors:
        for e in errors:
            print(f"  {e}")

    total_confirmed = 0
    flagged = 0
    for custom_id, r in sorted(parsed.items(), key=lambda kv: kv[1]["unit_index"]):
        status = "CLEAN" if not r["problems"] else "FLAGGED"
        if r["problems"]:
            flagged += 1
        total_confirmed += r["confirmed_count"]
        if r["problems"]:
            print(f"[{status}] {custom_id} (shape {r['shape']}, size {r['size']}): "
                  f"{r['confirmed_count']} confirmed, stop_reason={r['stop_reason']}")
            for p in r["problems"]:
                print(f"    PROBLEM: {p}")

    print(f"\nUnits flagged with problems: {flagged} / {len(parsed)}")
    print(f"Total confirmed links across all units: {total_confirmed}")

    out = {"parsed": parsed, "errors": errors}
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

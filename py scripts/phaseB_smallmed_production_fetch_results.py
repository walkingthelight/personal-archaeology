#!/usr/bin/env python3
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
import time
from pathlib import Path

import anthropic

ARCHIVE_INDEX = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
STATE_PATH = ARCHIVE_INDEX / "smallmed_production_batch_state.json"
MANIFEST_PATH = ARCHIVE_INDEX / "smallmed_production_manifest.json"
PARSED_PATH = ARCHIVE_INDEX / "smallmed_production_parsed.json"

LINK_BLOCK_RE = re.compile(r"===LINK===\s*\n(.*?)(?=\n===LINK===|\n===COMPLETION===|\Z)", re.DOTALL)
COMPLETION_RE = re.compile(r"===COMPLETION===\s*\ncards_considered:\s*(\d+)\s*\nlinks_confirmed:\s*(\d+)")
SHAPE_B_RE = re.compile(r"verdict:\s*(confirm|reject)", re.IGNORECASE)
SHAPE_B_MECH_RE = re.compile(r"shared_mechanism:\s*(.+)")
SHAPE_B_CONF_RE = re.compile(r"confidence:\s*(high|medium|low)", re.IGNORECASE)


def parse_shape_a(text, unit_info):
    blocks = LINK_BLOCK_RE.findall(text)
    links = []
    for block in blocks:
        a = re.search(r"card_a:\s*(.+)", block)
        b = re.search(r"card_b:\s*(.+)", block)
        sm = re.search(r"shared_mechanism:\s*(.+)", block)
        conf = re.search(r"confidence:\s*(high|medium|low)", block, re.IGNORECASE)
        if not (a and b):
            continue
        links.append({
            "card_a": a.group(1).strip(), "card_b": b.group(1).strip(),
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        })

    completion_match = COMPLETION_RE.search(text)
    completion = None
    if completion_match:
        completion = {"cards_considered": int(completion_match.group(1)),
                      "links_confirmed": int(completion_match.group(2))}

    problems = []
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    elif completion["cards_considered"] != unit_info["size"]:
        problems.append(f"cards_considered={completion['cards_considered']} != unit size {unit_info['size']}")
    if completion is not None and completion["links_confirmed"] != len(links):
        problems.append(f"links_confirmed={completion['links_confirmed']} != {len(links)} parsed LINK blocks")
    for link in links:
        if link["card_a"] not in unit_info["members"] or link["card_b"] not in unit_info["members"]:
            problems.append(f"LINK references a card not in this unit's members: {link['card_a']} / {link['card_b']}")

    return links, completion, problems


def parse_shape_b(text, unit_info):
    v = SHAPE_B_RE.search(text)
    sm = SHAPE_B_MECH_RE.search(text)
    conf = SHAPE_B_CONF_RE.search(text)

    problems = []
    links = []
    if not v:
        problems.append("no parseable verdict found -- likely truncated or malformed")
        return links, None, problems

    verdict = v.group(1).lower()
    if verdict == "confirm":
        if not sm:
            problems.append("verdict=confirm but shared_mechanism missing")
        a, b = unit_info["members"]
        links.append({
            "card_a": a, "card_b": b,
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        })
    completion = {"cards_considered": 2, "links_confirmed": len(links)}
    return links, completion, problems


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

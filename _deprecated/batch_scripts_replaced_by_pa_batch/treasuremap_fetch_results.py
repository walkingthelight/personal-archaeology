#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' treasuremap fetch` (pa/passes/treasuremap.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/treasuremap_fetch_results.py.
"""Stage 3 of the LiveJournal "treasure map" pipeline.

Polls the batch created by treasuremap_submit_batch.py until it ends, then
parses the plain-text delimited output (===POST:<id>===/===COMMENT:<id>===)
into structured records and validates every expected block came back —
the anti-truncation check called for in Making_Treasure_Maps.md Section 5,
in direct response to the silent-truncation bug found in prose_clean.

Usage:
    ./treasuremap_fetch_results.py             # poll until done, then parse
    ./treasuremap_fetch_results.py --no-wait   # check status once, exit if not ended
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
STATE_PATH = OUT_DIR / "treasuremap_batch_state.json"
MANIFEST_PATH = OUT_DIR / "treasuremap_manifest.json"
PARSED_PATH = OUT_DIR / "treasuremap_parsed.json"

BLOCK_RE = re.compile(
    r"===(POST|COMMENT):(\d+)===\s*\n"
    r"classification:\s*(.+?)\s*\n"
    r"(?:excerpt:\s*(.+?)\s*\n)?"
    r"rationale:\s*(.+?)(?=\n===|\Z)",
    re.DOTALL,
)


def parse_response_text(text):
    """Returns {(kind, id): {classification, excerpt, rationale}} for one response."""
    out = {}
    for m in BLOCK_RE.finditer(text):
        kind, block_id, classification_raw, excerpt_raw, rationale_raw = m.groups()
        classification_raw = classification_raw.strip()
        if classification_raw.lower() == "none":
            labels = []
        else:
            labels = [label.strip() for label in classification_raw.split(",") if label.strip()]
        excerpt = excerpt_raw.strip().strip('"') if excerpt_raw else None
        out[(kind, int(block_id))] = {
            "classification": labels,
            "excerpt": excerpt,
            "rationale": rationale_raw.strip(),
        }
    return out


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
    errors = []
    for result in client.messages.batches.results(batch_id):
        custom_id = result.custom_id
        if result.result.type != "succeeded":
            errors.append({"custom_id": custom_id, "type": result.result.type})
            continue
        text = "".join(b.text for b in result.result.message.content if b.type == "text")
        parsed[custom_id] = parse_response_text(text)

    # Anti-truncation check: every block expected for a custom_id that was
    # actually part of THIS batch must be present. Restricting to
    # requested_ids (rather than the whole manifest) matters for --sample
    # test batches, where the manifest covers the full corpus but only a
    # subset of custom_ids were actually submitted.
    requested_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
    missing = []
    for custom_id in requested_ids:
        entry = manifest[custom_id]
        blocks = parsed.get(custom_id)
        if blocks is None:
            continue  # errored call — already recorded in `errors`, not a parsing gap
        expected = []
        if not entry["post_context_only"]:
            expected.append(("POST", entry["post_id"]))
        for c in entry["comments"]:
            expected.append(("COMMENT", c["comment_id"]))
        for key in expected:
            if key not in blocks:
                missing.append({"custom_id": custom_id, "missing_block": f"{key[0]}:{key[1]}"})

    print(f"Succeeded calls: {len(parsed)}")
    print(f"Errored calls: {len(errors)}")
    print(f"Missing blocks: {len(missing)}")
    if missing:
        print("First few missing:", missing[:5])

    out = {
        "parsed": {
            custom_id: {f"{kind}:{i}": v for (kind, i), v in blocks.items()}
            for custom_id, blocks in parsed.items()
        },
        "errors": errors,
        "missing": missing,
    }
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

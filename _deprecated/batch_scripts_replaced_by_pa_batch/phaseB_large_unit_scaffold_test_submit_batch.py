#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' resonance_large_unit_scaffold_test submit` (pa/passes/resonance_large_unit_scaffold_test.py; runner in pa/batch/). (the scaffold test is a finished experiment: `pa_batch.py resonance_large_unit_scaffold_test fetch`)
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/phaseB_large_unit_scaffold_test_submit_batch.py.
"""Submits the 4-request §3 large-unit scaffold test
(`phaseB_large_unit_scaffold_test_build_requests.py`'s output) as one
Claude Batch API job. Saves the batch ID to
large_unit_scaffold_test_batch_state.json for the fetch script to pick up.

Usage:
    ./phaseB_large_unit_scaffold_test_submit_batch.py
"""

import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = OUT_DIR / "large_unit_scaffold_test_requests.json"
STATE_PATH = OUT_DIR / "large_unit_scaffold_test_batch_state.json"


def main():
    requests = json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))

    batch_requests = [
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(**r["params"]))
        for r in requests
    ]

    client = anthropic.Anthropic()
    batch = client.messages.batches.create(requests=batch_requests)

    print(f"Batch created: {batch.id}")
    print(f"Status: {batch.processing_status}")
    print(f"Request count: {len(batch_requests)}")
    print("Custom IDs:", [r["custom_id"] for r in batch_requests])

    state = {"batch_id": batch.id, "request_count": len(batch_requests)}
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Wrote {STATE_PATH}")


if __name__ == "__main__":
    main()

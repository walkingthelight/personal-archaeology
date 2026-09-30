#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' resonance_smallmed submit` (pa/passes/resonance_smallmed.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/phaseB_smallmed_production_submit_batch.py.
"""
phaseB_smallmed_production_submit_batch.py

Submits the 478-request production small/medium resonance pass
(`phaseB_smallmed_production_build_requests.py`'s output) as one Claude
Batch API job. Saves the batch ID to
smallmed_production_batch_state.json for the fetch script to pick up.

Sonnet 5, ~1.35M input tokens across 478 calls -- inexpensive relative to
the 28-unit Opus large-unit pass. Confirm the request/manifest files look
right (`phaseB_smallmed_production_build_requests.py --dry-run` first)
before running this for real.

Usage:
    ./phaseB_smallmed_production_submit_batch.py
"""

import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

ARCHIVE_INDEX = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = ARCHIVE_INDEX / "smallmed_production_requests.json"
STATE_PATH = ARCHIVE_INDEX / "smallmed_production_batch_state.json"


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

    state = {"batch_id": batch.id, "request_count": len(batch_requests)}
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Wrote {STATE_PATH}")


if __name__ == "__main__":
    main()

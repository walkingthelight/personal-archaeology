#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' dtc submit` (pa/batch/runner.py + pa/passes/dtc.py).
# Verified byte-identical to this script's output by tests/test_dtc_equivalence.py (golden files generated from this file); the one deliberate difference is noted in CHANGELOG.md. Moved from: py scripts/dtc_submit_batch.py.
"""Step 3 of the Draft+Tag Combined (DTC) pass.

Reads dtc_requests.json and submits it as one Claude Batch API job. Saves
the batch ID to dtc_batch_state.json for dtc_fetch_results.py.

Usage:
    ./dtc_submit_batch.py --sample 10   # submit only the first 10 requests
    ./dtc_submit_batch.py               # submit the full batch
"""

import argparse
import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = OUT_DIR / "dtc_requests.json"
STATE_PATH = OUT_DIR / "dtc_batch_state.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", type=int, default=None, help="only submit the first N requests")
    args = ap.parse_args()

    requests = json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))
    if args.sample:
        requests = requests[: args.sample]

    batch_requests = [
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(**r["params"]))
        for r in requests
    ]

    client = anthropic.Anthropic()
    batch = client.messages.batches.create(requests=batch_requests)

    print(f"Batch created: {batch.id}")
    print(f"Status: {batch.processing_status}")
    print(f"Request count: {len(batch_requests)}")

    state = {
        "batch_id": batch.id,
        "request_count": len(batch_requests),
        "sample": args.sample,
    }
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Wrote {STATE_PATH}")


if __name__ == "__main__":
    main()

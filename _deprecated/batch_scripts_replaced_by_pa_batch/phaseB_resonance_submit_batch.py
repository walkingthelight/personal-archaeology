#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' resonance_production submit` (pa/passes/resonance_production.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/phaseB_resonance_submit_batch.py.
"""Stage 2 of the production Resonance-by-API pass.

Reads resonance_requests.json (built by phaseB_resonance_build_requests.py)
and submits it as one Claude Batch API job. Saves the batch ID to
resonance_batch_state.json for phaseB_resonance_fetch_results.py to pick up.

This step spends real API credits. Use --sample first to validate the
parser in phaseB_resonance_fetch_results.py before committing to the full run.

Usage:
    ./phaseB_resonance_submit_batch.py --sample 5   # submit only the first 5 requests
    ./phaseB_resonance_submit_batch.py              # submit the full batch
"""

import argparse
import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = OUT_DIR / "resonance_requests.json"
STATE_PATH = OUT_DIR / "resonance_batch_state.json"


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

#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' fiction_scoring submit` (pa/batch/runner.py + pa/passes/fiction_scoring.py; quote check in pa/batch/quotes.py).
# Verified byte-identical to this script's output by tests/test_drafting_passes_equivalence.py (golden files generated from this file). Moved from: py scripts/fiction_scoring_submit_batch.py.
"""Step 3 of the Fiction Scoring pass (vignette + character-concept buckets).

Reads fiction_scoring_requests.json (built by fiction_scoring_build_requests.py)
and submits it as one Claude Batch API job. Saves the batch ID to
fiction_scoring_batch_state.json for fiction_scoring_fetch_results.py to
pick up.

This step spends real API credits. Use --sample first to validate the
parser in fiction_scoring_fetch_results.py before committing to the full run.

Usage:
    ./fiction_scoring_submit_batch.py --sample 5   # submit only the first 5 requests
    ./fiction_scoring_submit_batch.py              # submit the full batch
"""

import argparse
import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = OUT_DIR / "fiction_scoring_requests.json"
STATE_PATH = OUT_DIR / "fiction_scoring_batch_state.json"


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

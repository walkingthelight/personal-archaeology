#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' tag submit` (pa/passes/tag.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/tag_submit_batch.py.
"""Step 3 of the JTI Entry Tagging pass (catalog cards only).

Reads tag_requests.json (built by tag_build_requests.py) and submits it as
one Claude Batch API job. Saves the batch ID to tag_batch_state.json for
tag_fetch_results.py to pick up.

This step spends real API credits. Use --sample first to validate the
parser in tag_fetch_results.py before committing to the full run — this
pipeline's established practice (fiction/essay drafting passes both did
this) and genuinely useful here too, since this is a new prompt/schema
that hasn't been run for real yet.

Usage:
    ./tag_submit_batch.py --sample 10   # submit only the first 10 requests
    ./tag_submit_batch.py               # submit the full batch
"""

import argparse
import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = OUT_DIR / "tag_requests.json"
STATE_PATH = OUT_DIR / "tag_batch_state.json"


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

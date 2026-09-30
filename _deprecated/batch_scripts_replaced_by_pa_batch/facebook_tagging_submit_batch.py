#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' facebook_tagging submit` (pa/passes/facebook_tagging.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/facebook_tagging_submit_batch.py.
"""Submits Facebook Cataloguing tagging+drafting requests (built by
facebook_tagging_build_requests.py) as one Claude Batch API job. Saves the
batch ID for facebook_tagging_fetch_results.py to pick up. Generalized for
both the §8 prototype run and the full-population run — same mechanism,
different request/state files.

Usage:
    ./facebook_tagging_submit_batch.py                                  # prototype defaults
    ./facebook_tagging_submit_batch.py --requests full_requests.json --state full_batch_state.json
"""

import argparse
import json
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/facebook_tagging"
)
DEFAULT_REQUESTS_PATH = OUT_DIR / "facebook_tagging_prototype_requests.json"
DEFAULT_STATE_PATH = OUT_DIR / "facebook_tagging_prototype_batch_state.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requests", default=None)
    ap.add_argument("--state", default=None)
    args = ap.parse_args()

    requests_path = Path(args.requests) if args.requests else DEFAULT_REQUESTS_PATH
    state_path = Path(args.state) if args.state else DEFAULT_STATE_PATH

    requests = json.loads(requests_path.read_text(encoding="utf-8"))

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
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Wrote {state_path}")


if __name__ == "__main__":
    main()

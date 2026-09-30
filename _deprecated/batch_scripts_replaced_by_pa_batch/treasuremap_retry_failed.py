#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' treasuremap retry` (pa/passes/treasuremap.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/treasuremap_retry_failed.py.
"""Retry pass for the LiveJournal treasure-map pipeline.

Batch requests that came back with a missing block (per
treasuremap_fetch_results.py's anti-truncation check) get re-sent as
individual real-time (non-batch) calls, with max_tokens recomputed using the
corrected formula in treasuremap_build_requests.py (the original bug: the
formula only budgeted for visible output text, not the thinking tokens that
share the same cap — confirmed as the root cause for 6 of 10 failed posts in
the first full-corpus run; the other 4 were one-off model formatting slips
unrelated to token budget).

Reads the current "missing" custom_ids from treasuremap_parsed.json by
default, retries each with real-time client.messages.create(), parses the
response with the same delimiter format, and merges successful results back
into treasuremap_parsed.json (recomputing "missing" against the merged set).

Usage:
    ./treasuremap_retry_failed.py                 # retry everything currently missing
    ./treasuremap_retry_failed.py --custom-id post_505801 post_628319
"""

import argparse
import json
import re
from pathlib import Path

import anthropic

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/treasure_map"
)
REQUESTS_PATH = OUT_DIR / "treasuremap_requests.json"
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
    out = {}
    for m in BLOCK_RE.finditer(text):
        kind, block_id, classification_raw, excerpt_raw, rationale_raw = m.groups()
        classification_raw = classification_raw.strip()
        labels = [] if classification_raw.lower() == "none" else [
            label.strip() for label in classification_raw.split(",") if label.strip()
        ]
        excerpt = excerpt_raw.strip().strip('"') if excerpt_raw else None
        out[(kind, int(block_id))] = {
            "classification": labels,
            "excerpt": excerpt,
            "rationale": rationale_raw.strip(),
        }
    return out


def recompute_max_tokens(entry):
    num_units = (0 if entry["post_context_only"] else 1) + len(entry["comments"])
    return min(16000, max(2048, 1000 * num_units + 2000))


def expected_blocks(entry):
    expected = []
    if not entry["post_context_only"]:
        expected.append(("POST", entry["post_id"]))
    for c in entry["comments"]:
        expected.append(("COMMENT", c["comment_id"]))
    return expected


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--custom-id", nargs="*", help="retry only these custom_ids instead of all currently missing")
    args = ap.parse_args()

    requests = {r["custom_id"]: r for r in json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))}
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))

    if args.custom_id:
        targets = set(args.custom_id)
    else:
        targets = {m["custom_id"] for m in parsed_data["missing"]}

    print(f"Retrying {len(targets)} custom_id(s): {sorted(targets)}")

    client = anthropic.Anthropic()
    for custom_id in sorted(targets):
        entry = manifest[custom_id]
        params = dict(requests[custom_id]["params"])
        params["max_tokens"] = recompute_max_tokens(entry)

        response = client.messages.create(**params)
        text = "".join(b.text for b in response.content if b.type == "text")
        blocks = parse_response_text(text)

        exp = expected_blocks(entry)
        missing_here = [k for k in exp if k not in blocks]

        print(f"  {custom_id}: stop_reason={response.stop_reason} "
              f"output_tokens={response.usage.output_tokens} max_tokens={params['max_tokens']} "
              f"blocks_found={len(blocks)}/{len(exp)} still_missing={missing_here}")

        if not missing_here:
            existing = parsed_data["parsed"].setdefault(custom_id, {})
            for (kind, i), v in blocks.items():
                existing[f"{kind}:{i}"] = v

    # Recompute the missing list from scratch against the merged parsed data.
    new_missing = []
    for custom_id, entry in manifest.items():
        blocks = parsed_data["parsed"].get(custom_id, {})
        for kind, block_id in expected_blocks(entry):
            key = f"{kind}:{block_id}"
            if key not in blocks:
                new_missing.append({"custom_id": custom_id, "missing_block": key})
    parsed_data["missing"] = new_missing

    PARSED_PATH.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRemaining missing blocks after retry: {len(new_missing)}")
    if new_missing:
        print(new_missing)
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' dtc retry` (pa/batch/runner.py + pa/passes/dtc.py).
# Verified byte-identical to this script's output by tests/test_dtc_equivalence.py (golden files generated from this file); the one deliberate difference is noted in CHANGELOG.md. Moved from: py scripts/dtc_retry_failed.py.
"""Retry pass for the Draft+Tag Combined (DTC) pipeline.

Mirrors tag_retry_failed.py, track-aware (reuses dtc_fetch_results.py's
parser directly rather than a second copy-paste, since both live in the
same _Python Working Folder/py scripts/ directory this session).

Bakes in the one bug tag_retry_failed.py had to be fixed for after the
fact: a retried record's NEW problems (or lack of them) must overwrite
the stale pre-retry entry in parsed_data["flagged"], or
dtc_build_index.py keeps reading the old, wrong problem list.

Usage:
    ./dtc_retry_failed.py                          # retry everything currently in "errors"
    ./dtc_retry_failed.py --custom-id dtc_lj_705905
"""

import argparse
import importlib.util
import json
from pathlib import Path

import anthropic

SCRIPT_DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("dtc_fetch_results", SCRIPT_DIR / "dtc_fetch_results.py")
dtc_fetch_results = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dtc_fetch_results)

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REQUESTS_PATH = OUT_DIR / "dtc_requests.json"
MANIFEST_PATH = OUT_DIR / "dtc_manifest.json"
PARSED_PATH = OUT_DIR / "dtc_parsed.json"

RETRY_MAX_TOKENS = 16000


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--custom-id", nargs="*", help="retry only these custom_ids instead of everything in errors")
    args = ap.parse_args()

    requests = {r["custom_id"]: r for r in json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))}
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))

    if args.custom_id:
        targets = set(args.custom_id)
    else:
        targets = {e["custom_id"] for e in parsed_data["errors"]}

    print(f"Retrying {len(targets)} custom_id(s): {sorted(targets)}")

    client = anthropic.Anthropic()
    still_failing = []
    for custom_id in sorted(targets):
        track = manifest[custom_id]["track"]
        params = dict(requests[custom_id]["params"])
        params["max_tokens"] = RETRY_MAX_TOKENS

        response = client.messages.create(**params)
        text = "".join(b.text for b in response.content if b.type == "text")
        record, problems = dtc_fetch_results.parse_response_text(text, track)

        print(f"  {custom_id}: stop_reason={response.stop_reason} "
              f"output_tokens={response.usage.output_tokens} record={'ok' if record else 'FAILED'} "
              f"problems={problems}")

        if record is not None:
            parsed_data["parsed"][custom_id] = record
            if problems:
                parsed_data.setdefault("flagged", {})[custom_id] = problems
            else:
                parsed_data.get("flagged", {}).pop(custom_id, None)
        else:
            still_failing.append({"custom_id": custom_id, "type": "parse_failed", "problems": problems, "raw_text": text})

    resolved = targets - {e["custom_id"] for e in still_failing}
    parsed_data["errors"] = [e for e in parsed_data["errors"] if e["custom_id"] not in resolved] + still_failing

    PARSED_PATH.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResolved: {len(resolved)}. Still failing: {len(still_failing)}.")
    if still_failing:
        print([e["custom_id"] for e in still_failing])
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

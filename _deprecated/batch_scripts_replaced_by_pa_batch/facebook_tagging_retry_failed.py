#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' facebook_tagging retry` (pa/passes/facebook_tagging.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/facebook_tagging_retry_failed.py.
"""Retry pass for the Facebook Cataloguing full run. Real, genuine generation
failures found in the full 12,901-unit run (not parser bugs — those were
fixed directly in facebook_tagging_fetch_results.py and required no retry):
a handful of responses came back with no visible text at all (thinking
consumed the whole response), a few wrapped the entire answer in JSON
instead of plain text with no recoverable plain-text block, and about 30
skipped straight to drafting fields without ever stating a classification
at all. All of these share one property: no usable `classification` value
was recoverable from the first attempt. Same remedy as every precedent in
this project (`treasuremap_retry_failed.py`, `dtc_retry_failed.py`,
`tag_retry_failed.py`): real-time (non-batch) individual retries, since the
failure set is small.

Reads the failure set directly from facebook_tagging_full_parsed.jsonl
(any row whose record has no classification), retries each with
client.messages.create() using the exact same request params already built
for the batch, re-parses with the identical logic already validated against
the full run (imported directly, not reimplemented), and merges successes
back into the parsed file in place.

Usage:
    ./facebook_tagging_retry_failed.py
"""

import json
from pathlib import Path

import anthropic

import facebook_tagging_fetch_results as ftfr

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/facebook_tagging"
)
REQUESTS_PATH = OUT_DIR / "facebook_tagging_full_requests.json"
MANIFEST_PATH = OUT_DIR / "facebook_tagging_full_manifest.json"
POPULATION_PATH = OUT_DIR / "facebook_tagging_full_population.jsonl"
PARSED_PATH = OUT_DIR / "facebook_tagging_full_parsed.jsonl"


def main():
    requests = {r["custom_id"]: r for r in json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))}
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    population = {json.loads(l)["uid"]: json.loads(l)["text"] for l in POPULATION_PATH.open(encoding="utf-8")}
    rows = [json.loads(l) for l in PARSED_PATH.open(encoding="utf-8")]
    by_uid = {r["uid"]: r for r in rows}

    targets = [r for r in rows if not r["record"] or not r["record"].get("classification")]
    print(f"Retrying {len(targets)} genuine generation failures (no classification recovered)")

    client = anthropic.Anthropic()
    still_failed = []
    for row in targets:
        uid = row["uid"]
        custom_id = row["custom_id"]
        params = dict(requests[custom_id]["params"])

        response = client.messages.create(**params)
        text = "".join(b.text for b in response.content if b.type == "text")
        record, problems, quote_audit_notes = ftfr.parse_response_text(text, uid, population.get(uid, ""))

        ok = bool(record and record.get("classification"))
        print(f"  {uid[:8]} stop_reason={response.stop_reason} output_tokens={response.usage.output_tokens} "
              f"-> {'RECOVERED' if ok else 'still failed'}")

        if ok:
            by_uid[uid] = {
                **row, "record": record, "problems": problems, "quote_audit_notes": quote_audit_notes,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                "raw_text": text, "retried": True,
            }
        else:
            still_failed.append(uid)

    with PARSED_PATH.open("w", encoding="utf-8") as f:
        for uid in by_uid:
            f.write(json.dumps(by_uid[uid], ensure_ascii=False) + "\n")

    print(f"\nRecovered: {len(targets) - len(still_failed)} of {len(targets)}")
    if still_failed:
        print(f"Still failed after retry (left flagged, not further auto-retried): {still_failed}")
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

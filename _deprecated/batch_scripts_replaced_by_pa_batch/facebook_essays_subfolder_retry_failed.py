#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' facebook_essays_subfolder retry` (pa/passes/facebook_essays_subfolder.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/facebook_essays_subfolder_retry_failed.py.
"""Real-time individual retries for the Essay Subfolder Classification full
run, same precedent as `facebook_tagging_retry_failed.py`: a small failure
set (5 API errors + 1 malformed-parse unit in the Call A v2 run) doesn't
justify a second batch job. Reuses the exact parsing/validation logic from
facebook_essays_subfolder_fetch_results.py via direct import.

Usage:
    ./facebook_essays_subfolder_retry_failed.py --requests full_callA_v2_requests.json \\
        --manifest full_callA_v2_manifest.json --parsed full_callA_v2_parsed.jsonl
"""

import argparse
import json
from pathlib import Path

import anthropic

import facebook_essays_subfolder_fetch_results as ffr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--parsed", required=True)
    args = ap.parse_args()

    requests = {r["custom_id"]: r for r in json.loads(Path(args.requests).read_text(encoding="utf-8"))}
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    parsed_path = Path(args.parsed)
    rows = [json.loads(l) for l in parsed_path.open(encoding="utf-8")] if parsed_path.exists() else []
    by_uid = {r["uid"]: r for r in rows}

    got_uids = set(by_uid)
    requested = {m["uid"]: (cid, m) for cid, m in manifest.items()}
    missing = [(cid, m) for uid, (cid, m) in requested.items() if uid not in got_uids]

    def real_problems(r):
        return [p for p in r["problems"] if "NEW sub_label not in seed vocab" not in p and "self-negating language" not in p]

    malformed = [r for r in rows if real_problems(r)]

    targets = missing + [(r["custom_id"], manifest[r["custom_id"]]) for r in malformed]
    print(f"Retrying {len(missing)} missing (API errors) + {len(malformed)} malformed-parse = {len(targets)} total")

    client = anthropic.Anthropic()
    still_failed = []
    for custom_id, m_entry in targets:
        uid, call = m_entry["uid"], m_entry["call"]
        params = dict(requests[custom_id]["params"])

        response = client.messages.create(**params)
        text = "".join(b.text for b in response.content if b.type == "text")
        record, problems = ffr.parse_response_text(text, uid, call)

        ok = bool(record and (record.get("subfolder") if call == "A" else record.get("sub_label")))
        print(f"  {uid[:8]} [{call}] stop_reason={response.stop_reason} output_tokens={response.usage.output_tokens} "
              f"-> {'RECOVERED' if ok else 'still failed'}")

        if ok:
            by_uid[uid] = {
                "uid": uid, "call": call, "custom_id": custom_id, **m_entry,
                "record": record, "problems": problems,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                "raw_text": text, "retried": True,
            }
        else:
            still_failed.append(uid)

    with parsed_path.open("w", encoding="utf-8") as f:
        for uid in by_uid:
            f.write(json.dumps(by_uid[uid], ensure_ascii=False) + "\n")

    print(f"\nRecovered: {len(targets) - len(still_failed)} of {len(targets)}")
    if still_failed:
        print(f"Still failed after retry: {still_failed}")
    print(f"Wrote {parsed_path}")


if __name__ == "__main__":
    main()

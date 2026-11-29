#!/usr/bin/env python3
"""
vlog_summary_snap.py

One-time repair of the fetched vlog summary results (`Archive Index/vlog_summary_full/vlog_summary_parsed.json`):
quotes, span anchors and idea quotes that differ from the transcript only in case or edge punctuation
(the model capitalises the first word and adds a closing period to a passage that starts or ends
mid-sentence) are replaced with the transcript's own exact text, then the record's problem list is
recomputed. Pieces with real word changes are not touched and stay flagged. New fetches and retries
do this automatically (`pa.passes.vlog_summary.snap`).

Dry run by default: counts what would change. --apply backs the file up (`.pre-snap.json`) and writes.
No model call.

Usage:
    python3 "py scripts/vlog_summary_snap.py"            # dry run
    python3 "py scripts/vlog_summary_snap.py" --apply

Project: Personal Archaeology — Cataloguing (Journaling, vlog)
Status: active (new 2026-11-29; dry-run default)
Needs: stdlib only (imports the retry module, which needs pip anthropic and ANTHROPIC_API_KEY only for its API calls; this script makes none)
"""
import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa.passes import vlog_summary as vs  # noqa: E402
import vlog_summary_retry as vretry  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Snap near-miss quotes to the transcript; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    path = vs.SPEC.parsed_path
    data = json.loads(path.read_text(encoding="utf-8"))
    requests = {r["custom_id"]: r for r in json.loads(vretry.REQUESTS.read_text(encoding="utf-8"))}
    entries = pieces = cleared = 0
    before = sum(bool(vretry.retryable(p)) for p in data["flagged"].values())
    for cid, rec in data["parsed"].items():
        transcript, words = vs.split_request(requests[cid]["params"]["messages"][0]["content"])
        new = copy.deepcopy(rec)
        n = vs.snap(new, transcript)
        if not n:
            continue
        entries += 1
        pieces += n
        data["parsed"][cid] = new
        probs = vs.check(new, transcript, words)
        if probs:
            data["flagged"][cid] = probs
        else:
            data["flagged"].pop(cid, None)
    after = sum(bool(vretry.retryable(p)) for p in data["flagged"].values())
    print(f"entries changed {entries}; pieces snapped {pieces}; entries with fixable problems {before} -> {after}")
    if not args.apply:
        print("DRY RUN - nothing written. Re-run with --apply.")
        return
    shutil.copy(path, path.with_suffix(".pre-snap.json"))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {path} (previous copy: {path.with_suffix('.pre-snap.json').name})")


if __name__ == "__main__":
    main()

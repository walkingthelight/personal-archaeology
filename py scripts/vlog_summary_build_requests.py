#!/usr/bin/env python3
"""
vlog_summary_build_requests.py

Build the Batch API requests for the vlog summary-card pass (Pass 1) over all validated vlog
transcripts (1,105; sidecar `Archive Index/vlog_extraction_full/entries.jsonl`). One request per
transcript. The system prompt is read verbatim from the signed-off file
`Briefs and Documentation/Vlog Summary Prompt - DRAFT for sign-off.md`; the user message is
the entry date/time (from the file name), the word count, and the transcript text.

Writes, under `Archive Index/vlog_summary_full/`:
  vlog_summary_requests.json   the requests (custom_id = vlog_<source uid>)
  vlog_summary_manifest.json   custom_id -> source uid, file, words, date
Then submit with the shared runner:
    python3 "py scripts/pa_batch.py" vlog_summary submit            # dry run
    python3 "py scripts/pa_batch.py" vlog_summary submit --apply    # spends credits
    python3 "py scripts/pa_batch.py" vlog_summary fetch

Dry run by default (prints counts and a token/cost estimate); --apply writes the two files.

Project: Personal Archaeology — Cataloguing (Journaling, vlog)
Status: active (new 2026-11-29; dry-run default)
Needs: stdlib only (ANTHROPIC_API_KEY only for the pa_batch.py submit step it feeds)
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import models, paths  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402
import vlog_summary_pilot as pilot  # noqa: E402  (prompt reader, date parser, user message)

FULL_ENTRIES = paths.VLOG_EXTRACTION_FULL / "entries.jsonl"
MAX_TOKENS = 16000


def main():
    ap = argparse.ArgumentParser(description="Build vlog summary batch requests; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write the requests and manifest files")
    args = ap.parse_args()
    sysp = pilot.system_prompt()
    requests, manifest = [], {}
    for line in FULL_ENTRIES.open(encoding="utf-8"):
        e = json.loads(line)
        path = paths.RAW_SOURCE_DATA / e["file"]
        text = path.read_text(encoding="utf-8")
        words = len(text.split())
        d = pilot.parse_date(path.name)
        dt = ("-".join(d[:3]) + (f" {d[3][:2]}:{d[3][2:]}" if d[3] else "")) if d else None
        cid = f"vlog_{e['source_uid']}"
        requests.append({"custom_id": cid, "params": {
            "model": models.SONNET_5_5, "max_tokens": MAX_TOKENS, "system": sysp,
            "thinking": {"type": "between_tools"},
            "messages": [{"role": "user", "content": pilot.user_message(dt, words, text)}]}})
        manifest[cid] = {"source_uid": e["source_uid"], "file": e["file"], "words": words,
                         "date": dt, "prompt_version": pilot.PROMPT_VERSION}
    W = [m["words"] for m in manifest.values()]
    tin = sum(2507 + 1.55 * w for w in W)
    tout = sum(min(2048 + 0.12 * w, 9000) for w in W)
    print(f"{len(requests)} requests; {sum(W):,} words; model {models.SONNET_5_5}; prompt {pilot.PROMPT_VERSION}")
    print(f"estimate: {tin / 1e6:.2f}M in + {tout / 1e6:.2f}M out = ${(tin / 1e6 * 2 + tout / 1e6 * 10) * 0.5:,.0f} at the batch 50% rate")
    if not args.apply:
        print("DRY RUN - nothing written. Re-run with --apply.")
        return
    vs.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (vs.DATA_DIR / "vlog_summary_requests.json").write_text(json.dumps(requests, ensure_ascii=False), encoding="utf-8")
    (vs.DATA_DIR / "vlog_summary_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(requests)} requests and manifest to {vs.DATA_DIR}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
vlog_summary_rerun.py

Regenerate selected vlog summary records with the current prompt through the Batch API, and merge
the new records into `vlog_summary_parsed.json`. Built 2026-11-29 for the pronoun problem (Carlos
found a card calling an ex "she" when the transcript never states the ex's gender): the default
selection is every entry whose summary uses she / her / hers / herself while the transcript has no
female pronoun at all, or has fewer than the summary does (a script cannot tell an invented
"she" from a correct one, so both groups are regenerated; the new prompt's rule 7 decides).

Modes (dry run by default):
    python3 "py scripts/vlog_summary_rerun.py"                    # list the selection and estimate the cost
    python3 "py scripts/vlog_summary_rerun.py" --submit --apply   # submit the batch (spends credits)
    python3 "py scripts/vlog_summary_rerun.py" --fetch            # poll, merge, write (backs the file up first)
    python3 "py scripts/vlog_summary_rerun.py" --audit            # recount she/her against the transcripts

The request keeps the original messages and settings and swaps in the current system prompt from
`Briefs and Documentation/Vlog Summary Prompt - DRAFT for sign-off.md`. A new record replaces the old
one when it parses; quotes are snapped to the transcript and the mechanical checks run, as for the first
run, and the manifest's prompt version for that entry is updated. No card is rewritten here: run
`vlog_summary_write_cards.py` afterwards.

Project: Personal Archaeology — Cataloguing (Journaling, vlog)
Status: active (new 2026-11-29; dry-run default)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa.batch.runner import iter_results, message_text, wait_for_batch  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402
import vlog_summary_pilot as pilot  # noqa: E402  (system prompt, PROMPT_VERSION)

RERUN_REQUESTS = vs.DATA_DIR / "vlog_summary_rerun_requests.json"
RERUN_STATE = vs.DATA_DIR / "vlog_summary_rerun_batch_state.json"
FEMALE = re.compile(r"\b(she|her|hers|herself)\b", re.I)


def summary_text(rec):
    t = [rec["one_line"]]
    for b in rec["blocks"]:
        t += [b["summary"]] + list(b.get("specifics") or [])
    t.append(rec.get("idea_note", ""))
    return " ".join(t)


def audit(data, requests):
    """{custom_id: (summary count, transcript count)} for entries whose summary has more she/her than the transcript."""
    out = {}
    for cid, rec in data["parsed"].items():
        transcript, _ = vs.split_request(requests[cid]["params"]["messages"][0]["content"])
        s, t = len(FEMALE.findall(summary_text(rec))), len(FEMALE.findall(transcript))
        if s > t:
            out[cid] = (s, t)
    return out


def main():
    ap = argparse.ArgumentParser(description="Regenerate selected vlog summaries (Batch API); dry run unless --apply.")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-wait", action="store_true")
    args = ap.parse_args()
    parsed_path, manifest_path = vs.SPEC.parsed_path, vs.SPEC.manifest_path
    data = json.loads(parsed_path.read_text(encoding="utf-8"))
    requests = {r["custom_id"]: r for r in json.loads((vs.DATA_DIR / "vlog_summary_requests.json").read_text(encoding="utf-8"))}

    if args.fetch:
        import anthropic
        client = anthropic.Anthropic()
        state = json.loads(RERUN_STATE.read_text(encoding="utf-8"))
        if not wait_for_batch(client, state["batch_id"], 120, args.no_wait):
            return
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        shutil.copy(parsed_path, parsed_path.with_suffix(".pre-rerun.json"))
        replaced = unusable = 0
        for cid, rtype, msg in iter_results(client, state["batch_id"]):
            if msg is None:
                unusable += 1
                continue
            rec, probs = vs.parse(message_text(msg))
            if rec is None:
                unusable += 1
                continue
            transcript, words = vs.split_request(requests[cid]["params"]["messages"][0]["content"])
            vs.snap(rec, transcript)
            probs = vs.check(rec, transcript, words)
            data["parsed"][cid] = rec
            if probs:
                data["flagged"][cid] = probs
            else:
                data["flagged"].pop(cid, None)
            manifest[cid]["prompt_version"] = state["prompt_version"]
            replaced += 1
        parsed_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"replaced {replaced}; unusable {unusable}; wrote {parsed_path.name} (backup .pre-rerun.json) and the manifest")
        return

    sel = audit(data, requests)
    if args.audit or not (args.submit and args.apply):
        zero = sum(1 for s, t in sel.values() if t == 0)
        print(f"entries whose summary has more she/her than the transcript: {len(sel)} ({zero} where the transcript has none)")
    if args.audit:
        return
    est_in = sum(len(json.dumps(requests[c]["params"]["messages"])) // 4 + 3200 for c in sel)
    est_out = len(sel) * 4000
    print(f"estimate at the batch rate: ${(est_in / 1e6 * 2 + est_out / 1e6 * 10) * 0.5:.2f} for {len(sel)} request(s); prompt {pilot.PROMPT_VERSION}")
    if not (args.submit and args.apply):
        print("DRY RUN - nothing sent. Re-run with --submit --apply.")
        return
    sysp = pilot.system_prompt()
    assert "7. Gender and pronouns" in sysp, "the prompt file does not contain rule 7"
    reqs = []
    for cid in sorted(sel):
        params = dict(requests[cid]["params"])
        params["system"] = sysp
        reqs.append({"custom_id": cid, "params": params})
    RERUN_REQUESTS.write_text(json.dumps(reqs, ensure_ascii=False), encoding="utf-8")
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    batch = anthropic.Anthropic().messages.batches.create(requests=[
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(**r["params"])) for r in reqs])
    RERUN_STATE.write_text(json.dumps({"batch_id": batch.id, "request_count": len(reqs),
                                       "prompt_version": pilot.PROMPT_VERSION}, indent=2), encoding="utf-8")
    print(f"Batch created: {batch.id} ({len(reqs)} requests)")


if __name__ == "__main__":
    main()

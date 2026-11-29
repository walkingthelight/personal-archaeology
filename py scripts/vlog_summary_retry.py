#!/usr/bin/env python3
"""
vlog_summary_retry.py

Mechanical retry for the vlog summary-card pass (Pass 1) after `pa_batch.py vlog_summary fetch`.
Works on `Archive Index/vlog_summary_full/vlog_summary_parsed.json`.

Two kinds of target:
  * errors (no usable JSON, e.g. truncated or malformed): re-sent from scratch, real-time, with
    a bigger token budget (the shared runner's retry, `pa_batch.py vlog_summary retry`, does
    this and is the way to run it; this script only counts them).
  * flagged records whose problems a second look can fix: a quote or span anchor that is not an
    exact substring, an idea quote that is missing or inexact, no quote in a block, quotes below
    the minimum, a title under 5 words, a bad voice or confidence value. The model is shown its
    own reply plus the exact list of failed checks and asked for the corrected JSON. ONE retry per
    entry. The retry replaces the record only if it has fewer retryable problems than before.

Not retried (accepted by Carlos 2026-11-29): summaries over their length band, titles over 10
words. Those stay flagged.

Runs through the Batch API (half price; Carlos, 2026-11-29): `--submit --apply` sends one batch of
retry requests, `--fetch` collects it, applies the "fewer problems" rule and writes the merged
file after backing the old one up. Dry run by default: counts the targets by problem type and
estimates the cost.

Usage:
    python3 "py scripts/vlog_summary_retry.py"                    # dry run: targets and estimate
    python3 "py scripts/vlog_summary_retry.py" --submit --apply   # submit the retry batch (spends credits)
    python3 "py scripts/vlog_summary_retry.py" --fetch            # poll, merge, write

Project: Personal Archaeology — Cataloguing (Journaling, vlog)
Status: active (new 2026-11-29; dry-run default)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""
import argparse
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402
from pa.batch.runner import iter_results, message_text, wait_for_batch  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402

PARSED = vs.SPEC.parsed_path
REQUESTS = vs.DATA_DIR / "vlog_summary_requests.json"
RETRY_REQUESTS = vs.DATA_DIR / "vlog_summary_retry_requests.json"
RETRY_STATE = vs.DATA_DIR / "vlog_summary_retry_batch_state.json"
ACCEPTED = re.compile(r"^(summary is \d+ words|title has (\d+) words)")   # length and title notes are accepted


def retryable(problems):
    """The subset of a record's problems a retry can fix (accepted length notes are dropped)."""
    out = []
    for p in problems:
        if p.startswith("summary is"):
            continue
        m = re.match(r"title has (\d+) words", p)
        if m and int(m.group(1)) >= 5:
            continue
        out.append(p)
    return out


def kind(p):
    return re.sub(r"block \d+: ", "", re.sub(r"\d+", "#", p))[:40]


def retry_messages(original_messages, record, problems):
    prior = {k: v for k, v in record.items() if k != "idea_model_flag"}
    prior["idea"] = record.get("idea_model_flag", record.get("idea"))
    note = ("These mechanical checks failed on your reply:\n- " + "\n- ".join(problems) +
            "\n\nReturn the complete corrected JSON object, with the same fields and no other text. "
            "Fix only what failed: every quote and span anchor must be copied exactly from the transcript "
            "(replace a quote with a different exact quote if you cannot find it), every listed idea type needs "
            "an exact idea_quotes entry, and every block needs at least one exact quote. Keep everything else unchanged.")
    return list(original_messages) + [
        {"role": "assistant", "content": json.dumps(prior, ensure_ascii=False)},
        {"role": "user", "content": note}]


def build_request(request, record, problems):
    params = dict(request["params"])
    params["messages"] = retry_messages(params["messages"], record, problems)
    params["max_tokens"] = vs.SPEC.retry_max_tokens or params["max_tokens"]
    return {"custom_id": request["custom_id"], "params": params}


def merge(data, requests, replies):
    """Apply the "fewer retryable problems" rule. replies: {custom_id: reply text}. Returns counts."""
    fixed = improved = same = failed = 0
    for cid, text in replies.items():
        rec, probs = vs.parse(text)
        if rec is None:
            failed += 1
            continue
        transcript, words = vs.split_request(requests[cid]["params"]["messages"][0]["content"])
        vs.snap(rec, transcript)
        probs = vs.check(rec, transcript, words)
        before, after = retryable(data["flagged"].get(cid, [])), retryable(probs)
        if len(after) < len(before):
            data["parsed"][cid] = rec
            if probs:
                data["flagged"][cid] = probs
                improved += 1
            else:
                data["flagged"].pop(cid, None)
                fixed += 1
        else:
            same += 1
    return {"fixed": fixed, "improved": improved, "no better": same, "unusable reply": failed}


def main():
    ap = argparse.ArgumentParser(description="Mechanical retry for flagged vlog summaries (Batch API); dry run unless --apply.")
    ap.add_argument("--submit", action="store_true", help="build and submit the retry batch (with --apply)")
    ap.add_argument("--fetch", action="store_true", help="poll the retry batch, merge the improved records, write the parsed file")
    ap.add_argument("--apply", action="store_true", help="with --submit: actually create the batch (spends credits)")
    ap.add_argument("--no-wait", action="store_true", help="with --fetch: check status once")
    args = ap.parse_args()
    data = json.loads(PARSED.read_text(encoding="utf-8"))
    requests = {r["custom_id"]: r for r in json.loads(REQUESTS.read_text(encoding="utf-8"))}

    if args.fetch:
        import anthropic
        client = anthropic.Anthropic()
        state = json.loads(RETRY_STATE.read_text(encoding="utf-8"))
        if not wait_for_batch(client, state["batch_id"], 120, args.no_wait):
            return
        replies = {cid: message_text(msg) for cid, t, msg in iter_results(client, state["batch_id"]) if msg is not None}
        shutil.copy(PARSED, PARSED.with_suffix(".pre-retry.json"))
        counts = merge(data, requests, replies)
        PARSED.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"replies {len(replies)} of {state['request_count']}; {counts}")
        print(f"flagged now {len(data['flagged'])}; retryable still {sum(bool(retryable(p)) for p in data['flagged'].values())}")
        print(f"wrote {PARSED} (previous copy: {PARSED.with_suffix('.pre-retry.json').name})")
        return

    targets = {cid: retryable(p) for cid, p in data["flagged"].items() if retryable(p)}
    kinds = Counter(kind(p) for ps in targets.values() for p in ps)
    print(f"parsed {len(data['parsed'])}; flagged {len(data['flagged'])}; retryable flagged {len(targets)}; "
          f"errors (no usable JSON; use `pa_batch.py vlog_summary retry`) {len(data['errors'])}; missing {len(data['missing'])}")
    for k, n in kinds.most_common():
        print(f"  {n:>5}  {k}")
    est_in = sum(len(json.dumps(requests[c]["params"]["messages"])) // 4 + len(requests[c]["params"]["system"]) // 4 + 3000 for c in targets)
    est_out = len(targets) * 3500
    print(f"estimate at the batch rate: ${(est_in / 1e6 * 2 + est_out / 1e6 * 10) * 0.5:.2f} for {len(targets)} request(s)")
    if not (args.submit and args.apply):
        print("DRY RUN - nothing sent. Re-run with --submit --apply.")
        return
    reqs = [build_request(requests[c], data["parsed"][c], targets[c]) for c in sorted(targets)]
    RETRY_REQUESTS.write_text(json.dumps(reqs, ensure_ascii=False), encoding="utf-8")
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    batch = anthropic.Anthropic().messages.batches.create(requests=[
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(**r["params"])) for r in reqs])
    RETRY_STATE.write_text(json.dumps({"batch_id": batch.id, "request_count": len(reqs)}, indent=2), encoding="utf-8")
    print(f"Batch created: {batch.id} ({len(reqs)} requests); wrote {RETRY_STATE.name}")


if __name__ == "__main__":
    main()

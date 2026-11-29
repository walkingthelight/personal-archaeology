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

Dry run by default: counts the targets by problem type and estimates the cost. --apply makes the
real-time calls (spends credits; a few at a time) and writes the merged file after backing the
old one up.

Usage:
    python3 "py scripts/vlog_summary_retry.py"             # dry run
    python3 "py scripts/vlog_summary_retry.py" --apply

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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402
from pa.batch.runner import message_text  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402

PARSED = vs.SPEC.parsed_path
REQUESTS = vs.DATA_DIR / "vlog_summary_requests.json"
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


def retry_one(client, request, record, problems):
    params = dict(request["params"])
    params["messages"] = retry_messages(params["messages"], record, problems)
    params["max_tokens"] = vs.SPEC.retry_max_tokens or params["max_tokens"]
    resp = client.messages.create(**params)
    return message_text(resp), resp.usage


def main():
    ap = argparse.ArgumentParser(description="Mechanical retry for flagged vlog summaries; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="make the real-time retry calls and write the merged file")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    data = json.loads(PARSED.read_text(encoding="utf-8"))
    requests = {r["custom_id"]: r for r in json.loads(REQUESTS.read_text(encoding="utf-8"))}
    targets = {cid: retryable(p) for cid, p in data["flagged"].items() if retryable(p)}
    kinds = Counter(kind(p) for ps in targets.values() for p in ps)
    print(f"parsed {len(data['parsed'])}; flagged {len(data['flagged'])}; retryable flagged {len(targets)}; "
          f"errors (no usable JSON; use `pa_batch.py vlog_summary retry`) {len(data['errors'])}; missing {len(data['missing'])}")
    for k, n in kinds.most_common():
        print(f"  {n:>5}  {k}")
    est_in = sum(len(json.dumps(requests[c]["params"]["messages"])) // 4 + len(requests[c]["params"]["system"]) // 4 + 3000 for c in targets)
    est_out = len(targets) * 3500
    print(f"estimate (real-time, standard price): ${est_in / 1e6 * 2 + est_out / 1e6 * 10:.2f} for {len(targets)} call(s)")
    if not args.apply:
        print("DRY RUN - nothing sent. Re-run with --apply.")
        return
    import anthropic
    client = anthropic.Anthropic(timeout=600.0, max_retries=2)
    shutil.copy(PARSED, PARSED.with_suffix(".pre-retry.json"))

    def work(cid):
        try:
            text, usage = retry_one(client, requests[cid], data["parsed"][cid], targets[cid])
            rec, probs = vs.parse(text)
            if rec is None:
                return cid, None, probs, usage
            transcript, words = vs.split_request(requests[cid]["params"]["messages"][0]["content"])
            return cid, rec, vs.check(rec, transcript, words), usage
        except Exception as e:
            return cid, None, [f"retry call failed: {e!r}"], None

    fixed = improved = worse = failed = 0
    tin = tout = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for cid, rec, probs, usage in ex.map(work, sorted(targets)):
            if usage:
                tin += usage.input_tokens
                tout += usage.output_tokens
            if rec is None:
                failed += 1
                continue
            before, after = retryable(data["flagged"][cid]), retryable(probs)
            if len(after) < len(before):
                data["parsed"][cid] = rec
                if probs:
                    data["flagged"][cid] = probs
                    improved += 1
                else:
                    data["flagged"].pop(cid, None)
                    fixed += 1
            else:
                worse += 1
    PARSED.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"fixed {fixed}; improved {improved}; no better {worse}; call failed {failed}; "
          f"tokens in {tin:,} out {tout:,} = ${tin / 1e6 * 2 + tout / 1e6 * 10:.2f}")
    print(f"wrote {PARSED} (previous copy: {PARSED.with_suffix('.pre-retry.json').name})")


if __name__ == "__main__":
    main()

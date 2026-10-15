#!/usr/bin/env python3
"""R4 pilot: Sonnet 5.5 at effort high with the v4.1 prompt (Addendum 11, Part B). Two stages.

  build      BUILD ONLY, no API call. From the R2 request file (`resonance_new75_pilot_requests_v4_sonnet55.json`) change exactly the system
             prompt (v4.1, used as-is) and `output_config.effort` (medium -> high). Everything else (custom_ids, messages, max_tokens 8192,
             thinking adaptive, no cache_control, model) must be identical; stops if anything else differs. Applies the $3.00 cost guard on
             the estimate (and records the output ceiling). Writes resonance_new75_pilot_requests_v41_sonnet55_high.json and a build record.
  preflight  THREE REAL API CALLS (spends credits; needs --apply): the first three requests of the sample-5 file, with the same model,
             v4.1 prompt and effort high, once each through the Messages API. Saves the responses and reports thinking tokens, the number
             of verdict blocks and the stop reason for each. If ALL THREE show zero thinking tokens the gate says do NOT submit the batch.

Submission itself is `pa_batch.py resonance_new75 submit --requests resonance_new75_pilot_requests_v41_sonnet55_high.json --state ... --apply`.

Usage:
    python3 resonance_new75_pilot_v41_run.py build [--force]
    python3 resonance_new75_pilot_v41_run.py preflight --apply

Project: Personal Archaeology — resonance batch runs
Status: active
Needs: ANTHROPIC_API_KEY (preflight --apply only)
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models, paths  # noqa: E402
from pa.passes import resonance_quotes as rq  # noqa: E402

AI = paths.ARCHIVE_INDEX
R2_FILE = AI / "resonance_new75_pilot_requests_v4_sonnet55.json"
SAMPLE5 = AI / "resonance_new75_shapeb_requests_v3_sample5.json"
PROMPT_V41 = AI / "resonance_shapeb_prompt_2026-10_v4_1.txt"
OUT = AI / "resonance_new75_pilot_requests_v41_sonnet55_high.json"
RECORD = AI / "resonance_new75_pilot_v41_build_2026-10-12.json"
PREFLIGHT = AI / "resonance_new75_preflight_v41_2026-10-12.json"
EFFORT = "high"
MUST_CONTAIN = ("EVIDENCE REQUIREMENT", "MECHANISM SENTENCE RULE", "REJECT REASON", "ONE ANSWER ONLY",
                "verdict:", "shared_mechanism:", "quote_a:", "quote_b:", "reject_reason:", "confidence:")
# Batch API at 50% of list; claude-sonnet-5-5 $2 / $10 per million (platform.claude.com/docs/en/about-claude/models/overview, 2026-10-12).
IN_PER_M, OUT_PER_M, BATCH_FACTOR, COST_LIMIT = 2.00, 10.00, 0.5, 3.00
R2_IN, R2_OUT, V41_EXTRA_IN, SONNET5_OUT = 547_452, 7_907, 150, 38_901


class BuildError(Exception):
    pass


def check_prompt(text):
    missing = [m for m in MUST_CONTAIN if m not in text]
    if missing:
        raise BuildError(f"prompt is missing: {missing}")


def diff_requests(base, new):
    """Same custom_ids in the same order; in every request exactly `system` and `output_config.effort` differ and nothing else
    (including the rest of `output_config`). -> number of requests checked. Raises BuildError otherwise."""
    if [r["custom_id"] for r in base] != [r["custom_id"] for r in new]:
        raise BuildError("custom_ids differ or are reordered")
    for b, n in zip(base, new):
        bp, np_ = dict(b["params"]), dict(n["params"])
        if set(bp) != set(np_) or set(b) != set(n):
            raise BuildError(f"{b['custom_id']}: keys differ")
        if bp["system"] == np_["system"]:
            raise BuildError(f"{b['custom_id']}: system prompt unchanged")
        bo, no = dict(bp.pop("output_config")), dict(np_.pop("output_config"))
        if bo.get("effort") == no.get("effort"):
            raise BuildError(f"{b['custom_id']}: effort unchanged")
        bo.pop("effort", None), no.pop("effort", None)
        if bo != no:
            raise BuildError(f"{b['custom_id']}: output_config differs beyond effort")
        bp.pop("system"), np_.pop("system")
        differing = sorted(k for k in bp if bp[k] != np_[k])
        if differing:
            raise BuildError(f"{b['custom_id']}: other fields differ: {differing}")
    return len(base)


def cost_estimate(n=120):
    return ((R2_IN + n * V41_EXTRA_IN) / 1e6 * IN_PER_M + SONNET5_OUT / 1e6 * OUT_PER_M) * BATCH_FACTOR


def cost_ceiling(n=120, max_tokens=8192):
    """Worst case: every request spends its whole max_tokens (reported next to the estimate; the guard uses the estimate)."""
    return ((R2_IN + n * V41_EXTRA_IN) / 1e6 * IN_PER_M + n * max_tokens / 1e6 * OUT_PER_M) * BATCH_FACTOR


def cost_guard(limit=COST_LIMIT, **kw):
    est = cost_estimate(**kw)
    if est > limit:
        raise BuildError(f"estimated cost ${est:.2f} exceeds the ${limit:.2f} guard")
    return est


def preflight_gate(summaries):
    """summaries: list of dicts with `thinking_tokens`, `verdict_blocks`, `stop_reason`, `ok`. -> (submit_ok, reason).
    Stops if any call failed; stops if ALL show zero thinking tokens (the next step is a decision for Desktop, not a retry)."""
    if len(summaries) != 3 or not all(s.get("ok") for s in summaries):
        return False, "a preflight call failed or fewer than three ran"
    if all((s.get("thinking_tokens") or 0) == 0 for s in summaries):
        return False, "all three preflights show zero thinking tokens: do not submit; report to Desktop with the three responses"
    return True, "at least one preflight shows thinking tokens"


def stage_build(force):
    if (OUT.exists() or RECORD.exists()) and not force:
        print("refusing to overwrite (use --force)")
        return 1
    try:
        base = json.loads(R2_FILE.read_text(encoding="utf-8"))
        system = PROMPT_V41.read_text(encoding="utf-8")
        check_prompt(system)
        if {r["params"]["model"] for r in base} != {models.SONNET}:
            raise BuildError("the R2 file is not all models.SONNET")
        est = cost_guard()
        new = [{"custom_id": r["custom_id"], "params": {**r["params"], "system": system,
                                                        "output_config": {**r["params"]["output_config"], "effort": EFFORT}}} for r in base]
        n = diff_requests(base, new)
        if n != 120 or any(r["params"]["max_tokens"] != 8192 or r["params"]["thinking"] != {"type": "adaptive"} or "cache_control" in json.dumps(r) for r in new):
            raise BuildError("expected 120 requests, max_tokens 8192, thinking adaptive, no cache_control")
    except BuildError as e:
        print(f"STOP: {e}")
        return 1
    OUT.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    rec = {"requests": n, "model": models.SONNET, "effort": EFFORT, "thinking": {"type": "adaptive"}, "max_tokens": 8192,
           "prompt_file": PROMPT_V41.name, "prompt_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest(), "prompt_chars": len(system),
           "diff_check": f"{n} requests vs the R2 file: only system and output_config.effort (medium -> high) differ",
           "r2_file_sha256": hashlib.sha256(R2_FILE.read_bytes()).hexdigest(), "requests_sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
           "estimated_cost_usd": round(est, 2), "worst_case_output_ceiling_usd": round(cost_ceiling(), 2), "cost_guard_usd": COST_LIMIT,
           "prices": {"input_per_mtok": IN_PER_M, "output_per_mtok": OUT_PER_M, "batch_factor": BATCH_FACTOR,
                      "source": "platform.claude.com/docs/en/about-claude/models/overview, /pricing, /build-with-claude/effort and /thinking-steering-and-cost, read 2026-10-12"},
           "effort_check": "effort 'high' is accepted for claude-sonnet-5-5 (supports low/medium/high/xhigh/max; high is the API default); thinking requested as {type: adaptive}; "
                           "usage.output_tokens_details.thinking_tokens reports reasoning tokens"}
    RECORD.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print(json.dumps(rec, indent=1))
    return 0


def verdict_blocks(text):
    return len(rq.VERDICT_RE.findall(text))


def stage_preflight(apply):
    reqs = json.loads(SAMPLE5.read_text(encoding="utf-8"))[:3]
    system = PROMPT_V41.read_text(encoding="utf-8")
    check_prompt(system)
    params = [{**r["params"], "model": models.SONNET, "system": system, "output_config": {**r["params"]["output_config"], "effort": EFFORT}}
              for r in reqs]
    print(f"{len(params)} preflight requests ({[r['custom_id'] for r in reqs]}); model {models.SONNET}, effort {EFFORT}, max_tokens {params[0]['max_tokens']}")
    if not apply:
        print("DRY RUN: three real API calls; re-run with --apply")
        return 0
    import anthropic
    client = anthropic.Anthropic()
    out, summaries = [], []
    for r, p in zip(reqs, params):
        try:
            m = client.messages.create(**p)
            text = "".join(b.text for b in m.content if b.type == "text")
            det = getattr(m.usage, "output_tokens_details", None)
            tt = getattr(det, "thinking_tokens", None) if det is not None else None
            s = {"custom_id": r["custom_id"], "ok": True, "thinking_tokens": tt, "output_tokens": m.usage.output_tokens,
                 "input_tokens": m.usage.input_tokens, "verdict_blocks": verdict_blocks(text), "stop_reason": m.stop_reason,
                 "block_types": [b.type for b in m.content]}
            out.append({**s, "text": text})
        except Exception as e:  # noqa: BLE001 -- report any failure and stop
            s = {"custom_id": r["custom_id"], "ok": False, "error": repr(e)}
            out.append(s)
        summaries.append(s)
        print({k: v for k, v in s.items()})
    ok, why = preflight_gate(summaries)
    PREFLIGHT.write_text(json.dumps({"gate": {"submit_ok": ok, "reason": why}, "results": out}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"GATE: submit_ok={ok} -- {why}\nSaved {PREFLIGHT}")
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("stage", choices=["build", "preflight"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    return stage_build(a.force) if a.stage == "build" else stage_preflight(a.apply)


if __name__ == "__main__":
    sys.exit(main())

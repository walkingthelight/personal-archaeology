#!/usr/bin/env python3
"""Build the Sonnet 5.5 + v4-prompt pilot request file (Addendum 10, R2). BUILD ONLY: no API call is made here.

Starts from the existing 120 pilot requests (`resonance_new75_pilot_requests_v3.json`, Sonnet 5 / v3 prompt) and changes exactly
two things per request: `params.model` (now `models.SONNET`, claude-sonnet-5-5) and `params.system` (the v4 prompt file, used as-is).
Everything else (custom_id, max_tokens 8192, thinking, effort, messages) must be identical; the build stops if anything else differs.
Also: checks the v4 prompt carries every output-line name the parser needs and the EVIDENCE REQUIREMENT / REJECT REASON sections,
applies the $3.00 cost guard, and records the prompt SHA-256 and every script that uses `models.SONNET`.

Outputs (Archive Index/): resonance_new75_pilot_requests_v4_sonnet55.json, resonance_new75_pilot_v4_build_2026-10-12.json.
Refuses to overwrite unless --force. Does not touch the baseline files or the v3/v4 prompt files.

Usage:
    python3 resonance_new75_pilot_v4_build.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (build only; submission is `pa_batch.py resonance_new75 submit --requests resonance_new75_pilot_requests_v4_sonnet55.json ...`)
Needs: stdlib only
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
BASELINE = AI / "resonance_new75_pilot_requests_v3.json"
PROMPT_V4 = AI / "resonance_shapeb_prompt_2026-10_v4.txt"
OUT = AI / "resonance_new75_pilot_requests_v4_sonnet55.json"
RECORD = AI / "resonance_new75_pilot_v4_build_2026-10-12.json"
CHANGED = ("model", "system")
MUST_CONTAIN = ("EVIDENCE REQUIREMENT", "REJECT REASON", "MECHANISM SENTENCE RULE",
                "verdict:", "shared_mechanism:", "quote_a:", "quote_b:", "reject_reason:", "confidence:")
# Prices per million tokens, Batch API at 50% (Anthropic models overview and pricing pages, read 2026-10-12): claude-sonnet-5-5 $2 / $10.
IN_PER_M, OUT_PER_M, BATCH_FACTOR = 2.00, 10.00, 0.5
COST_LIMIT = 3.00
# Measured on the Sonnet 5 / v3 pilot; v4 adds about 400 input tokens per request.
BASE_IN, BASE_OUT, V4_EXTRA_IN = 483_852, 38_901, 400


class BuildError(Exception):
    pass


def check_prompt(text):
    """Raise BuildError unless the prompt carries the sections and output-line names the parser relies on."""
    missing = [m for m in MUST_CONTAIN if m not in text]
    if missing:
        raise BuildError(f"prompt is missing: {missing}")


def diff_requests(base, new, changed=CHANGED):
    """Both lists of {custom_id, params}. Raise BuildError unless the same custom_ids appear in the same order and, in every
    request, exactly the `changed` params differ and nothing else does. -> number of requests checked."""
    if [r["custom_id"] for r in base] != [r["custom_id"] for r in new]:
        raise BuildError("custom_ids differ or are reordered")
    for b, n in zip(base, new):
        if set(b) != set(n):
            raise BuildError(f"{b['custom_id']}: top-level keys differ")
        if set(b["params"]) != set(n["params"]):
            raise BuildError(f"{b['custom_id']}: param keys differ: {set(b['params']) ^ set(n['params'])}")
        differing = {k for k in b["params"] if b["params"][k] != n["params"][k]}
        if differing != set(changed):
            raise BuildError(f"{b['custom_id']}: fields that differ are {sorted(differing)}, expected {sorted(changed)}")
    return len(base)


def cost_estimate(n_requests=120, base_in=BASE_IN, base_out=BASE_OUT, extra_in=V4_EXTRA_IN, batch_factor=BATCH_FACTOR,
                  in_price=IN_PER_M, out_price=OUT_PER_M):
    tin = base_in + n_requests * extra_in
    return (tin / 1e6 * in_price + base_out / 1e6 * out_price) * batch_factor


def cost_guard(limit=COST_LIMIT, **kw):
    est = cost_estimate(**kw)
    if est > limit:
        raise BuildError(f"estimated cost ${est:.2f} exceeds the ${limit:.2f} guard")
    return est


def sonnet_users():
    root = Path(__file__).resolve().parents[1]
    hits = []
    for p in sorted(list((root / "py scripts").glob("*.py")) + list((root / "pa").rglob("*.py"))):
        if re.search(r"models\.SONNET\b", p.read_text(encoding="utf-8", errors="replace")):
            hits.append(str(p.relative_to(root)))
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if (OUT.exists() or RECORD.exists()) and not args.force:
        print("refusing to overwrite (use --force)")
        return 1
    try:
        base = json.loads(BASELINE.read_text(encoding="utf-8"))
        system = PROMPT_V4.read_text(encoding="utf-8")
        check_prompt(system)
        if {r["params"]["model"] for r in base} != {models.SONNET_5}:
            raise BuildError("baseline pilot file is not all Sonnet 5")
        est = cost_guard()
        new = [{"custom_id": r["custom_id"], "params": {**r["params"], "model": models.SONNET, "system": system}} for r in base]
        n = diff_requests(base, new)
        if len(new) != 120 or any(r["params"]["max_tokens"] != 8192 or "cache_control" in json.dumps(r) for r in new):
            raise BuildError("expected 120 requests, max_tokens 8192, no cache_control")
    except BuildError as e:
        print(f"STOP: {e}")
        return 1
    OUT.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    sha = hashlib.sha256(system.encode("utf-8")).hexdigest()
    rec = {"requests": n, "model": models.SONNET, "baseline_model": models.SONNET_5, "prompt_file": PROMPT_V4.name,
           "prompt_sha256": sha, "prompt_chars": len(system), "fields_changed_vs_baseline": list(CHANGED),
           "diff_check": f"{n} requests: only {', '.join(CHANGED)} differ (model {models.SONNET_5} -> {models.SONNET})",
           "baseline_sha256": hashlib.sha256(BASELINE.read_bytes()).hexdigest(),
           "requests_sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
           "estimated_cost_usd": round(est, 2), "cost_guard_usd": COST_LIMIT,
           "prices": {"model": models.SONNET, "input_per_mtok": IN_PER_M, "output_per_mtok": OUT_PER_M, "batch_factor": BATCH_FACTOR,
                      "source": "platform.claude.com/docs/en/about-claude/models/overview and /pricing, read 2026-10-12"},
           "scripts_using_models_SONNET": sonnet_users()}
    RECORD.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print(json.dumps(rec, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

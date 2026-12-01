#!/usr/bin/env python3
"""
vlog_resonance_build_requests.py

Build the Batch API requests for resonance review of the vlog Summary-card candidate pairs
(`Archive Index/vlog_resonance_candidate_pairs.jsonl`, from vlog_summary_find_candidates.py). One request per pair.
The system prompt is read verbatim from the signed-off file
`Briefs and Documentation/Vlog Resonance Review Prompt - DRAFT for sign-off.md` (between "## System prompt" and
"## Candidate pairs"); the user message is the two items (passages or idea cards), ordered by key.

Pairs HELD OUT of the request set (kept in the manifest's `held` list, reviewed later if wanted):
  - part-part pairs whose two cards carry the same date: near-duplicate takes of one recording dominate the top
    of the similarity range (23 of the 31 pairs at 0.90+), and a duplicate is not resonance;
  - pairs where a Part's span anchors cannot be located in the transcript (nothing to quote from).
A passage longer than 3,000 words is cut to its first 3,000 (the quotation check uses what was sent).

Writes, under `Archive Index/vlog_resonance/`: vlog_resonance_requests.json (the full set minus the pilot),
vlog_resonance_pilot_requests.json (60 pairs, stratified by similarity band, fixed seed), vlog_resonance_manifest.json
(all pairs), vlog_resonance_held.json. The system prompt carries cache_control (about half of each request's input).
Then:
    python3 "py scripts/pa_batch.py" vlog_resonance submit            # dry run
    python3 "py scripts/pa_batch.py" vlog_resonance submit --apply    # spends credits
    python3 "py scripts/pa_batch.py" vlog_resonance fetch

Dry run by default (counts and a token/cost estimate); --apply writes the two files.

Project: Personal Archaeology — resonance (Journaling)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only (ANTHROPIC_API_KEY only for the pa_batch.py submit step it feeds)
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models, paths  # noqa: E402
from pa.passes import vlog_resonance as vr  # noqa: E402

PROMPT = paths.ARCHIVE / "Briefs and Documentation" / "Vlog Resonance Review Prompt - DRAFT for sign-off.md"
PAIRS = paths.ARCHIVE_INDEX / "vlog_resonance_candidate_pairs.jsonl"
MAX_TOKENS = 12000
PILOT_N, SEED = 60, 20261130
MUST_CONTAIN = ("EVIDENCE REQUIREMENT", "REJECT REASON", "quote_a", "quote_b", "reject_reason", "SPOKEN PROCESSING")


def system_prompt(path=PROMPT):
    text = Path(path).read_text(encoding="utf-8")
    s = text.split("## System prompt", 1)[1].split("## Candidate pairs", 1)[0].strip()
    missing = [t for t in MUST_CONTAIN if t not in s]
    if missing:
        raise SystemExit(f"STOP: the prompt lacks {missing}; not the signed-off vlog prompt.")
    return s


def custom_id_for(ka, kb):
    ka, kb = sorted((ka, kb))
    return "vres_" + hashlib.sha256(f"{ka}|{kb}".encode("utf-8")).hexdigest()[:24]


def band_of(sim):
    return "0.90+" if sim >= 0.90 else "0.80-0.90" if sim >= 0.80 else "0.75-0.80" if sim >= 0.75 else "0.65-0.75"


def hold_reason(pair, corpus):
    """Why a pair is not sent, or None."""
    if pair["kind"] == "part-part":
        da, db = (corpus.card_date(k.split("#")[0]) for k in (pair["a"], pair["b"]))
        if da and da == db:
            return "same-day"
    return None


def build(pairs, corpus, system):
    requests, manifest, held = [], {}, []
    for pair in pairs:
        why = hold_reason(pair, corpus)
        keys = sorted((pair["a"], pair["b"]))
        if why is None:
            blocks = [corpus.texts(k) for k in keys]
            if any(b is None for b in blocks):
                why = "span-not-found"
        if why:
            held.append({"a": pair["a"], "b": pair["b"], "kind": pair["kind"], "sim": pair["sim"], "reason": why})
            continue
        cid = custom_id_for(*keys)
        message = "\n".join(b[0] for b in blocks)
        requests.append({"custom_id": cid, "params": {
            "model": models.SONNET_5_5, "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "thinking": {"type": "between_tools"},
            "messages": [{"role": "user", "content": message}]}})
        manifest[cid] = {"members": keys, "kind": pair["kind"], "similarity": pair["sim"],
                         "similarity_band": band_of(pair["sim"]), "max_tokens": MAX_TOKENS,
                         "mutual": pair.get("mutual"), "message_chars": len(message),
                         "quote_text_sha256": [hashlib.sha256(b[1].encode("utf-8")).hexdigest() for b in blocks]}
    assert len(manifest) == len(requests), "custom_id collision"
    return requests, manifest, held


def pilot_ids(manifest, n=PILOT_N, seed=SEED):
    """Deterministic stratified pilot: about n/4 custom_ids per similarity band (fewer where a band is small)."""
    import random
    rng = random.Random(seed)
    bands = {}
    for cid, m in sorted(manifest.items()):
        bands.setdefault(m["similarity_band"], []).append(cid)
    per = max(1, n // len(bands))
    chosen = []
    for b in sorted(bands):
        chosen += rng.sample(bands[b], min(per, len(bands[b])))
    return sorted(chosen)


def main():
    ap = argparse.ArgumentParser(description="Build vlog resonance batch requests; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write the requests and manifest files")
    args = ap.parse_args()
    system = system_prompt()
    pairs = [json.loads(l) for l in PAIRS.open(encoding="utf-8")]
    requests, manifest, held = build(pairs, vr.Corpus(), system)

    print(f"candidate pairs {len(pairs)}; requests {len(requests)}; held {len(held)} {dict(Counter(h['reason'] for h in held))}")
    print("requests by kind:", dict(Counter(m["kind"] for m in manifest.values())),
          "| by band:", dict(Counter(m["similarity_band"] for m in manifest.values())))
    sys_tok = len(system) // 4
    inp = sum(sys_tok + m["message_chars"] // 4 for m in manifest.values())
    n = len(requests)
    # Calibration: the idea-card resonance run on Sonnet 5.5 (1,319 calls) averaged 265 output tokens, median 30.
    cached = lambda price, rate: (inp - sys_tok * n) * price + sys_tok * n * rate  # noqa: E731
    print("estimate (Batch rate $1 in / $5 out per M; output at the earlier run's 265-token mean, and at 3x that):")
    for label, in_cost in (("system prompt cached (cache read $0.10/M)", cached(1, 0.10) / 1e6),
                           ("no cache hits", inp * 1 / 1e6)):
        print(f"  {label}: input ${in_cost:,.2f} + output ${n * 265 * 5 / 1e6:,.2f} = ${in_cost + n * 265 * 5 / 1e6:,.2f}"
              f"  (output at 3x: ${in_cost + n * 795 * 5 / 1e6:,.2f})")
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    vr.DATA_DIR.mkdir(parents=True, exist_ok=True)
    pilot = set(pilot_ids(manifest))
    (vr.DATA_DIR / "vlog_resonance_pilot_requests.json").write_text(
        json.dumps([r for r in requests if r["custom_id"] in pilot], ensure_ascii=False), encoding="utf-8")
    requests = [r for r in requests if r["custom_id"] not in pilot]      # the full set leaves the pilot out
    print(f"pilot {len(pilot)} written separately; full set now {len(requests)}")
    vr.SPEC.requests_path.write_text(json.dumps(requests, ensure_ascii=False), encoding="utf-8")
    vr.SPEC.manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    (vr.DATA_DIR / "vlog_resonance_held.json").write_text(json.dumps(held, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nWrote {len(requests)} requests, manifest, and {len(held)} held pairs to {vr.DATA_DIR}")


if __name__ == "__main__":
    main()

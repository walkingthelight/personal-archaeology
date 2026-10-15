#!/usr/bin/env python3
"""Handle correction, build (Resonance close-out brief, Step 1). BUILD ONLY: no API call is made here.

Scans the live archive for every card whose Summary, Detailed Description or Open Questions names the journal-owner handle (`paladincub` followed by anything,
case-insensitive; the model, not this phrase screen, judges which of them need a correction), and builds one Batch request per card: Desktop's prompt
(`handle_correction_prompt_2026-10.txt`, used as-is, SHA-256 recorded), the card's Title / Summary / Detailed Description / Open Questions 1-5 tagged
`===CARD:<id>===`. Settings: `models.SONNET`, `thinking: {type: adaptive}`, `output_config.effort: high`, max_tokens 8192, no cache_control.
Cost guard: estimate from the full run's measured output tokens per request and the actual request sizes; stops above $6.00.

Outputs (Archive Index/): handle_correction_requests_2026-10.json, handle_correction_manifest_2026-10.json, handle_correction_build_report_2026-10.md.
Refuses to overwrite unless --force. Submission: `pa_batch.py handle_correction submit --apply`.

Usage:
    python3 handle_correction_build.py [--force]

Project: Personal Archaeology — resonance close-out
Status: active (build only)
Needs: stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, models, paths  # noqa: E402
from pa.passes import handle_correction as hc  # noqa: E402

AI = paths.ARCHIVE_INDEX
PROMPT = AI / "handle_correction_prompt_2026-10.txt"
COST_LIMIT = 6.00
IN_PER_M, OUT_PER_M, BATCH_FACTOR = 2.00, 10.00, 0.5
OUT_TOKENS_PER_REQUEST = 349_834 / 1_319  # measured on the full run (thinking included); a no-change answer is far shorter, an edit answer a little longer
MAX_TOKENS, EFFORT = 8192, "high"


class BuildError(Exception):
    pass


def card_message(path):
    raw = (paths.CATALOG / path).read_text(encoding="utf-8")
    parsed = cardtext.parse_card(raw)
    text = cardtext.compose_card_text(parsed, max_oq=5) if parsed["has_structure"] and parsed["title"] else cardtext.strip_open_questions_beyond(raw, 5).strip()
    return f"===CARD:{path}===\n{text}\n"


def estimate(chars_total, n, system_chars):
    tin = (chars_total + n * system_chars) / 4
    tout = n * OUT_TOKENS_PER_REQUEST
    return (tin / 1e6 * IN_PER_M + tout / 1e6 * OUT_PER_M) * BATCH_FACTOR, tin, tout


def cost_guard(chars_total, n, system_chars, limit=COST_LIMIT):
    est = estimate(chars_total, n, system_chars)
    if est[0] > limit:
        raise BuildError(f"estimated cost ${est[0]:.2f} exceeds the ${limit:.2f} guard")
    return est


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    out_req, out_man, out_rep = (AI / n for n in ("handle_correction_requests_2026-10.json", "handle_correction_manifest_2026-10.json",
                                                   "handle_correction_build_report_2026-10.md"))
    if any(p.exists() for p in (out_req, out_man, out_rep)) and not args.force:
        print("outputs exist; use --force")
        return 1
    system = PROMPT.read_text(encoding="utf-8")
    sha = hashlib.sha256(PROMPT.read_bytes()).hexdigest()
    uid_of = {json.loads(l)["path"]: json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()}
    cards = [p for p in sorted(uid_of) if hc.scan_card((paths.CATALOG / p).read_text(encoding="utf-8"))]
    requests, manifest, chars = [], {}, 0
    for p in cards:
        msg = card_message(p)
        chars += len(msg)
        cid = "hc_" + hashlib.sha256(uid_of[p].encode()).hexdigest()[:24]
        requests.append({"custom_id": cid, "params": {"model": models.SONNET, "max_tokens": MAX_TOKENS, "thinking": {"type": "adaptive"},
                                                       "output_config": {"effort": EFFORT}, "system": system, "messages": [{"role": "user", "content": msg}]}})
        manifest[cid] = {"path": p, "card_uid": uid_of[p], "card_sha256": hashlib.sha256((paths.CATALOG / p).read_bytes()).hexdigest(), "max_tokens": MAX_TOKENS}
    try:
        if len({r["custom_id"] for r in requests}) != len(requests):
            raise BuildError("custom_id collision")
        est, tin, tout = cost_guard(chars, len(requests), len(system))
    except BuildError as e:
        print(f"STOP: {e}")
        return 1
    out_req.write_text(json.dumps(requests, ensure_ascii=False), encoding="utf-8")
    out_man.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    L = ["# Handle correction: build report (close-out brief, Step 1)", "", "**Build only: no API call was made.**", "",
         f"- Live cards read: {len(uid_of):,}; cards naming the handle (`paladincub*`, any case) in Summary, Detailed Description or an Open Question: **{len(cards)}**. "
         "The model, not this phrase screen, judges which of them need a correction.",
         f"- Prompt `{PROMPT.name}`: SHA-256 `{sha}`, {len(system):,} characters (not edited).",
         f"- Model `{models.SONNET}`, `thinking: {{type: adaptive}}`, `effort: {EFFORT}`, max_tokens {MAX_TOKENS}, no cache_control. Input per request: the card's Title, Summary, Detailed Description, Open Questions 1-5.",
         f"- Estimated input about {tin:,.0f} tokens and output about {tout:,.0f}; claude-sonnet-5-5 $2.00 / $10.00 per million, Batch 50%: **estimate ${est:.2f}** (guard ${COST_LIMIT:.2f}).",
         f"- Files: `{out_req.name}` ({out_req.stat().st_size:,} bytes, {len(requests)} requests), `{out_man.name}` ({out_man.stat().st_size:,} bytes)."]
    out_rep.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())

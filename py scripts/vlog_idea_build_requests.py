#!/usr/bin/env python3
"""
vlog_idea_build_requests.py

Build the Batch API requests for the vlog Idea-card pass (Pass 2) over every vlog entry whose Summary card is `Idea?` TRUE.
One request per entry. The system prompt is read verbatim from the signed-off file
`Briefs and Documentation/Vlog Idea Card Prompt - DRAFT for sign-off.md` (between "## System prompt" and "## Open decisions");
the user message is the entry date, the transcript, the idea types the Summary pass assigned with the quote it attached to each
(`monologue: talking` is left out), and the name corrections whose variant appears in this transcript (high confidence,
prose-safe only: `names_apply_to_cards.body_safe`).

Writes under `Archive Index/vlog_idea/`: vlog_idea_requests.json (all but the pilot), vlog_idea_pilot_requests.json (the 15-entry
pilot, written once), vlog_idea_manifest.json (all). Then:
    python3 "py scripts/pa_batch.py" vlog_idea submit --requests vlog_idea_pilot_requests.json --state vlog_idea_pilot_state.json [--apply]
    python3 "py scripts/pa_batch.py" vlog_idea fetch --state vlog_idea_pilot_state.json --parsed vlog_idea_pilot_parsed.json
    python3 "py scripts/pa_batch.py" vlog_idea submit [--apply]       # the rest, after the pilot is read

Dry run by default (counts and a cost estimate); --apply writes the files.

Project: Personal Archaeology — Cataloguing (Journaling, vlog pass 2)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only (ANTHROPIC_API_KEY only for the pa_batch.py submit step it feeds)
"""
import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import models, paths  # noqa: E402
from pa.passes import vlog_idea as vi  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402
import names_apply_to_cards as na  # noqa: E402

PROMPT = paths.ARCHIVE / "Briefs and Documentation" / "Vlog Idea Card Prompt - DRAFT for sign-off.md"
MAX_TOKENS = 20000
MONOLOGUE = {"monologue: talking"}      # theatrical monologues are kept (Fiction / Theatrical Monologue), so is proto-essay
MUST_CONTAIN = ("ONE CARD PER DISTINCT IDEA", "===NO CARD===", "source_start", "NAME CORRECTIONS", "Only Carlos's own words count")
PILOT_SEED, PILOT_PLAN = 20261130, (("essay-worthy", "clear", 2), ("essay-worthy", "uncertain", 2), ("vignette", None, 2),
                                    ("premise", None, 2), ("story-idea", None, 1), ("character-concept", None, 1),
                                    ("poetry-lyrics", None, 2), ("proto-essay", None, 1), ("other", None, 1))


def system_prompt(path=PROMPT):
    s = Path(path).read_text(encoding="utf-8").split("## System prompt", 1)[1].split("## Open decisions", 1)[0].strip()
    missing = [t for t in MUST_CONTAIN if t not in s]
    if missing:
        raise SystemExit(f"STOP: the prompt lacks {missing}; not the signed-off Idea-card prompt.")
    return s


def name_corrections(transcript, rules):
    out = []
    for cat, var, cor in rules:
        if na.body_safe(var, cor) and na.phrase_re(var).search(transcript):
            out.append(f'- "{var}" -> {cor}')
    return out


def user_message(date_time, transcript, rec, rules):
    ptr = [f'- {t}: "{rec["idea_quotes"].get(t, "").strip()}"' for t in rec["idea_types"] if t not in MONOLOGUE]
    note = f"\nReview note: {rec['idea_note']}" if rec.get("idea_note") else ""
    corr = name_corrections(transcript, rules) or ["(none)"]
    return (f"ENTRY DATE: {date_time or 'not available'}\nTRANSCRIPT:\n{transcript}\n\nIDEA TYPES AND POINTERS:\n"
            + "\n".join(ptr or ["(none)"]) + note + "\n\nNAME CORRECTIONS:\n" + "\n".join(corr))


def build(parsed, manifest, read_transcript, rules, system):
    requests, man = [], {}
    for cid, rec in parsed.items():
        if not rec.get("idea") or not [t for t in rec["idea_types"] if t not in MONOLOGUE]:
            continue
        m = manifest[cid]
        text = read_transcript(m["file"])
        rid = "videa_" + m["source_uid"]
        requests.append({"custom_id": rid, "params": {
            "model": models.SONNET_5_5, "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "thinking": {"type": "between_tools"},
            "messages": [{"role": "user", "content": user_message(m["date"], text, rec, rules)}]}})
        man[rid] = {"source_uid": m["source_uid"], "summary_custom_id": cid, "file": m["file"], "words": m["words"],
                    "idea_types": [t for t in rec["idea_types"] if t not in MONOLOGUE], "idea_confidence": rec["idea_confidence"]}
    return requests, man


def pilot_ids(man, plan=PILOT_PLAN, seed=PILOT_SEED, max_words=5000):
    rng, chosen = random.Random(seed), []
    for typ, conf, n in plan:
        pool = sorted(c for c, m in man.items() if typ in m["idea_types"] and m["words"] <= max_words and c not in chosen
                      and (conf is None or m["idea_confidence"] == conf))
        chosen += rng.sample(pool, min(n, len(pool)))
    long_pool = sorted(c for c, m in man.items() if m["words"] > max_words and "essay-worthy" in m["idea_types"])
    return chosen + (rng.sample(long_pool, 1) if long_pool else [])


def main():
    ap = argparse.ArgumentParser(description="Build vlog Idea-card batch requests; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    system = system_prompt()
    parsed = json.loads(vs.SPEC.parsed_path.read_text(encoding="utf-8"))["parsed"]
    manifest = json.loads(vs.SPEC.manifest_path.read_text(encoding="utf-8"))
    rules, _ = na.load_rules()
    requests, man = build(parsed, manifest, lambda rel: (paths.RAW_SOURCE_DATA / rel).read_text(encoding="utf-8"), rules, system)
    pilot_file = vi.DATA_DIR / "vlog_idea_pilot_requests.json"
    pilot = {r["custom_id"] for r in json.loads(pilot_file.read_text(encoding="utf-8"))} if pilot_file.exists() else set(pilot_ids(man))
    chars = [len(r["params"]["messages"][0]["content"]) for r in requests]
    sys_tok = len(system) // 4
    inp = sum(sys_tok + c // 4 for c in chars)
    print(f"entries with an Idea card candidate {len(requests)} (pilot {len(pilot)}); system prompt ~{sys_tok} tokens")
    print("by idea type:", dict(Counter(t for m in man.values() for t in m["idea_types"])))
    print(f"input ~{inp:,} tokens; output at ~1,800 tokens per call: ${inp * 1e-6 + len(requests) * 1800 * 5e-6:,.2f} "
          f"(Batch, system prompt cached would save about ${sys_tok * len(requests) * 0.9e-6:,.2f})")
    print("pilot:", [(man[c]["idea_types"][0], man[c]["words"]) for c in sorted(pilot)])
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    vi.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not pilot_file.exists():                  # the pilot that was run stays exactly as it was sent
        pilot_file.write_text(json.dumps([r for r in requests if r["custom_id"] in pilot], ensure_ascii=False), encoding="utf-8")
    vi.SPEC.requests_path.write_text(json.dumps([r for r in requests if r["custom_id"] not in pilot], ensure_ascii=False), encoding="utf-8")
    vi.SPEC.manifest_path.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nWrote requests, pilot and manifest to {vi.DATA_DIR}")


if __name__ == "__main__":
    main()

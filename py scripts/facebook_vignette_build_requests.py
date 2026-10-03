#!/usr/bin/env python3
"""Builds Batch API requests for the Vignette Subcategory Classification
pass, per `Facebook Cataloguing — Vignette Subcategory Classification —
Spec for Code.md` §§3-5. System prompt confirmed verbatim with Carlos
before this file was written (2026-09-21) -- do not edit the prompt text
without a fresh sign-off.

Single flat batch, one task (open-vocabulary label proposal) applied
uniformly to both populations (new drafts + existing cards) -- unlike the
companion Essay Subfolder pass, there's no fixed taxonomy to classify into
and no asymmetry between populations, so there's only one call shape here,
not two.

Usage:
    ./facebook_vignette_build_requests.py                          # prototype population
    ./facebook_vignette_build_requests.py --population X --requests-out Y --manifest-out Z

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/facebook_vignette_subcategory"
)
DEFAULT_POPULATION = OUT_DIR / "vignette_prototype.jsonl"
DEFAULT_REQUESTS_PATH = OUT_DIR / "vignette_prototype_requests.json"
DEFAULT_MANIFEST_PATH = OUT_DIR / "vignette_prototype_manifest.json"

MODEL = models.SONNET
MAX_TOKENS = 1500  # generous for thinking + a one-sentence rationale; no draft body

SEED_VOCAB_BLOCK = """- named-pet-vignette — a named pet (often a dog) is a central figure.
- bar-nightlife-scene
- chorus-rehearsal-scene — choir/musical rehearsal settings.
- family-gathering-scene
- transit-stranger-encounter — subway/bus/plane/commute settings.
- bear-community-cruising-scene
- domestic-relationship-moment"""

SYSTEM_PROMPT = f"""You are reading a piece of short fiction from Carlos's personal creative archive — either a newly-drafted vignette or an already-catalogued one. All of these units are already confirmed to be vignette-shaped (a moment actually narrated, staged action unfolding beat by beat) and filed together in one large catch-all folder. Your job is to propose a short descriptive label capturing what makes this particular piece distinctive within that broad territory — the kind of thing that would let someone browsing a list of labels guess what the piece is actually about or how it's shaped.

STARTING VOCABULARY

Reuse a close match from this list when one genuinely fits:

{SEED_VOCAB_BLOCK}

Propose a new short label (2-4 words, lowercase-hyphenated, e.g. new-label-here) only when the real pattern genuinely isn't represented above — don't force a stretch fit onto the list. This starting list is a launching point, not a fixed taxonomy; if most of what you're seeing doesn't match it, say so with your own label rather than picking the closest weak match.

TASK

Read the title, summary, and detailed description given to you and propose exactly one label describing what makes this piece distinctive — a setting, a recurring figure or relationship, a structural device, whatever is actually the most identifying thing about it. There is no quote-grounding requirement — this is a pure labeling task, not idea-extraction, nothing to cite verbatim.

Always give a one-sentence rationale for your label choice, even when it's obvious.

OUTPUT FORMAT

Respond in plain text only, using the exact delimiter below — no JSON, no markdown formatting, no extra commentary outside this block. Produce the block exactly once — work out your answer in your own thinking first, then write the block once.

===UID:<uid>===
proposed_label: <label>
rationale: <one sentence>

Produce exactly one block for the unit you are given."""


def build_call(unit):
    user_text = f"UID: {unit['uid']}\nTITLE: {unit['title']}\nSUMMARY: {unit['summary']}\nDETAILED DESCRIPTION:\n{unit['detailed_description']}"
    request = {
        "custom_id": f"unit_{unit['uid']}",
        "params": {
            "model": MODEL,
            "max_tokens": MAX_TOKENS,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "system": [{"type": "text", "text": SYSTEM_PROMPT}],
            "messages": [{"role": "user", "content": user_text}],
        },
    }
    manifest_entry = {"uid": unit["uid"], "corpus": unit["corpus"]}
    return request, manifest_entry


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--population", default=None)
    ap.add_argument("--requests-out", default=None)
    ap.add_argument("--manifest-out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    population_path = Path(args.population) if args.population else DEFAULT_POPULATION
    requests_out = Path(args.requests_out) if args.requests_out else DEFAULT_REQUESTS_PATH
    manifest_out = Path(args.manifest_out) if args.manifest_out else DEFAULT_MANIFEST_PATH

    units = load_jsonl(population_path)
    requests, manifest = [], {}
    for unit in units:
        request, manifest_entry = build_call(unit)
        requests.append(request)
        manifest[request["custom_id"]] = manifest_entry

    print(f"Units read: {len(units)}")
    print(f"Calls built: {len(requests)}")
    print(f"Model: {MODEL}, max_tokens: {MAX_TOKENS}, effort: medium, thinking: adaptive")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    requests_out.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {requests_out}")
    print(f"Wrote {manifest_out}")


if __name__ == "__main__":
    main()

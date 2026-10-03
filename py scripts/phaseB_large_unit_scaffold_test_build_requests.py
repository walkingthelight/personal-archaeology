#!/usr/bin/env python3
"""
phaseB_large_unit_scaffold_test_build_requests.py

Builds the 4 Batch API requests for the §3 two-model comparison test
(`Facebook Cataloguing -- Resonance Review, Large-Unit Handling -- Spec
for Code.md`, §3 as finalized in §7): units 481 (252 cards, 429 own
candidate edges) and 449 (139 cards, 260 own candidate edges), each run
once on Opus 5.5 and once on Sonnet 5, at full original scale -- no
sub-clustering (§7 withdrew that), no edge-batching (only built if this
test actually shows truncation).

New prompt shape ("Shape C" -- scaffolded confirm/reject over a full
pre-computed edge list), NOT the original production pass's Shape A (open
cluster discovery) or Shape B (single forced pair) -- this task gives the
model every card in the unit plus a NUMBERED list of specific pairs
already known to have cleared 0.60 embedding similarity
(`phaseB_candidates_new_cards_2026-09-22.jsonl`), and asks for an explicit
confirm/reject verdict on every one. Bakes in §5's universal
specific-claim-vs-topic instruction as the reason these pairs are suspect,
not as a conditional add-on. System prompt text reviewed and approved by
Carlos (2026-09-23) before this script was written -- reproduced verbatim
below, not paraphrased.

Reuses `model_selection_test.py`'s `load_clean_card` (Fix 5: strips any
Open Question numbered beyond 5 -- prior write-back leakage -- before a
card's text ever reaches the model), same as the original production
build script.

Does NOT touch `resonance_requests.json` / `resonance_manifest.json` (the
original production pass's live files) -- writes to new
`large_unit_scaffold_test_*` files instead.

Usage:
    ./phaseB_large_unit_scaffold_test_build_requests.py --dry-run
    ./phaseB_large_unit_scaffold_test_build_requests.py

Project: Personal Archaeology — resonance experiments
Status: done (finished experiment)
Needs: stdlib only
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from model_selection_test import IDEAS_BASE, load_clean_card  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

ARCHIVE_INDEX = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REVIEW_UNITS_PATH = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-22.json"
CANDIDATES_PATH = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
REQUESTS_PATH = ARCHIVE_INDEX / "large_unit_scaffold_test_requests.json"
MANIFEST_PATH = ARCHIVE_INDEX / "large_unit_scaffold_test_manifest.json"

TEST_UNIT_INDICES = [481, 449]
MODELS = {"opus": models.OPUS, "sonnet": models.SONNET}
MAX_TOKENS = 64000

SHAPE_C_SYSTEM_PROMPT = """You are reviewing a set of pre-identified candidate pairs from Carlos's personal creative archive, "Just The Ideas," for genuine resonance.

THE STANDARD: resonance means two cards express the same specific claim or mechanism, not just the same general topic or vocabulary. Two pieces that both mention grief are not resonant. Two pieces that independently arrive at the same specific claim about how grief works — in different contexts, sharing no vocabulary — are.

WHY YOU'RE SEEING THESE SPECIFIC PAIRS: every pair below was flagged by embedding similarity, which measures topical/thematic closeness, not shared claims. This set's cards were grouped by topic in the first place — that is exactly why most of these flagged pairs will NOT hold up under the standard above. Confirm a pair ONLY if you can name the one specific shared claim or mechanism both cards independently arrive at. If the two cards merely address the same subject, sit in the same collection, or use similar language, reject it — surface-level similarity is the reason each pair was flagged, not evidence of resonance.

BE SKEPTICAL BY DEFAULT. Reject is the default expectation for every pair, not a fallback. A set where most or all pairs are rejected is a completely normal, expected result.

SCALE DOES NOT LOWER THE BAR. You may be given as few as a handful of pairs or as many as several hundred. The same skepticism and the same standard apply regardless of count. Working through a long list is not itself a reason to start confirming more readily near the end, and having read many cards is not a reason to find a connection that isn't there.

ONLY REFERENCE CARDS ACTUALLY PROVIDED TO YOU. Every card you may reference will appear tagged ===CARD:<id>===. Never reference, infer the existence of, or compare against any card not explicitly given to you.

--- WORKED EXAMPLES (invented for calibration only — not drawn from the real archive) ---

Example — CONFIRM:
Pair: an essay about learning to say no without over-explaining, prompted by watching a friend give a clean refusal at a family gathering / an essay about realizing a therapist's silence was itself a kind of refusal — that filling the silence with justification would have undone it.
Both independently arrive at the same specific claim: explaining or justifying a refusal undoes its power.

verdict: confirm
shared_mechanism: Both argue that explaining or justifying a refusal undoes its power — the refusal only holds if left unexplained.
confidence: high

Example — REJECT (shared topic, not shared claim):
Pair: an essay on the specific grammar of a regional slang term / an essay on a family recipe passed down with no written instructions, both filed under the same "oral tradition" theme.
Both are about things passed down informally, but neither makes a claim about how or why that transmission works that the other shares — one is about language drift, the other about cooking technique.

verdict: reject

--- END WORKED EXAMPLES ---

INPUT: you will receive every card referenced by any pair below, each tagged ===CARD:<id>===, followed by a numbered list of pairs to judge, each tagged ===PAIR:<n>=== with its two card ids.

TASK: for EVERY numbered pair listed — not a subset, not just the ones that seem promising — give an explicit verdict against the standard above.

OUTPUT FORMAT: plain text only, no JSON, no markdown formatting, no commentary outside this structure. One block per pair, in the same numeric order given, covering every pair with no gaps or skips:

===VERDICT:<n>===
verdict: confirm | reject
shared_mechanism: <one sentence naming the specific shared claim/mechanism — required if verdict is confirm, omit entirely if reject>
confidence: high | medium | low

After all pairs, add exactly one completion block:

===COMPLETION===
pairs_reviewed: <count — must equal the number of ===VERDICT:<n>=== blocks you produced>
pairs_confirmed: <count — must equal the number of those blocks with verdict: confirm>"""


def load_test_units():
    review_units = json.load(REVIEW_UNITS_PATH.open(encoding="utf-8"))["review_units"]
    units = {idx: review_units[idx] for idx in TEST_UNIT_INDICES}

    unit_of_card = {}
    for idx, members in units.items():
        for card in members:
            unit_of_card[card] = idx

    edges_by_unit = {idx: [] for idx in TEST_UNIT_INDICES}
    for line in CANDIDATES_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        a, b = r["card_a"], r["card_b"]
        ua, ub = unit_of_card.get(a), unit_of_card.get(b)
        if ua is not None and ua == ub:
            edges_by_unit[ua].append((a, b))

    return units, edges_by_unit


def build_user_message(members, edges):
    parts = []
    for m in members:
        text = load_clean_card(IDEAS_BASE / m)
        parts.append(f"===CARD:{m}===\n{text}\n")
    parts.append("--- PAIRS TO JUDGE ---\n")
    for n, (a, b) in enumerate(edges, start=1):
        parts.append(f"===PAIR:{n}===\ncard_a: {a}\ncard_b: {b}\n")
    return "\n".join(parts)


def build_requests(units, edges_by_unit):
    requests, manifest = [], {}
    for idx, members in units.items():
        edges = edges_by_unit[idx]
        missing = [m for m in members if not (IDEAS_BASE / m).exists()]
        if missing:
            sys.exit(f"Missing card(s) on disk for unit {idx}, aborting: {missing}")

        user_message = build_user_message(members, edges)
        for model_key, model_id in MODELS.items():
            custom_id = f"{idx}_{model_key}"
            requests.append({
                "custom_id": custom_id,
                "params": {
                    "model": model_id,
                    "max_tokens": MAX_TOKENS,
                    "thinking": {"type": "adaptive"},
                    "output_config": {"effort": "medium"},
                    "system": SHAPE_C_SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": user_message}],
                },
            })
            manifest[custom_id] = {
                "unit_index": idx,
                "model": model_id,
                "size": len(members),
                "members": members,
                "edges": [{"card_a": a, "card_b": b} for a, b in edges],
                "edge_count": len(edges),
                "max_tokens": MAX_TOKENS,
            }
    return requests, manifest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    units, edges_by_unit = load_test_units()
    for idx in TEST_UNIT_INDICES:
        print(f"unit {idx}: {len(units[idx])} cards, {len(edges_by_unit[idx])} own candidate edges")

    requests, manifest = build_requests(units, edges_by_unit)
    print(f"\nBuilt {len(requests)} requests (2 units x 2 models)")
    for r in requests:
        cid = r["custom_id"]
        msg_len = len(r["params"]["messages"][0]["content"])
        print(f"  {cid}: max_tokens={r['params']['max_tokens']}, user message length={msg_len:,} chars, "
              f"edges={manifest[cid]['edge_count']}")

    if args.dry_run:
        print("\n[dry-run] not writing anything")
        return

    REQUESTS_PATH.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {REQUESTS_PATH}")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

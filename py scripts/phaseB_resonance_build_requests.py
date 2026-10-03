#!/usr/bin/env python3
"""
phaseB_resonance_build_requests.py

Stage 1 of the production Resonance-by-API pass
(Briefs and Documentation/Resonance by API — Production Cluster Review Pass.md).
Builds Batch API requests for the 550 non-isolate review units in
phaseB_candidates.jsonl (529 Shape A cluster-review units + 21 Shape B
pair-review units). The 504 isolates need no request at all.

System prompts reproduced VERBATIM from the finalized spec (copied directly
from the doc, not retyped/paraphrased) -- see that doc's "Shape A/B — Final
System Prompt" sections for the five fixes' rationale.

Fix 5 (shared, both shapes): every card's text is cleaned via
model_selection_test.py's already-validated `strip_extra_open_questions` --
strips any Open Question numbered beyond 5 (a prior manual write-back
annotation, never organic content) before it ever reaches a ===CARD:<id>===
block. Reused, not reimplemented -- same function, same verified behavior.

Fix 1 (Shape A): card IDs are the real archive path relative to Ideas/,
exactly as stored in each unit's `members` list -- no lookup table needed at
write-back time.

Sizing note (per spec): max_tokens scales with unit size, since the 24
tier2 units at 20-38 cards and the tag_motif/giant-subcluster units up to
49 cards need more headroom than a 2-9 card cluster.

Usage:
    python3 phaseB_resonance_build_requests.py --dry-run
    python3 phaseB_resonance_build_requests.py --sample 5
    python3 phaseB_resonance_build_requests.py

Project: Personal Archaeology — resonance batch runs
Status: done (re-runnable)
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

BASE = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive"
)
JTI = BASE / "Archive Index"
CANDIDATES_PATH = JTI / "phaseB_candidates.jsonl"
REQUESTS_PATH = JTI / "resonance_requests.json"
MANIFEST_PATH = JTI / "resonance_manifest.json"

MODEL = models.SONNET
SHAPE_A_TYPES = {
    "main_partition_cluster", "giant_subcluster_small_medium",
    "giant_residual_theme_batch", "tier2_secondary_cluster", "tag_motif_cluster",
}
SHAPE_B_TYPES = {"tier3_micro_cluster"}

SHAPE_A_SYSTEM_PROMPT = """You are reviewing a cluster of cards from Carlos's personal creative archive, "Just The Ideas," for genuine resonance between its members.

THE STANDARD: resonance means two cards express the same specific claim or mechanism, not just the same general topic or vocabulary. Two pieces that both mention grief are not resonant. Two pieces that independently arrive at the same specific claim about how grief works — in different contexts, sharing no vocabulary — are.

BE SKEPTICAL BY DEFAULT. This cluster was grouped by topical/thematic similarity, which is exactly why most pairs inside it will NOT share a specific mechanism — they share a subject, not a claim. Your job is to find the real minority of genuine connections, not to wave through the majority that merely sit near each other topically. A cluster with zero genuine connections is a completely normal, expected result — do not strain to find something that isn't there.

CLUSTER SIZE VARIES. You may be given as few as 2 cards or as many as roughly 48. The same skepticism applies regardless of size. Having read a large cluster and invested real effort is not itself a reason to find a connection — the bar for "genuine" does not move with cluster size, and a 48-card cluster returning zero or one link is just as valid an outcome as a 4-card cluster doing the same.

ONLY REFERENCE CARDS ACTUALLY PROVIDED TO YOU. Every card you may reference will appear in this prompt tagged ===CARD:<id>===. Never reference, infer the existence of, or compare against any card not explicitly given to you in this cluster.

--- WORKED EXAMPLES (invented for calibration only — not drawn from the real archive) ---

Example A — a cluster where ONE real connection exists among several unrelated cards:

Cluster of 4 cards: (1) an essay about learning to say no without over-explaining, prompted by watching a friend give a clean refusal at a family gathering; (2) an essay about a childhood fear of the ocean; (3) an essay about realizing a therapist's silence was itself a kind of refusal — that filling the silence with justification would have undone it; (4) an essay about choosing a college major. Cards 1 and 3 independently arrive at the same specific claim — that explaining a refusal surrenders its power. Cards 2 and 4 connect to nothing in this set.

===LINK===
card_a: Essays/Self & Psychology/Learning to Say No Without the Speech.md
card_b: Essays/Self & Psychology/The Silence That Was Also a No.md
shared_mechanism: Both argue that explaining or justifying a refusal undoes its power — the refusal only holds if left unexplained.
confidence: high
===COMPLETION===
cards_considered: 4
links_confirmed: 1

Example B — a cluster with NO genuine connections (a valid, expected result):

Cluster of 5 cards, all about family holidays, but each making a different, unrelated point (one about travel logistics, one about a specific argument, one about a recipe tradition, one about a childhood memory, one about a gift exchange). All share the holiday topic; none share a specific claim or mechanism with any other.

===COMPLETION===
cards_considered: 5
links_confirmed: 0

--- END WORKED EXAMPLES ---

INPUT: you will receive every card in one cluster, each tagged ===CARD:<id>=== with its full text (Title, Summary, Detailed Description, Open Questions). The <id> is the card's real archive file path — use it exactly as given in any output.

TASK: read every card. Identify every genuine connection between any two cards in this set that meets the standard above. Do not force a judgment on every possible pair — most pairs will share nothing, and you should simply not mention them. Report only real, specific, mechanism-level connections you actually find.

OUTPUT FORMAT: plain text only, no JSON, no markdown formatting, no commentary outside this structure. One block per confirmed connection found (zero blocks is valid and expected):

===LINK===
card_a: <id, exactly as given in the ===CARD:<id>=== tag>
card_b: <id, exactly as given in the ===CARD:<id>=== tag>
shared_mechanism: <one sentence naming the specific shared claim/mechanism>
confidence: high | medium | low

After all found connections (or none), add exactly one completion block:

===COMPLETION===
cards_considered: <count — must equal the number of cards given to you>
links_confirmed: <count — must equal the number of ===LINK=== blocks you actually produced above>"""

SHAPE_B_SYSTEM_PROMPT = """You are reviewing one pre-identified pair of cards from Carlos's personal creative archive, "Just The Ideas," for genuine resonance.

THE STANDARD: resonance means two cards express the same specific claim or mechanism, not just the same general topic or vocabulary. Two pieces that both mention grief are not resonant. Two pieces that independently arrive at the same specific claim about how grief works — in different contexts, sharing no vocabulary — are.

BE SKEPTICAL BY DEFAULT. This pair was flagged as similar by embedding distance, which measures topical/thematic closeness, not shared claims. Most flagged pairs will NOT hold up under the standard above. Reject is the default expectation, not a fallback.

--- WORKED EXAMPLES (invented for calibration only — not drawn from the real archive) ---

Example A — CONFIRM:
Card A: an essay about learning to say no without over-explaining, prompted by watching a friend give a clean refusal at a family gathering.
Card B: an essay about realizing a therapist's silence was itself a kind of refusal — that filling the silence with justification would have undone it.
Both independently arrive at the same specific claim: explaining or justifying a refusal undoes its power.

verdict: confirm
shared_mechanism: Both argue that explaining or justifying a refusal undoes its power — the refusal only holds if left unexplained.
confidence: high

Example B — REJECT:
Card A: an essay about a childhood fear of the ocean.
Card B: an essay about choosing a college major.
Both are personal reflective essays, flagged as similar by topic/tone, but share no specific claim or mechanism.

verdict: reject

--- END WORKED EXAMPLES ---

INPUT: you will receive both cards' full text (Title, Summary, Detailed Description, Open Questions), each tagged ===CARD:<id>===. The <id> is the card's real archive file path.

TASK: judge this one pair against the standard above.

OUTPUT FORMAT: plain text only, no JSON, no markdown formatting, no commentary outside this structure.

verdict: confirm | reject
shared_mechanism: <one sentence naming the specific shared claim/mechanism — required if verdict is confirm, omit entirely if reject>
confidence: high | medium | low"""


def load_units():
    with CANDIDATES_PATH.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_cluster_message(members):
    parts = []
    for m in members:
        text = load_clean_card(IDEAS_BASE / m)
        parts.append(f"===CARD:{m}===\n{text}\n")
    return "\n".join(parts)


def max_tokens_for_size(size):
    return min(32000, 6000 + 350 * size)


def build_request(unit):
    members = unit["members"]
    user_message = build_cluster_message(members)

    if unit["unit_type"] in SHAPE_A_TYPES:
        system = SHAPE_A_SYSTEM_PROMPT
        max_tokens = max_tokens_for_size(unit["size"])
    else:
        system = SHAPE_B_SYSTEM_PROMPT
        max_tokens = 4096

    return {
        "custom_id": unit["unit_id"],
        "params": {
            "model": MODEL,
            "max_tokens": max_tokens,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "system": system,
            "messages": [{"role": "user", "content": user_message}],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="build and report, write nothing")
    parser.add_argument("--sample", type=int, default=None, help="only the first N non-isolate units")
    args = parser.parse_args()

    units = load_units()
    non_isolate = [u for u in units if u["unit_type"] != "isolate"]
    print(f"Loaded {len(units):,} total units, {len(non_isolate):,} need a request "
          f"({len(units) - len(non_isolate):,} isolates skipped)")

    if args.sample:
        non_isolate = non_isolate[: args.sample]
        print(f"--sample {args.sample}: restricting to first {len(non_isolate)} units")

    shape_a_count = sum(1 for u in non_isolate if u["unit_type"] in SHAPE_A_TYPES)
    shape_b_count = sum(1 for u in non_isolate if u["unit_type"] in SHAPE_B_TYPES)
    print(f"  Shape A: {shape_a_count}  Shape B: {shape_b_count}")

    requests = []
    manifest = {}
    missing_cards = []

    for u in non_isolate:
        for m in u["members"]:
            if not (IDEAS_BASE / m).exists():
                missing_cards.append((u["unit_id"], m))
        if any(u["unit_id"] == mid for mid, _ in missing_cards):
            continue
        req = build_request(u)
        requests.append(req)
        manifest[u["unit_id"]] = {
            "unit_type": u["unit_type"],
            "size": u["size"],
            "members": u["members"],
            "max_tokens": req["params"]["max_tokens"],
        }

    if missing_cards:
        print(f"\n  WARNING: {len(missing_cards)} member card(s) not found on disk, "
              f"their unit(s) skipped: {missing_cards[:5]}")

    print(f"\nBuilt {len(requests):,} requests")
    total_max_tokens_budget = sum(r["params"]["max_tokens"] for r in requests)
    print(f"  total max_tokens budget across all requests: {total_max_tokens_budget:,}")

    if args.dry_run:
        print(f"\n[dry-run] would write {len(requests):,} requests to {REQUESTS_PATH.name}")
        print(f"[dry-run] would write manifest to {MANIFEST_PATH.name}")
        # show one example request's shape for sanity
        if requests:
            ex = requests[0]
            print(f"\nExample request (custom_id={ex['custom_id']}):")
            print(f"  max_tokens={ex['params']['max_tokens']}")
            print(f"  user message length: {len(ex['params']['messages'][0]['content']):,} chars")
            print(f"  user message head:\n{ex['params']['messages'][0]['content'][:300]}")
        return

    with REQUESTS_PATH.open("w", encoding="utf-8") as f:
        json.dump(requests, f, ensure_ascii=False, indent=2)
    print(f"Wrote {REQUESTS_PATH}")

    with MANIFEST_PATH.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

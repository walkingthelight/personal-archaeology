#!/usr/bin/env python3
"""
phaseB_smallmed_production_build_requests.py

Builds the production Batch API requests for the ~500 non-large review
units (2-49 cards each) against the FULLY-CLEANED post-cleanup review
units file (`phaseB_new_review_units_2026-09-24_postcleanup.json`,
rebuilt 2026-09-24 after all four duplicate populations -- 191 cards --
were resolved; see `Facebook Cataloguing -- Duplicate Cleanup Log.md`).

The original small/medium pipeline (`phaseB_resonance_build_requests.py`)
read from a different, older candidates file
(`phaseB_candidates.jsonl`, with `unit_type` metadata distinguishing
main_partition_cluster / giant_subcluster / tier2 / tag_motif / tier3_micro
types) that predates this session's review-units rebuild and no longer
matches the current file's flat member-list shape. This script targets
the current file instead, but reuses that original script's Shape A and
Shape B system prompts VERBATIM (copied, not retyped) -- the prompts
themselves don't depend on unit_type, only on cluster size:
  - Shape A (open discovery, "read the whole cluster, report only real
    connections you find") for every unit with 3-49 members -- 203 units.
  - Shape B (single scaffolded confirm/reject pair) for every 2-card
    unit -- 275 units.
Neither shape needs pre-computed candidate edges (unlike the large-unit
Shape C pass) -- Shape A does open discovery within its own cluster,
Shape B judges its one pair directly.

The 28 units >= 50 cards are the separate, already-built/submitted Opus
large-unit pass (`phaseB_large_unit_production_build_requests.py`). The
46 isolates (`phaseB_isolates_reviewed.jsonl`) need no request at all --
already mechanically marked reviewed/zero-links.

Fix 5 (Open-Questions cleaning) applied via `model_selection_test.py`'s
already-validated `strip_extra_open_questions`, same as every other
resonance-review pass this project has built.

Model: Sonnet 5, unchanged from the original spec -- Opus is reserved
for the large-unit monolith-risk population only (§11's decision).

DOES NOT SUBMIT. Writes `smallmed_production_requests.json` +
`smallmed_production_manifest.json` and reports token/cost estimates for
review before any Batch API call is made.

Usage:
    ./phaseB_smallmed_production_build_requests.py --dry-run
    ./phaseB_smallmed_production_build_requests.py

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

ARCHIVE_INDEX = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
REVIEW_UNITS_PATH = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-24_postcleanup.json"
REQUESTS_PATH = ARCHIVE_INDEX / "smallmed_production_requests.json"
MANIFEST_PATH = ARCHIVE_INDEX / "smallmed_production_manifest.json"

MODEL = models.SONNET
LARGE_UNIT_MIN = 50

# Verbatim from phaseB_resonance_build_requests.py -- the original, already-validated
# production Shape A/B prompts, reused unchanged, not re-derived.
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


def max_tokens_for_size(size):
    return min(32000, 6000 + 350 * size)


def load_smallmed_units():
    data = json.loads(REVIEW_UNITS_PATH.open(encoding="utf-8").read())
    units = data["review_units"]
    return [(i, u) for i, u in enumerate(units) if 2 <= len(u) <= LARGE_UNIT_MIN - 1]


def build_cluster_message(members):
    parts = []
    for m in members:
        text = load_clean_card(IDEAS_BASE / m)
        parts.append(f"===CARD:{m}===\n{text}\n")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    smallmed = load_smallmed_units()
    shape_a = [(i, u) for i, u in smallmed if len(u) >= 3]
    shape_b = [(i, u) for i, u in smallmed if len(u) == 2]
    print(f"Loaded {len(smallmed)} non-large, non-isolate units: "
          f"{len(shape_a)} Shape A (3-49 cards), {len(shape_b)} Shape B (2 cards)")

    requests, manifest = [], {}
    missing_cards = []

    for i, members in smallmed:
        missing = [m for m in members if not (IDEAS_BASE / m).exists()]
        if missing:
            missing_cards.append((i, missing))
            continue

        user_message = build_cluster_message(members)
        custom_id = f"unit_{i}"

        if len(members) >= 3:
            system = SHAPE_A_SYSTEM_PROMPT
            max_tokens = max_tokens_for_size(len(members))
            shape = "A"
        else:
            system = SHAPE_B_SYSTEM_PROMPT
            max_tokens = 4096
            shape = "B"

        requests.append({
            "custom_id": custom_id,
            "params": {
                "model": MODEL,
                "max_tokens": max_tokens,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium"},
                "system": system,
                "messages": [{"role": "user", "content": user_message}],
            },
        })
        manifest[custom_id] = {
            "unit_index": i, "shape": shape, "model": MODEL,
            "size": len(members), "members": members, "max_tokens": max_tokens,
        }

    if missing_cards:
        raise SystemExit(f"Missing card(s) on disk for {len(missing_cards)} unit(s), aborting: {missing_cards[:5]}")

    total_chars = sum(len(r["params"]["messages"][0]["content"]) for r in requests)
    total_max_tokens_budget = sum(r["params"]["max_tokens"] for r in requests)
    print(f"\nBuilt {len(requests)} requests")
    print(f"Total cards across all units: {sum(len(m['members']) for m in manifest.values())}")
    print(f"Total input chars: {total_chars:,} (~{total_chars // 4:,} tokens, rough estimate)")
    print(f"Total max_tokens budget if every call used its full ceiling: {total_max_tokens_budget:,}")

    if args.dry_run:
        print("\n[dry-run] not writing anything")
        return

    REQUESTS_PATH.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {REQUESTS_PATH}")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

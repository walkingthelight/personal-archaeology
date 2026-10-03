#!/usr/bin/env python3
"""
phaseB_large_unit_production_build_requests.py

Builds the production Batch API requests for the full 28-unit large-unit
resonance pass, per the design locked in `Facebook Cataloguing --
Resonance Review, Large-Unit Handling -- Spec for Code.md` (§§5/7/9/11):

  - Scaffolded confirm/reject over each unit's own pre-computed candidate
    edges ("Shape C"), NOT open discovery -- the same prompt shape
    already built and validated in the 4-call §3 test
    (`phaseB_large_unit_scaffold_test_build_requests.py`), reused
    verbatim here, not re-derived.
  - §5's universal specific-claim-vs-topic instruction baked into every
    unit's prompt uniformly -- §5 dropped the density/subfolder split
    entirely since neither signal discriminates monolith-risk units from
    tight clusters at this population's scale.
  - Full original scale, no sub-clustering, no edge-batching -- §7/§9
    withdrew Leiden re-clustering (it cut disproportionately from the
    confirmed tight clusters) and the §3 test proved neither model needs
    batching at this scale (every one of 429/260 candidate edges got a
    verdict, no truncation, well under the 64,000-token budget).
  - Opus 5.5 for all 28 units, not Sonnet -- §11's decision, based on the
    §9 test's precision gap: Sonnet over-confirmed topic-adjacency pairs
    on the monolith unit specifically, the exact risk this whole design
    question exists to guard against. Sonnet stays unchanged for the
    other ~500-odd smaller units (2-49 cards), a separate pipeline
    (`phaseB_resonance_build_requests.py`) untouched by this script.

Reads from the FULLY-CLEANED POST-CLEANUP review units
(`phaseB_new_review_units_2026-09-24_postcleanup.json`), rebuilt
2026-09-24 after all four duplicate populations (191 cards total) were
resolved across cleanup batches 1-6 (`Facebook Cataloguing -- Duplicate
Cleanup Log.md`). The large-unit population dropped from 29 to 28 units
(one 68-card unit fractured into 65+1 when a bridge card was removed),
now sized 247 down to 52.

Fix 5 (Open-Questions cleaning) applied via `model_selection_test.py`'s
already-validated `strip_extra_open_questions`, same as every other
resonance-review pass this project has built.

DOES NOT SUBMIT. Writes `large_unit_production_requests.json` +
`large_unit_production_manifest.json` and reports token/cost estimates
for review before any Batch API call is made.

Usage:
    ./phaseB_large_unit_production_build_requests.py --dry-run
    ./phaseB_large_unit_production_build_requests.py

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
CANDIDATES_PATH = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
REQUESTS_PATH = ARCHIVE_INDEX / "large_unit_production_requests.json"
MANIFEST_PATH = ARCHIVE_INDEX / "large_unit_production_manifest.json"

MODEL = models.OPUS
MAX_TOKENS = 64000
LARGE_UNIT_MIN = 50

# Verbatim from phaseB_large_unit_scaffold_test_build_requests.py -- validated by the §3 test
# (recall clean on both models at full scale; reproduced here unchanged, not re-derived).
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


def load_large_units():
    data = json.loads(REVIEW_UNITS_PATH.open(encoding="utf-8").read())
    units = data["review_units"]
    large_idx = [i for i, u in enumerate(units) if len(u) >= LARGE_UNIT_MIN]
    assert len(large_idx) == 28, f"expected 28 large units, found {len(large_idx)}"

    unit_of_card = {}
    for idx in large_idx:
        for card in units[idx]:
            unit_of_card[card] = idx

    edges_by_unit = {idx: [] for idx in large_idx}
    for line in CANDIDATES_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        a, b = r["card_a"], r["card_b"]
        ua, ub = unit_of_card.get(a), unit_of_card.get(b)
        if ua is not None and ua == ub:
            edges_by_unit[ua].append((a, b))

    return {idx: units[idx] for idx in large_idx}, edges_by_unit


def build_user_message(members, edges):
    parts = []
    for m in members:
        text = load_clean_card(IDEAS_BASE / m)
        parts.append(f"===CARD:{m}===\n{text}\n")
    parts.append("--- PAIRS TO JUDGE ---\n")
    for n, (a, b) in enumerate(edges, start=1):
        parts.append(f"===PAIR:{n}===\ncard_a: {a}\ncard_b: {b}\n")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    units, edges_by_unit = load_large_units()

    requests, manifest = [], {}
    total_chars = 0
    for idx, members in sorted(units.items()):
        edges = edges_by_unit[idx]
        missing = [m for m in members if not (IDEAS_BASE / m).exists()]
        if missing:
            sys.exit(f"Missing card(s) on disk for unit {idx}, aborting: {missing}")

        user_message = build_user_message(members, edges)
        total_chars += len(user_message)
        custom_id = f"unit_{idx}"
        requests.append({
            "custom_id": custom_id,
            "params": {
                "model": MODEL,
                "max_tokens": MAX_TOKENS,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium"},
                "system": SHAPE_C_SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": user_message}],
            },
        })
        manifest[custom_id] = {
            "unit_index": idx, "model": MODEL, "size": len(members), "members": members,
            "edges": [{"card_a": a, "card_b": b} for a, b in edges],
            "edge_count": len(edges), "max_tokens": MAX_TOKENS,
        }
        print(f"unit {idx}: {len(members)} cards, {len(edges)} own candidate edges, "
              f"user message {len(user_message):,} chars")

    total_edges = sum(len(e) for e in edges_by_unit.values())
    print(f"\nBuilt {len(requests)} requests (28 units, Opus 5.5 only)")
    print(f"Total cards across all 28 units: {sum(len(m) for m in units.values())}")
    print(f"Total candidate edges (verdicts to be produced): {total_edges}")
    print(f"Total input chars across all requests: {total_chars:,} (~{total_chars // 4:,} tokens, rough estimate)")
    print(f"Total max_tokens budget if every call used its full ceiling: {len(requests) * MAX_TOKENS:,}")

    if args.dry_run:
        print("\n[dry-run] not writing anything")
        return

    REQUESTS_PATH.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {REQUESTS_PATH}")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

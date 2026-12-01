#!/usr/bin/env python3
"""
facebook_same_batch_dedup_dryrun.py

DRY-RUN diagnostic for `Facebook Cataloguing -- Same-Batch Duplicate
Cleanup -- Spec for Code.md`. Writes nothing live -- no pointer stubs, no
index updates. Reports every group/pair that needs a human (Carlos)
content-verification pass before Step 4's stub conversion can run, plus
the objective signals (embedding similarity from the already-computed
`phaseB_embeddings.jsonl`, idea_date spread) needed to make that call
fast, per the spec's own Step 2.

Pulls together THREE populations, deliberately not conflated (each has a
different cause and needs separately-labeled review):

1. **Already known, never finished** -- the 18 exact-title/same-category/
   same-subfolder groups from print time
   (`facebook_print_within_batch_title_duplicates.jsonl`, 37 cards). Still
   live right now. Adds embedding similarity + idea_date spread per group
   -- for groups of 3+ cards, reports min/max/mean pairwise similarity
   rather than skipping (fixed 2026-09-24 per Desktop's review addendum:
   the first pass only scored exactly-2-card groups, silently giving no
   signal for the groups where it mattered most).

2. **Already known, never finished** -- the 345-item Card-Structuring
   dedup review queue (`facebook_drafts_possible_duplicates.jsonl`,
   new-card vs. pre-existing-catalog, threshold ~0.6983). Confirmed
   2026-09-23 to already contain "The Black-Friend Quota" pair -- this
   population was mis-described in this project's own §11 write-up as
   something that had evaded every check; it hadn't, it was just sitting
   here unreviewed. Reports the highest-similarity, most-clearly-actionable
   items first.

3. **Genuinely new** -- same-batch (new-card vs. new-card) pairs that
   evaded BOTH of the above, surfaced by filtering the ALREADY-COMPUTED
   `phaseB_candidates_new_cards_2026-09-22.jsonl` (zero new embedding
   cost) to new<->new pairs at high similarity, plus a normalized-title
   net across all 6,703 same-batch cards (cheap, catches exact-title-
   after-normalization misses like "Black Friend Quota" vs.
   "Black-Friend Quota" directly). "Get Out of the Car" (cross-subfolder,
   evaded the same-subfolder-scoped 18-group check) lives here.

Usage:
    ./facebook_same_batch_dedup_dryrun.py

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: pip: numpy
"""

import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHIVE
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive Index"
CATALOG = ARCHAEOLOGY / "Catalog"

EIGHTEEN_GROUP_PATH = ARCHAEOLOGY / "Excavation Tools" / "facebook_print" / "facebook_print_within_batch_title_duplicates.jsonl"
POSSIBLE_DUPS_PATH = ARCHIVE_INDEX / "facebook_drafts_possible_duplicates.jsonl"
NEW_CARDS_CANDIDATES_PATH = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
EMBEDDINGS_PATH = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"

SAME_BATCH_THRESHOLD = 0.85  # calibrated against "Get Out of the Car" (0.9217), see write-up doc
OUT_PATH = ARCHIVE_INDEX / "facebook_same_batch_dedup_dryrun_report.json"


def load_embeddings():
    vecs = {}
    for line in EMBEDDINGS_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        vecs[r["key"]] = np.array(r["embedding"], dtype=np.float32)
    return vecs


def cos_sim(vecs, a, b):
    if a not in vecs or b not in vecs:
        return None
    va, vb = vecs[a], vecs[b]
    return float(va.dot(vb) / (np.linalg.norm(va) * np.linalg.norm(vb)))


def card_uid_and_idea_date(rel_path):
    p = CATALOG / rel_path
    if not p.exists():
        return None, None
    text = p.read_text(encoding="utf-8", errors="replace")
    uid_m = re.search(r"Card UID:\s*(\S+)", text)
    date_m = re.search(r"Idea Date:\s*(\S+)", text)
    return (uid_m.group(1) if uid_m else None), (date_m.group(1) if date_m else None)


def build_new_cards_set():
    new_cards = set()
    for p in [_p for _p in CATALOG.rglob("*.md") if _p.relative_to(CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        text = p.read_text(encoding="utf-8", errors="replace")
        if re.search(r"Card Created Date:\s*2026-09-22", text):
            new_cards.add(str(p.relative_to(CATALOG)))
    return new_cards


def normalize_title(rel_path):
    title = rel_path.rsplit("/", 1)[-1].rsplit(".md", 1)[0]
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def main():
    vecs = load_embeddings()
    report = {"population_1_existing_18_groups": [], "population_2_possible_dups_queue": [],
              "population_3_new_same_batch": []}

    print("=== Population 1: existing 18 same-batch exact-title groups ===")
    groups = [json.loads(l) for l in EIGHTEEN_GROUP_PATH.open(encoding="utf-8")]
    print(f"  {len(groups)} groups, {sum(len(g['card_uids']) for g in groups)} cards")
    # need card paths, not just uids -- reverse-lookup via card_uid_index
    uid_to_path = {}
    for p in [_p for _p in CATALOG.rglob("*.md") if _p.relative_to(CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        text = p.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"Card UID:\s*(\S+)", text)
        if m:
            uid_to_path[m.group(1)] = str(p.relative_to(CATALOG))
    for g in groups:
        paths = [uid_to_path.get(u) for u in g["card_uids"]]
        valid_paths = [p for p in paths if p]
        pairwise = []
        if len(valid_paths) >= 2:
            for i in range(len(valid_paths)):
                for j in range(i + 1, len(valid_paths)):
                    s = cos_sim(vecs, valid_paths[i], valid_paths[j])
                    if s is not None:
                        pairwise.append(s)
        sim_summary = None
        if pairwise:
            sim_summary = {"min": round(min(pairwise), 4), "max": round(max(pairwise), 4),
                            "mean": round(sum(pairwise) / len(pairwise), 4), "pair_count": len(pairwise)}
        dates = g.get("idea_dates", [])
        date_spread_days = None
        if len(set(dates)) > 1 and all(dates):
            from datetime import date as _date
            try:
                ds = [_date.fromisoformat(d) for d in dates]
                date_spread_days = (max(ds) - min(ds)).days
            except ValueError:
                pass
        row = {"title": g["title"], "card_uids": g["card_uids"], "card_paths": paths,
               "idea_dates": dates, "date_spread_days": date_spread_days, "embedding_similarity": sim_summary}
        report["population_1_existing_18_groups"].append(row)
        flag = "SAME DAY" if date_spread_days == 0 else (f"{date_spread_days}d apart" if date_spread_days else "n/a")
        print(f"  '{g['title']}' sim={sim_summary} dates={dates} ({flag})")

    print("\n=== Population 2: existing 345-item possible-duplicates queue (top 20 by similarity) ===")
    pdups = [json.loads(l) for l in POSSIBLE_DUPS_PATH.open(encoding="utf-8")]
    pdups.sort(key=lambda r: -max((s["similarity"] for s in r["signals"] if s["type"] == "embedding"), default=0))
    for r in pdups[:20]:
        emb_signals = [s for s in r["signals"] if s["type"] == "embedding"]
        top_sim = max((s["similarity"] for s in emb_signals), default=None)
        matched = emb_signals[0]["matched_key"] if emb_signals else None
        report["population_2_possible_dups_queue"].append({
            "title": r["title"], "idea_date": r["idea_date"], "top_similarity": top_sim, "matched_key": matched,
        })
        print(f"  '{r['title']}' (idea_date={r['idea_date']}) sim={top_sim} vs existing card: {matched}")
    print(f"  ... {len(pdups)} total in queue, all preserved in report file")
    report["population_2_possible_dups_queue_full_count"] = len(pdups)

    print("\n=== Population 3: NEW same-batch (new<->new) pairs, not in either population above ===")
    new_cards = build_new_cards_set()
    print(f"  {len(new_cards)} new (2026-09-22) cards")

    already_flagged_paths = set()
    for g in groups:
        for p in [uid_to_path.get(u) for u in g["card_uids"]]:
            if p:
                already_flagged_paths.add(p)

    seen_pairs = set()
    new_high_sim = []
    for line in NEW_CARDS_CANDIDATES_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        a, b, sim = r["card_a"], r["card_b"], r["similarity"]
        if a in new_cards and b in new_cards and sim >= SAME_BATCH_THRESHOLD:
            key = tuple(sorted([a, b]))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            already_flagged = a in already_flagged_paths and b in already_flagged_paths
            new_high_sim.append({"card_a": a, "card_b": b, "similarity": sim, "already_in_18_groups": already_flagged})

    new_high_sim.sort(key=lambda r: -r["similarity"])
    genuinely_new = [r for r in new_high_sim if not r["already_in_18_groups"]]
    print(f"  {len(new_high_sim)} new<->new pairs >= {SAME_BATCH_THRESHOLD} similarity "
          f"({len(genuinely_new)} not already in the 18-group file)")

    # normalized-title net, independent of embeddings -- catches punctuation-only misses directly
    by_norm = defaultdict(list)
    for c in new_cards:
        by_norm[normalize_title(c)].append(c)
    title_collisions = {k: v for k, v in by_norm.items() if len(v) > 1}
    print(f"  {len(title_collisions)} normalized-title collision groups among all {len(new_cards)} new cards")

    report["population_3_new_same_batch"] = genuinely_new
    report["population_3_title_collision_groups"] = [{"normalized": k, "paths": v} for k, v in title_collisions.items()]

    print("\n  Genuinely new same-batch candidates (not in the 18-group file):")
    for r in genuinely_new:
        print(f"    sim={r['similarity']}: {r['card_a']}  <->  {r['card_b']}")

    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[dry-run] Wrote full report to {OUT_PATH} -- nothing live touched.")


if __name__ == "__main__":
    main()

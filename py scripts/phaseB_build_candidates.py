#!/usr/bin/env python3
"""
phaseB_build_candidates.py

Regenerates `phaseB_candidates.jsonl` as the single, final combination of
every population the resonance-review clustering project has now resolved,
per the "Once this comes back" handback notes in:
  Connected-Components Experiment.md
  Giant-Component Sub-Clustering Experiment.md
  Singleton Review — Three-Tier Near-Miss Handling.md

SCHEMA CHANGE: the old `phaseB_candidates.jsonl` was pair-based (card_a,
card_b, similarity, mutual_nn) at 0.55/top-15 -- built for pair-level human
spot-review. Per Excavation Part 2.md's "Mechanics: card-based/clustering,
not pair-based" decision, the review unit for Phase B's actual reasoning
pass is a whole CLUSTER per model call, not a pair. No consumer script
reads the old schema yet (checked: only the two producer scripts reference
the filename), so this rewrites the schema rather than appending to it.
The old file is preserved alongside the new one (not deleted) since it
represents real prior work product.

One JSON line per REVIEW UNIT:
  main_partition_cluster        -- 243 clusters from the 0.60/mutual-cap-8
                                    partition (re-derived here in full; the
                                    experiment's results file only stored
                                    its top 10).
  giant_subcluster_small_medium -- 91 communities from the giant-component
                                    Leiden resolution-6.0 run (2-49 cards),
                                    plus any Tier 3 soft-assigned additions.
  giant_residual_theme_batch    -- the 6 named large themes (588 cards +
                                    Tier 3 soft-assigned additions), split
                                    into fixed ~18-card batches (mechanically
                                    chunked, not graph-derived, per spec).
  tier2_secondary_cluster       -- clusters found among the near-miss
                                    singleton population (0.50 floor).
                                    FIXED 2026-09-05: this pass originally
                                    reproduced the giant-component problem
                                    one level down -- 1 of its 40 clusters
                                    was 1,524 cards (94% of Tier 2's
                                    clustered population), unreviewable in
                                    one model call. Replaced with 88 Leiden
                                    sub-clusters (sizes 5-38, see
                                    phaseB_tier2_blob_subclustering.py) --
                                    127 clusters total now, all reviewable.
  tier3_micro_cluster           -- 21 mutual-pair micro-clusters accepted
                                    from the giant-component's loose ends.
  isolate                       -- every card left with no cluster: Tier 1
                                    true isolates (218), Tier 2 cards still
                                    zero-edge within their own population
                                    (232), and Tier 3 individual-review
                                    cards whose strongest edge was one-
                                    directional, not mutual (103). Reviewed
                                    with no forced candidate list; Tier 3
                                    isolates carry their strongest-edge
                                    pointer as a non-binding context hint.

Every card in the 4,679-card archive appears in exactly one review unit.
Pure graph math / file combination -- no model calls, no new embeddings.

Usage:
    python3 phaseB_build_candidates.py
    python3 phaseB_build_candidates.py --dry-run

Project: Personal Archaeology — resonance (Phase B)
Status: blocked (reads Sept 4 experiment artifacts with stale paths; hand-tuned for the old card population; cannot run on the current catalog)
Needs: pip: numpy
"""

import argparse
import datetime as dt
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402
from phaseB_connected_components_experiment import UnionFind, apply_hub_cap  # noqa: E402

BASE = paths.ARCHIVE_INDEX
EMBEDDINGS_PATH = BASE / "phaseB_embeddings.jsonl"
EDGES_PATH = BASE / "phaseB_edges_full.jsonl"
PARENT_RESULTS_PATH = BASE / "connected_components_experiment_results.json"
FULL_COMMUNITIES_PATH = BASE / "giant_component_communities_full.json"
TIER_RESULTS_PATH = BASE / "singleton_tier_handling_results.json"
TIER2_BLOB_RESULTS_PATH = BASE / "tier2_blob_subclustering_results.json"
CANDIDATES_OUT_PATH = BASE / "phaseB_candidates.jsonl"
OLD_CANDIDATES_BACKUP_PATH = BASE / "phaseB_candidates_pairs_v1_deprecated.jsonl"

MAIN_THRESHOLD = 0.60
HUB_CAP = 8
HUB_CAP_MODE = "mutual"
THEME_BATCH_TARGET = 18
TIER2_BLOB_SIZE = 1524       # the giant sub-blob Tier 2's own 0.50-floor pass produced
TIER2_BLOB_RESOLUTION = "6"  # adopted resolution -- 88 communities, sizes 5-38, no residual

THEME_LABELS = {
    0: "singing/chorus as grief ritual",
    1: "pet loss / caregiving loss",
    2: "late ADHD diagnosis and grieving who I could have been",
    3: "bear-culture identity",
    4: "profile / self-presentation identity",
    5: "family-without-family holidays",
}


# --------------------------------------------------------------------------
# Reproduce the 0.60/mutual-cap-8 full-archive partition, in full this time
# (the experiment's results file only stored the top-10 clusters).
# --------------------------------------------------------------------------
def load_universe():
    keys = []
    with EMBEDDINGS_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                keys.append(json.loads(line)["key"])
    return keys


def load_edges(index):
    ei, ej, es = [], [], []
    with EDGES_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            ei.append(index[r["card_a"]])
            ej.append(index[r["card_b"]])
            es.append(r["similarity"])
    return (np.asarray(ei, dtype=np.int64), np.asarray(ej, dtype=np.int64), np.asarray(es, dtype=np.float64))


def reproduce_main_partition(keys, ei, ej, es, n):
    sel = es >= MAIN_THRESHOLD
    tei, tej, tes = ei[sel], ej[sel], es[sel]
    tei, tej, tes = apply_hub_cap(tei, tej, tes, HUB_CAP, HUB_CAP_MODE)

    uf = UnionFind(n)
    for a, b in zip(tei.tolist(), tej.tolist()):
        uf.union(a, b)

    comps = defaultdict(list)
    for node in range(n):
        comps[uf.find(node)].append(node)
    clusters = sorted(comps.values(), key=len, reverse=True)

    giant = clusters[0]
    non_giant_non_singleton = [c for c in clusters if 2 <= len(c) < len(giant)]
    singletons = [c[0] for c in clusters if len(c) == 1]

    return {
        "giant_keys": {keys[i] for i in giant},
        "main_clusters": [sorted(keys[i] for i in c) for c in non_giant_non_singleton],
        "singleton_keys": {keys[i] for i in singletons},
        "total_components": len(clusters),
    }


# --------------------------------------------------------------------------
# Even, deterministic fixed-size batching (mechanical, not graph-derived)
# --------------------------------------------------------------------------
def chunk_evenly(members, target_size=THEME_BATCH_TARGET):
    members = sorted(members)
    n = len(members)
    num_batches = max(1, math.ceil(n / target_size))
    base, remainder = divmod(n, num_batches)
    batches, idx = [], 0
    for i in range(num_batches):
        size = base + (1 if i < remainder else 0)
        batches.append(members[idx:idx + size])
        idx += size
    return batches


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and print, write no files")
    args = parser.parse_args()

    for p in (EMBEDDINGS_PATH, EDGES_PATH, PARENT_RESULTS_PATH, FULL_COMMUNITIES_PATH,
              TIER_RESULTS_PATH, TIER2_BLOB_RESULTS_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    t0 = time.time()

    print(f"Loading full-archive universe from {EMBEDDINGS_PATH.name} ...")
    keys = load_universe()
    n = len(keys)
    index = {k: i for i, k in enumerate(keys)}
    print(f"  {n:,} cards")

    print(f"\nReproducing 0.60/mutual-cap-{HUB_CAP} partition in full (not just top-10) ...")
    ei, ej, es = load_edges(index)
    main_partition = reproduce_main_partition(keys, ei, ej, es, n)

    with PARENT_RESULTS_PATH.open(encoding="utf-8") as f:
        parent_results = json.load(f)
    stored_giant = set(parent_results["hub_capped"]["mutual"]["0.60"]["top_10_clusters"][0]["members"])
    if main_partition["giant_keys"] != stored_giant:
        raise SystemExit("Reproduced giant component does not match the stored 1,981-card list -- stop.")
    print(f"  MATCH -- giant component reproduction confirmed (again) byte-identical.")
    print(f"  {len(main_partition['main_clusters'])} main-partition clusters "
          f"({sum(len(c) for c in main_partition['main_clusters'])} cards)")
    print(f"  {len(main_partition['singleton_keys'])} singletons")

    print(f"\nLoading giant-component full community mapping from {FULL_COMMUNITIES_PATH.name} ...")
    with FULL_COMMUNITIES_PATH.open(encoding="utf-8") as f:
        full_communities = json.load(f)
    residual_themes = {t["community_id"]: list(t["members"]) for t in full_communities["residual_themes"]}
    small_medium = {c["community_id"]: list(c["members"]) for c in full_communities["small_medium_communities"]}
    print(f"  {len(residual_themes)} residual themes, {len(small_medium)} small/medium communities")

    print(f"\nLoading singleton-tier results from {TIER_RESULTS_PATH.name} ...")
    with TIER_RESULTS_PATH.open(encoding="utf-8") as f:
        tiers = json.load(f)

    tier1_isolates = tiers["tier1_true_isolates"]
    tier2_clusters = tiers["tier2"]["distribution"]["all_non_singleton_clusters"]
    tier2_zero_edge = tiers["tier2"]["distribution"]["remaining_zero_edge_singletons"]
    tier3_soft_assignments = tiers["tier3"]["soft_assignments"]
    tier3_micro_clusters = tiers["tier3"]["micro_clusters"]
    tier3_individual_review = tiers["tier3"]["individual_review"]
    print(f"  Tier 1 isolates: {len(tier1_isolates)}")
    print(f"  Tier 2: {len(tier2_clusters)} clusters, {len(tier2_zero_edge)} zero-edge")
    print(f"  Tier 3: {len(tier3_soft_assignments)} soft-assigned, "
          f"{len(tier3_micro_clusters)} micro-clusters, {len(tier3_individual_review)} individual-review")

    # ---- fix: Tier 2's own 0.50-floor pass reproduced the giant-component --
    # problem one level down (a 1,524-card blob, 94% of its clustered
    # population). Same fix as the original: Leiden sub-clustering, found via
    # phaseB_tier2_blob_subclustering.py. Substitute the blob's one review
    # unit with its 88-community split at the adopted resolution.
    blob_entry = next((c for c in tier2_clusters if c["size"] == TIER2_BLOB_SIZE), None)
    if blob_entry is None:
        raise SystemExit(f"Expected a {TIER2_BLOB_SIZE}-card Tier 2 blob to fix -- not found. "
                          f"Has singleton_tier_handling_results.json changed? Sizes present: "
                          f"{sorted((c['size'] for c in tier2_clusters), reverse=True)}")
    with TIER2_BLOB_RESULTS_PATH.open(encoding="utf-8") as f:
        blob_fix = json.load(f)
    blob_communities = blob_fix["distributions"][TIER2_BLOB_RESOLUTION]["communities"]
    blob_cards_check = sum(c["size"] for c in blob_communities)
    if blob_cards_check != TIER2_BLOB_SIZE:
        raise SystemExit(f"Tier 2 blob fix card count mismatch: sub-clustering covers "
                          f"{blob_cards_check} cards, blob was {TIER2_BLOB_SIZE} -- stop.")
    tier2_clusters = [c for c in tier2_clusters if c["size"] != TIER2_BLOB_SIZE] + blob_communities
    print(f"\nFixed Tier 2 blob: replaced 1 unreviewable {TIER2_BLOB_SIZE}-card cluster with "
          f"{len(blob_communities)} sub-clusters (sizes {min(c['size'] for c in blob_communities)}-"
          f"{max(c['size'] for c in blob_communities)}) from resolution {TIER2_BLOB_RESOLUTION} "
          f"Leiden sub-clustering -- Tier 2 now has {len(tier2_clusters)} clusters total.")

    # ---- merge Tier 3 soft-assignments into their target communities -------
    added_to_residual, added_to_small_medium = 0, 0
    for a in tier3_soft_assignments:
        if a["assigned_community_type"] == "residual_theme":
            residual_themes[a["assigned_community_id"]].append(a["card"])
            added_to_residual += 1
        else:
            small_medium[a["assigned_community_id"]].append(a["card"])
            added_to_small_medium += 1
    print(f"\nMerged Tier 3 soft-assignments: +{added_to_residual} into residual themes, "
          f"+{added_to_small_medium} into small/medium communities")

    # ---- assemble review units ---------------------------------------------
    units = []

    for i, members in enumerate(sorted(main_partition["main_clusters"], key=len, reverse=True)):
        units.append({
            "unit_id": f"main_partition_cluster_{i:04d}",
            "unit_type": "main_partition_cluster",
            "size": len(members),
            "members": members,
        })

    for comm_id, members in sorted(small_medium.items(), key=lambda kv: -len(kv[1])):
        units.append({
            "unit_id": f"giant_subcluster_small_medium_{comm_id:03d}",
            "unit_type": "giant_subcluster_small_medium",
            "size": len(members),
            "members": sorted(members),
        })

    for comm_id, members in residual_themes.items():
        label = THEME_LABELS[comm_id]
        batches = chunk_evenly(members)
        for b_idx, batch in enumerate(batches):
            units.append({
                "unit_id": f"giant_residual_theme_{comm_id}_batch_{b_idx:02d}",
                "unit_type": "giant_residual_theme_batch",
                "size": len(batch),
                "members": batch,
                "theme_id": comm_id,
                "theme_label": label,
                "batch_index": b_idx,
                "batch_count": len(batches),
                "theme_total_size": len(members),
            })

    blob_community_ids = {id(c) for c in blob_communities}
    for i, entry in enumerate(sorted(tier2_clusters, key=lambda c: -c["size"])):
        units.append({
            "unit_id": f"tier2_secondary_cluster_{i:03d}",
            "unit_type": "tier2_secondary_cluster",
            "size": entry["size"],
            "members": entry["members"],
            "source": "blob_leiden_subcluster" if id(entry) in blob_community_ids else "connected_components",
        })

    for i, mc in enumerate(tier3_micro_clusters):
        units.append({
            "unit_id": f"tier3_micro_cluster_{i:03d}",
            "unit_type": "tier3_micro_cluster",
            "size": 2,
            "members": mc["members"],
            "similarity": mc["similarity"],
        })

    for i, card in enumerate(sorted(tier1_isolates)):
        units.append({
            "unit_id": f"isolate_tier1_{i:04d}",
            "unit_type": "isolate",
            "size": 1,
            "members": [card],
            "isolate_source": "tier1_true_isolate",
        })

    for i, card in enumerate(sorted(tier2_zero_edge)):
        units.append({
            "unit_id": f"isolate_tier2_{i:04d}",
            "unit_type": "isolate",
            "size": 1,
            "members": [card],
            "isolate_source": "tier2_zero_edge_within_near_miss_population",
        })

    for i, entry in enumerate(sorted(tier3_individual_review, key=lambda e: e["card"])):
        card = entry["card"]
        units.append({
            "unit_id": f"isolate_tier3_{i:04d}",
            "unit_type": "isolate",
            "size": 1,
            "members": [card],
            "isolate_source": "tier3_one_directional_not_mutual",
            "context_hint": {
                "strongest_edge_target": entry["strongest_edge_target"],
                "similarity": entry["similarity"],
            },
        })

    # ---- reconciliation ----------------------------------------------------
    all_cards = []
    for u in units:
        all_cards.extend(u["members"])
    unique_cards = set(all_cards)

    print(f"\n{'=' * 70}")
    print(f"Review units: {len(units):,}")
    print(f"Cards covered: {len(all_cards):,} total appearances, {len(unique_cards):,} unique")
    print(f"Archive population: {n:,}")

    if len(all_cards) != len(unique_cards):
        raise SystemExit(f"A card appears in more than one review unit "
                          f"({len(all_cards) - len(unique_cards)} duplicate appearances) -- stop.")
    if unique_cards != set(keys):
        missing = set(keys) - unique_cards
        extra = unique_cards - set(keys)
        raise SystemExit(f"Coverage mismatch: {len(missing)} archive cards missing from any review unit, "
                          f"{len(extra)} unit cards not in the archive universe -- stop.")
    print("MATCH -- every archive card appears in exactly one review unit, no duplicates, no gaps.")

    runtime = time.time() - t0

    unit_type_counts = defaultdict(int)
    for u in units:
        unit_type_counts[u["unit_type"]] += 1

    if args.dry_run:
        print(f"\n[dry-run] would write {len(units):,} review units to {CANDIDATES_OUT_PATH.name}")
        print(f"[dry-run] would back up the old pair-based file to {OLD_CANDIDATES_BACKUP_PATH.name}")
    else:
        if CANDIDATES_OUT_PATH.exists() and not OLD_CANDIDATES_BACKUP_PATH.exists():
            CANDIDATES_OUT_PATH.rename(OLD_CANDIDATES_BACKUP_PATH)
            print(f"\nBacked up old pair-based file to {OLD_CANDIDATES_BACKUP_PATH}")

        with CANDIDATES_OUT_PATH.open("w", encoding="utf-8") as f:
            for u in units:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
        print(f"Wrote {len(units):,} review units to {CANDIDATES_OUT_PATH}")

    print(f"\nUnit-type breakdown: {dict(unit_type_counts)}")
    print(f"Runtime: {runtime:.1f}s")
    print("No model calls, no new embeddings -- pure combination of already-resolved populations, per spec.")


if __name__ == "__main__":
    main()

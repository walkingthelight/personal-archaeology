#!/usr/bin/env python3
"""
phaseB_singleton_tier_handling.py

Implements the spec in:
  _Personal Archaeology/Briefs and Documentation/Singleton Review — Three-Tier Near-Miss Handling.md

Connected-Components Experiment.md (0.60/mutual-cap-8) and Giant-Component
Sub-Clustering Experiment.md (resolution-6.0 Leiden) together leave 2,339
cards with no confirmed cluster: 2,065 singletons from the main partition,
plus 274 cards Leiden peeled off the giant component without assigning to
any of its 97 named communities. This splits those 2,339 by *why* each card
has no cluster, using signal the pipeline already computed -- no new
embeddings, no new model calls, no folder lookup (folder categorization was
explicitly considered and rejected in the spec as a resonance signal).

Three tiers:
  Tier 1 -- True isolates (~218): zero edge to anything in the archive even
      at the loosest floor tested (0.50). Derived directly: any card with no
      incident edge in phaseB_edges_full.jsonl (which is the exact, uncapped
      >=0.50 edge list over the full archive).
  Tier 2 -- Near-miss singletons (~1,847): singleton at 0.60/mutual-cap-8 but
      not a true isolate -- i.e. has a real edge in the 0.50-0.59 band.
      Derived by reproducing the 0.60/mutual-cap-8 full-archive partition
      (reusing UnionFind + apply_hub_cap from
      phaseB_connected_components_experiment.py -- same tested logic, not a
      reimplementation) to get the exact singleton set, then subtracting
      Tier 1. Handling: connected-components at the 0.50 floor, restricted
      to edges *among Tier 2 cards only*.
  Tier 3 -- Loose giant-component members (274): already has a confirmed
      >=0.60 edge (that's how it entered the giant component) but Leiden's
      resolution-6.0 partition (see phaseB_giant_component_full_communities.py)
      didn't place it in any of the 97 named communities. Handling:
      soft-assign to whichever community holds its single strongest induced
      -giant-component edge (>=0.50). If that strongest edge points to
      another Tier 3 card instead, Desktop decided 2026-09-04: accept it as
      its own 2-card micro-cluster only when the relationship is genuinely
      MUTUAL (both cards' strongest edge points to each other) -- real,
      symmetric structure. A one-directional case (A's strongest edge points
      to B, but B's own strongest edge points elsewhere) is NOT forced into
      a cluster; it falls back to individual review.

Pure graph math -- no model calls, no content reads beyond title/archive-key.
Does not touch the 243 + 91 already-finalized clusters or the 6 named large
themes.

Usage:
    python3 phaseB_singleton_tier_handling.py
    python3 phaseB_singleton_tier_handling.py --dry-run

Project: Personal Archaeology — resonance experiments
Status: done (finished experiment)
Needs: pip: numpy
"""

import argparse
import datetime as dt
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from phaseB_connected_components_experiment import UnionFind, apply_hub_cap  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE_INDEX
EMBEDDINGS_PATH = BASE / "phaseB_embeddings.jsonl"
EDGES_PATH = BASE / "phaseB_edges_full.jsonl"
PARENT_RESULTS_PATH = BASE / "connected_components_experiment_results.json"
FULL_COMMUNITIES_PATH = BASE / "giant_component_communities_full.json"
RESULTS_OUT_PATH = BASE / "singleton_tier_handling_results.json"

MAIN_THRESHOLD = 0.60
HUB_CAP = 8
HUB_CAP_MODE = "mutual"
TIER1_EXPECTED = 218
HISTOGRAM_BUCKETS = ("2", "3", "4", "5-9", "10-19", "20+")


# --------------------------------------------------------------------------
# Load full-archive universe + edges
# --------------------------------------------------------------------------
def load_universe():
    keys = []
    with EMBEDDINGS_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            keys.append(json.loads(line)["key"])
    return keys


def load_edges(index):
    """Load phaseB_edges_full.jsonl into (ei, ej, es) index arrays, using the
    given key->index mapping for the full archive universe."""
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
    return (
        np.asarray(ei, dtype=np.int64),
        np.asarray(ej, dtype=np.int64),
        np.asarray(es, dtype=np.float64),
    )


def bucket(size):
    if size == 2:
        return "2"
    if size == 3:
        return "3"
    if size == 4:
        return "4"
    if size <= 9:
        return "5-9"
    if size <= 19:
        return "10-19"
    return "20+"


# --------------------------------------------------------------------------
# Tier 1 -- true isolates
# --------------------------------------------------------------------------
def derive_tier1(keys, ei, ej, n):
    degree = np.zeros(n, dtype=np.int64)
    np.add.at(degree, ei, 1)
    np.add.at(degree, ej, 1)
    tier1_idx = np.where(degree == 0)[0]
    return {keys[i] for i in tier1_idx}


# --------------------------------------------------------------------------
# Tier 2 -- near-miss singletons (reproduce the 0.60/mutual-8 partition)
# --------------------------------------------------------------------------
def derive_singleton_2065(keys, ei, ej, es, n):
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

    singleton_keys = {keys[c[0]] for c in clusters if len(c) == 1}
    giant = max(clusters, key=len)
    giant_keys = {keys[i] for i in giant}
    return singleton_keys, giant_keys, len(clusters)


def cluster_population_keys(cards, key_ei, key_ej, key_es):
    """Connected-components at the 0.50 floor over an edge list already given
    as (key_a, key_b, similarity) triples, restricted to `cards`."""
    members = sorted(cards)
    index = {k: i for i, k in enumerate(members)}
    member_set = set(members)
    n = len(members)

    uf = UnionFind(n)
    edge_count = 0
    for a, b in zip(key_ei, key_ej):
        if a in member_set and b in member_set:
            uf.union(index[a], index[b])
            edge_count += 1

    comps = defaultdict(list)
    for node in range(n):
        comps[uf.find(node)].append(node)
    clusters = sorted(comps.values(), key=len, reverse=True)

    sizes = [len(c) for c in clusters]
    singleton_count = sum(1 for s in sizes if s == 1)
    multi = sorted((s for s in sizes if s >= 2), reverse=True)
    hist = {b: 0 for b in HISTOGRAM_BUCKETS}
    for s in multi:
        hist[bucket(s)] += 1

    non_singleton_clusters = [
        {"size": len(c), "members": sorted(members[i] for i in c)}
        for c in clusters if len(c) >= 2
    ]
    remaining_singletons = sorted(members[c[0]] for c in clusters if len(c) == 1)

    return {
        "population_size": n,
        "edges_used": edge_count,
        "total_components": len(clusters),
        "singleton_count": singleton_count,
        "non_singleton_cluster_count": len(multi),
        "cards_in_non_singleton_clusters": int(sum(multi)),
        "histogram": hist,
        "top_10_preview": sorted(non_singleton_clusters, key=lambda c: c["size"], reverse=True)[:10],
        "all_non_singleton_clusters": sorted(non_singleton_clusters, key=lambda c: c["size"], reverse=True),
        "remaining_zero_edge_singletons": remaining_singletons,
    }


# --------------------------------------------------------------------------
# Tier 3 -- loose giant-component members, soft-assigned
# --------------------------------------------------------------------------
def load_full_communities():
    with FULL_COMMUNITIES_PATH.open(encoding="utf-8") as f:
        data = json.load(f)

    card_to_community = {}
    for entry in data["residual_themes"]:
        for card in entry["members"]:
            card_to_community[card] = ("residual_theme", entry["community_id"], entry["size"])
    for entry in data["small_medium_communities"]:
        for card in entry["members"]:
            card_to_community[card] = ("small_medium", entry["community_id"], entry["size"])

    tier3_cards = set(data["singletons"])
    return card_to_community, tier3_cards


def derive_tier3_assignments(tier3_cards, card_to_community, giant_component_keys, key_ei, key_ej, key_es):
    """Returns (assignments, micro_clusters, individual_review, no_edge).

    Desktop decision 2026-09-04: of the Tier 3 cards whose strongest edge
    points to another Tier 3 card rather than a named community, the ones
    that form a genuine MUTUAL top-edge pair (A's strongest edge is B, and
    B's strongest edge is A back) are accepted as their own 2-card micro-
    clusters -- real, symmetric structure, same standing as any other
    resonance-review cluster. The rest (one-directional: A's strongest edge
    points to B, but B's own strongest edge points elsewhere) are NOT forced
    into a cluster -- they fall back to individual review, carrying their
    strongest-edge pointer as context only, not a forced grouping.
    """
    # Build per-card incident-edge lists restricted to the giant-component induced subgraph.
    incident = defaultdict(list)  # card -> [(similarity, other_card), ...]
    giant_set = set(giant_component_keys)
    for a, b, s in zip(key_ei, key_ej, key_es):
        if a in giant_set and b in giant_set:
            incident[a].append((s, b))
            incident[b].append((s, a))

    best = {}  # card -> (best_sim, best_target), tier3 cards only
    no_edge = []
    for card in sorted(tier3_cards):
        edges = incident.get(card, [])
        if not edges:
            no_edge.append(card)
            continue
        edges.sort(reverse=True)
        best[card] = edges[0]

    assignments = []
    micro_clusters = []
    individual_review = []
    seen_in_pair = set()

    for card in sorted(best):
        if card in seen_in_pair:
            continue
        best_sim, best_target = best[card]

        if best_target not in tier3_cards:
            comm_type, comm_id, comm_size = card_to_community[best_target]
            assignments.append({
                "card": card,
                "assigned_community_type": comm_type,
                "assigned_community_id": comm_id,
                "assigned_community_size": comm_size,
                "strongest_edge_target": best_target,
                "similarity": round(best_sim, 6),
            })
            continue

        # best_target is also a Tier 3 card -- mutual iff its own best points back.
        target_best = best.get(best_target)
        if target_best is not None and target_best[1] == card:
            avg_sim = (best_sim + target_best[0]) / 2
            micro_clusters.append({
                "members": sorted([card, best_target]),
                "similarity": round(avg_sim, 6),
            })
            seen_in_pair.add(card)
            seen_in_pair.add(best_target)
        else:
            individual_review.append({
                "card": card,
                "strongest_edge_target": best_target,
                "similarity": round(best_sim, 6),
                "note": "strongest edge points to another Tier 3 card, but not mutually -- "
                        "a one-directional chain, not a real pair; not forced into a cluster.",
            })

    return assignments, micro_clusters, individual_review, no_edge


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and print, write no files")
    args = parser.parse_args()

    for p in (EMBEDDINGS_PATH, EDGES_PATH, PARENT_RESULTS_PATH, FULL_COMMUNITIES_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    t0 = time.time()

    print(f"Loading full-archive universe from {EMBEDDINGS_PATH.name} ...")
    keys = load_universe()
    n = len(keys)
    index = {k: i for i, k in enumerate(keys)}
    print(f"  {n:,} cards")

    print(f"\nLoading edges from {EDGES_PATH.name} ...")
    ei, ej, es = load_edges(index)
    print(f"  {len(ei):,} edges")
    key_ei = [keys[i] for i in ei]
    key_ej = [keys[j] for j in ej]

    # ---- Tier 1 ----------------------------------------------------------
    print("\n--- Tier 1: true isolates (zero edge >= 0.50) ---")
    tier1 = derive_tier1(keys, ei, ej, n)
    print(f"  {len(tier1):,} cards (expected {TIER1_EXPECTED})")
    if len(tier1) != TIER1_EXPECTED:
        print(f"  NOTE: count differs from the parent experiment's recorded "
              f"uncapped-0.50 singleton count ({TIER1_EXPECTED}) -- population "
              f"may have shifted since that run; proceeding with the freshly "
              f"derived set as authoritative.")

    # ---- Tier 2 (+ giant-component cross-check) ---------------------------
    print(f"\n--- Reproducing 0.60/mutual-cap-{HUB_CAP} full-archive partition "
          "(for Tier 2's singleton set + a giant-component sanity check) ---")
    singleton_2065, giant_keys, total_components = derive_singleton_2065(keys, ei, ej, es, n)
    print(f"  singleton components: {len(singleton_2065):,}")
    print(f"  giant component size: {len(giant_keys):,}")
    print(f"  total components: {total_components:,}")

    with PARENT_RESULTS_PATH.open(encoding="utf-8") as f:
        parent_results = json.load(f)
    stored_giant = set(parent_results["hub_capped"]["mutual"]["0.60"]["top_10_clusters"][0]["members"])
    if giant_keys != stored_giant:
        print(f"  WARNING: reproduced giant-component membership does NOT match "
              f"the stored 1,981-card list used by the sub-clustering experiment "
              f"({len(giant_keys)} vs {len(stored_giant)} cards, "
              f"{len(giant_keys ^ stored_giant)} differing).")
    else:
        print("  MATCH -- reproduced giant component is identical to the stored "
              "1,981-card list. Reproduction of the 0.60/mutual-8 partition is trustworthy.")

    tier2 = singleton_2065 - tier1
    print(f"\n--- Tier 2: near-miss singletons (0.60/mutual-8 singleton minus Tier 1) ---")
    print(f"  {len(tier2):,} cards")

    print(f"  Running connected-components at 0.50 among Tier 2 cards only ...")
    tier2_dist = cluster_population_keys(tier2, key_ei, key_ej, es.tolist())
    print(f"    total components: {tier2_dist['total_components']:,}")
    print(f"    singleton (still zero-edge within Tier 2): {tier2_dist['singleton_count']:,}")
    print(f"    non-singleton clusters: {tier2_dist['non_singleton_cluster_count']:,} "
          f"({tier2_dist['cards_in_non_singleton_clusters']:,} cards)")
    print("    histogram: " + "  ".join(f"{k}:{tier2_dist['histogram'][k]}" for k in HISTOGRAM_BUCKETS))

    # ---- Tier 3 -------------------------------------------------------------
    print(f"\n--- Tier 3: loose giant-component members (soft-assignment) ---")
    card_to_community, tier3_cards = load_full_communities()
    print(f"  {len(tier3_cards):,} cards to assign")
    tier3_assignments, tier3_micro_clusters, tier3_individual_review, tier3_no_edge = derive_tier3_assignments(
        tier3_cards, card_to_community, giant_keys, key_ei, key_ej, es.tolist()
    )
    print(f"  soft-assigned to a named community: {len(tier3_assignments):,}")
    print(f"  accepted as mutual-pair micro-clusters: {len(tier3_micro_clusters):,} pairs "
          f"({2 * len(tier3_micro_clusters):,} cards)")
    print(f"  individual review (one-directional, not forced into a cluster): {len(tier3_individual_review):,}")
    if tier3_no_edge:
        print(f"  WARNING: {len(tier3_no_edge)} Tier 3 card(s) had no edge at all "
              f"within the induced giant-component subgraph -- unexpected.")

    runtime = time.time() - t0

    final_tally = {
        "tier1_true_isolates": len(tier1),
        "tier2_near_miss_total": len(tier2),
        "tier2_resolved_into_clusters": tier2_dist["cards_in_non_singleton_clusters"],
        "tier2_still_zero_edge_within_tier2": tier2_dist["singleton_count"],
        "tier3_total": len(tier3_cards),
        "tier3_soft_assigned": len(tier3_assignments),
        "tier3_micro_cluster_pairs": len(tier3_micro_clusters),
        "tier3_micro_cluster_cards": 2 * len(tier3_micro_clusters),
        "tier3_individual_review": len(tier3_individual_review),
        "tier3_no_edge": len(tier3_no_edge),
        "grand_total": (
            len(tier1) + len(tier2) + len(tier3_cards)
        ),
    }
    print(f"\nFinal tally: {json.dumps(final_tally, indent=2)}")

    results = {
        "meta": {
            "script": "phaseB_singleton_tier_handling.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Singleton Review — Three-Tier Near-Miss Handling.md",
            "input_embeddings": str(EMBEDDINGS_PATH),
            "input_edges": str(EDGES_PATH),
            "input_parent_results": str(PARENT_RESULTS_PATH),
            "input_full_communities": str(FULL_COMMUNITIES_PATH),
            "archive_population": n,
            "main_threshold": MAIN_THRESHOLD,
            "hub_cap": HUB_CAP,
            "hub_cap_mode": HUB_CAP_MODE,
            "giant_component_reproduction_match": giant_keys == stored_giant,
            "final_tally": final_tally,
            "runtime_seconds": round(runtime, 1),
        },
        "tier1_true_isolates": sorted(tier1),
        "tier2": {
            "cards": sorted(tier2),
            "distribution": tier2_dist,
        },
        "tier3": {
            "soft_assignments": tier3_assignments,
            "micro_clusters": tier3_micro_clusters,
            "individual_review": tier3_individual_review,
            "no_edge_found": tier3_no_edge,
        },
    }

    if args.dry_run:
        print(f"\n[dry-run] would write results to {RESULTS_OUT_PATH.name}")
    else:
        with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\nWrote {RESULTS_OUT_PATH}")

    print(f"\n{'=' * 70}")
    print(f"Total runtime: {runtime:.1f}s")
    print("No model calls, no new embeddings, no folder lookups -- pure graph math, per spec.")


if __name__ == "__main__":
    main()

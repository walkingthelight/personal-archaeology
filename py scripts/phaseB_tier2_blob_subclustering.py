#!/usr/bin/env python3
"""
phaseB_tier2_blob_subclustering.py

Fixes a real defect found while estimating production cost from the
regenerated phaseB_candidates.jsonl: Tier 2's own connected-components pass
(Singleton Review — Three-Tier Near-Miss Handling.md) produced 40 "secondary
clusters," but one of them is 1,524 cards -- 94% of Tier 2's clustered
population. This is the exact same giant-component failure mode the whole
project already fought once (transitive chaining in a dense 0.50-0.59
similarity band -- Tier 2 is defined as exactly that band), just re-emerging
one level down. Nobody checked whether Tier 2's own pass could reproduce it.
It did, and a 1,524-card single review unit is not reviewable in one model
call (~1.57M input tokens) -- it breaks the one-cluster-per-call design.

Same fix as the original giant component: Leiden community detection
(RBConfigurationVertexPartition) on the blob's induced subgraph, real
similarity weights, swept across several resolutions. Same script shape as
phaseB_giant_component_subclustering.py, scoped to this smaller population.

Usage:
    python3 phaseB_tier2_blob_subclustering.py --dry-run
    python3 phaseB_tier2_blob_subclustering.py

Project: Personal Archaeology — resonance experiments
Status: done (finished experiment)
Needs: pip: igraph, leidenalg, numpy
"""

import argparse
import datetime as dt
import json
import time
from collections import defaultdict
from pathlib import Path

import igraph as ig
import leidenalg as la
import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE_INDEX
EDGES_PATH = BASE / "phaseB_edges_full.jsonl"
TIER_RESULTS_PATH = BASE / "singleton_tier_handling_results.json"
RESULTS_OUT_PATH = BASE / "tier2_blob_subclustering_results.json"

BLOB_SIZE_EXPECTED = 1524
RESOLUTIONS = (0.5, 1.0, 2.0, 3.0, 4.0, 6.0)
HISTOGRAM_BUCKETS = ("1", "2", "3", "4", "5-9", "10-19", "20-49", "50+")


def load_blob_membership():
    with TIER_RESULTS_PATH.open(encoding="utf-8") as f:
        tiers = json.load(f)
    clusters = tiers["tier2"]["distribution"]["all_non_singleton_clusters"]
    blob = next((c for c in clusters if c["size"] == BLOB_SIZE_EXPECTED), None)
    if blob is None:
        raise SystemExit(f"Expected a {BLOB_SIZE_EXPECTED}-card Tier 2 cluster, not found -- "
                          f"has the underlying data changed? Sizes present: "
                          f"{sorted((c['size'] for c in clusters), reverse=True)}")
    return blob["members"]


def build_induced_subgraph(members):
    member_set = set(members)
    index = {key: i for i, key in enumerate(members)}
    edges, weights = [], []
    with EDGES_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            a, b = r["card_a"], r["card_b"]
            if a in member_set and b in member_set:
                edges.append((index[a], index[b]))
                weights.append(r["similarity"])
    g = ig.Graph(n=len(members), edges=edges)
    g.vs["key"] = members
    g.es["weight"] = weights
    return g


def bucket(size):
    if size == 1:
        return "1"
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
    if size <= 49:
        return "20-49"
    return "50+"


def analyze(g, resolution):
    partition = la.find_partition(
        g, la.RBConfigurationVertexPartition,
        weights="weight", resolution_parameter=resolution, seed=42,
    )
    communities = defaultdict(list)
    for node_idx, comm_id in enumerate(partition.membership):
        communities[comm_id].append(g.vs[node_idx]["key"])
    clusters = sorted(communities.values(), key=len, reverse=True)

    sizes = [len(c) for c in clusters]
    singleton_count = sum(1 for s in sizes if s == 1)
    multi = sorted((s for s in sizes if s >= 2), reverse=True)
    hist = {b: 0 for b in HISTOGRAM_BUCKETS}
    for s in sizes:
        hist[bucket(s)] += 1

    return {
        "resolution": resolution,
        "total_communities": len(clusters),
        "singleton_communities": singleton_count,
        "non_singleton_communities": len(multi),
        "cards_in_non_singleton_communities": int(sum(multi)),
        "non_singleton_size_min": (min(multi) if multi else None),
        "non_singleton_size_median": (float(np.median(multi)) if multi else None),
        "non_singleton_size_max": (max(multi) if multi else None),
        "histogram": hist,
        "modularity": partition.modularity,
        "clusters": clusters,  # full membership, all communities (blob is small enough)
    }


def print_dist(d):
    print(f"\n--- resolution {d['resolution']} ---")
    print(f"  modularity ................ {d['modularity']:.4f}")
    print(f"  total communities .......... {d['total_communities']:,}")
    print(f"  singleton communities ...... {d['singleton_communities']:,}")
    print(f"  non-singleton communities .. {d['non_singleton_communities']:,}")
    print(f"  size min/med/max ........... "
          f"{d['non_singleton_size_min']} / {d['non_singleton_size_median']} / {d['non_singleton_size_max']}")
    print(f"  histogram .................. "
          + "  ".join(f"{k}:{d['histogram'][k]}" for k in HISTOGRAM_BUCKETS))
    top5 = sorted(d["clusters"], key=len, reverse=True)[:5]
    print(f"  largest 5 communities: " + ", ".join(f"{len(c)}" for c in top5))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and print, write no files")
    args = parser.parse_args()

    t0 = time.time()

    print(f"Loading Tier 2 blob membership from {TIER_RESULTS_PATH.name} ...")
    members = load_blob_membership()
    print(f"  {len(members):,} cards")

    print(f"\nBuilding induced subgraph from {EDGES_PATH.name} ...")
    g = build_induced_subgraph(members)
    print(f"  {g.vcount():,} nodes, {g.ecount():,} edges")

    print(f"\nRunning Leiden (RBConfigurationVertexPartition, python-igraph {ig.__version__} "
          f"/ leidenalg {la.version}) at resolutions {RESOLUTIONS} ...")
    distributions = {}
    for res in RESOLUTIONS:
        d = analyze(g, res)
        distributions[f"{res:g}"] = d
        print_dist(d)

    runtime = time.time() - t0

    results = {
        "meta": {
            "script": "phaseB_tier2_blob_subclustering.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "reason": "Tier 2's own 0.50-floor connected-components pass produced a 1,524-card "
                      "blob (94% of its clustered population) -- same giant-component failure "
                      "mode as the original 1,981-card blob, found while cost-estimating the "
                      "regenerated phaseB_candidates.jsonl.",
            "blob_size": len(members),
            "induced_subgraph_nodes": g.vcount(),
            "induced_subgraph_edges": g.ecount(),
            "algorithm": "Leiden (RBConfigurationVertexPartition)",
            "library": f"python-igraph {ig.__version__} / leidenalg {la.version}",
            "resolutions_tested": list(RESOLUTIONS),
            "runtime_seconds": round(runtime, 1),
        },
        "distributions": {
            res: {k: v for k, v in d.items() if k != "clusters"} | {
                "communities": [{"size": len(c), "members": sorted(c)} for c in sorted(d["clusters"], key=len, reverse=True)]
            }
            for res, d in distributions.items()
        },
    }

    if args.dry_run:
        print(f"\n[dry-run] would write results to {RESULTS_OUT_PATH.name}")
    else:
        with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\nWrote {RESULTS_OUT_PATH}")

    print(f"\nTotal runtime: {runtime:.1f}s")


if __name__ == "__main__":
    main()

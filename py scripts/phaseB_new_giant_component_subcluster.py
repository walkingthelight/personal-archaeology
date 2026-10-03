#!/usr/bin/env python3
"""Applies the exact technique of `phaseB_giant_component_subclustering.py`
(Leiden community detection via igraph/leidenalg, RBConfigurationVertexPartition,
real-similarity-weighted edges) to the new giant component found while
scoping the resonance review to just the newly-printed Facebook cards
(2026-09-22) -- a fresh instance of the same transitive-chaining phenomenon
the original Phase B run hit (1,981-card giant component back then; 4,352
cards this time, out of a 444-review-unit connected-components pass over
the 10,238 new-card-touching candidate pairs).

Unlike the original script, this one doesn't read a pre-existing
`phaseB_edges_full.jsonl` (no equivalent file exists for this run) --
recomputes the induced subgraph directly from `phaseB_embeddings.jsonl`,
restricted to just the giant component's own members, at a 0.50 floor
(matching the original file's floor) so Leiden has denser real-similarity
edge weights than the stricter 0.60 candidate threshold alone would give it.

Usage:
    ./phaseB_new_giant_component_subcluster.py --resolutions 0.5 1.0 2.0 3.0 4.0 6.0

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: pip: igraph, leidenalg, numpy
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import igraph as ig
import leidenalg as la
import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHIVE_INDEX = paths.ARCHIVE_INDEX
EMBEDDINGS_PATH = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
CANDIDATES_PATH = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
OUT_PATH = ARCHIVE_INDEX / "phaseB_new_giant_component_subclustering_results.json"

EDGE_FLOOR = 0.50
HISTOGRAM_BUCKETS = ("1", "2", "3", "4", "5-9", "10-19", "20-49", "50+")


def bucket_for(n):
    if n == 1: return "1"
    if n == 2: return "2"
    if n == 3: return "3"
    if n == 4: return "4"
    if n <= 9: return "5-9"
    if n <= 19: return "10-19"
    if n <= 49: return "20-49"
    return "50+"


def find_giant_component(pairs):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    for p in pairs:
        union(p["card_a"], p["card_b"])

    clusters = defaultdict(set)
    for p in pairs:
        clusters[find(p["card_a"])].add(p["card_a"])
        clusters[find(p["card_a"])].add(p["card_b"])

    largest = max(clusters.values(), key=len)
    return largest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resolutions", type=float, nargs="+", default=[0.5, 1.0, 2.0, 3.0, 4.0, 6.0])
    args = ap.parse_args()

    pairs = [json.loads(l) for l in CANDIDATES_PATH.open(encoding="utf-8")]
    members = sorted(find_giant_component(pairs))
    print(f"Giant component: {len(members)} cards")

    member_set = set(members)
    keys, vectors = [], []
    for l in EMBEDDINGS_PATH.open(encoding="utf-8"):
        r = json.loads(l)
        if r["key"] in member_set:
            keys.append(r["key"])
            vectors.append(r["embedding"])
    assert len(keys) == len(members), f"embedding lookup found {len(keys)} of {len(members)} members"

    matrix = np.array(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    normalized = matrix / norms
    sim = normalized @ normalized.T
    np.fill_diagonal(sim, -1.0)

    n = len(keys)
    iu, ju = np.triu_indices(n, k=1)
    sims = sim[iu, ju]
    above = np.where(sims >= EDGE_FLOOR)[0]
    edges = [(int(iu[i]), int(ju[i])) for i in above]
    weights = [float(sims[i]) for i in above]
    print(f"Induced subgraph: {n} nodes, {len(edges)} edges (>= {EDGE_FLOOR} similarity)")

    g = ig.Graph(n=n, edges=edges)
    g.es["weight"] = weights

    results = {}
    for res in args.resolutions:
        partition = la.find_partition(
            g, la.RBConfigurationVertexPartition, weights="weight", resolution_parameter=res,
        )
        communities = defaultdict(list)
        for idx, comm_id in enumerate(partition.membership):
            communities[comm_id].append(keys[idx])
        sizes = sorted((len(v) for v in communities.values()), reverse=True)
        hist = Counter(bucket_for(s) for s in sizes)
        singleton_count = sum(1 for s in sizes if s == 1)
        top10 = sorted(communities.values(), key=len, reverse=True)[:10]

        print(f"\n=== resolution={res} ===")
        print(f"  communities: {len(communities)}  singletons: {singleton_count}")
        print(f"  size histogram: {dict(hist)}")
        print(f"  min/median/max: {sizes[-1]}/{sizes[len(sizes)//2]}/{sizes[0]}")

        results[str(res)] = {
            "community_count": len(communities), "singleton_count": singleton_count,
            "size_histogram": dict(hist), "min": sizes[-1], "median": sizes[len(sizes) // 2], "max": sizes[0],
            "top_10_clusters": [{"size": len(c), "members": c} for c in top10],
            "all_communities": [list(v) for v in communities.values()],
        }

    OUT_PATH.write_text(json.dumps({
        "giant_component_size": len(members), "edge_floor": EDGE_FLOOR,
        "induced_subgraph_edges": len(edges), "resolutions": results,
    }, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()

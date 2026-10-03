#!/usr/bin/env python3
"""
phaseB_giant_component_subclustering.py

Follow-up to phaseB_connected_components_experiment.py. Implements the spec in:
  _Personal Archaeology/Briefs and Documentation/Giant-Component Sub-Clustering Experiment.md

Connected-components at 0.60 similarity / mutual hub-cap-8 left a single
1,981-card giant component (42% of the archive) that no threshold or degree
cap could break -- a transitive-chaining artifact, not a size-tuning problem.
This script runs modularity-based community detection (Leiden) on the
induced subgraph of just that giant component, using real similarity weights
(not the binary/capped edges), to see whether internal-vs-external edge
density can split it where plain reachability couldn't.

Pure graph math -- no model call, no content reads beyond title/archive-key
for labeling. Mechanical, same classification as the parent experiment.

What it does:
  1. Load the 1,981-card giant-component membership from
     connected_components_experiment_results.json
     (hub_capped.mutual["0.60"].top_10_clusters[0].members). Verified this
     field holds the FULL member list (len == the "size" field, 1981), not a
     truncated preview -- so no re-derivation from scratch is needed. This is
     logged explicitly in the output/console per the spec's caveat.
  2. Extract the induced subgraph from phaseB_edges_full.jsonl: every edge
     (>= 0.50, the file's floor) where BOTH endpoints are in the membership
     list, keeping the real similarity score as edge weight.
  3. Run Leiden community detection (RBConfigurationVertexPartition -- the
     resolution-parameterized generalization of modularity) at each
     --resolution value given (default: 0.5, 1.0, 2.0).
  4. For each resolution: total community count, singleton count, size
     histogram, min/median/max size, and the top-10 communities by size with
     full member lists.
  5. Write giant_component_subclustering_results.json, structured like the
     parent experiment's results file for side-by-side reading.

Usage:
    python3 phaseB_giant_component_subclustering.py
    python3 phaseB_giant_component_subclustering.py --resolutions 0.3 0.5 1.0 2.0
    python3 phaseB_giant_component_subclustering.py --dry-run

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
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE_INDEX
EDGES_PATH = BASE / "phaseB_edges_full.jsonl"
PARENT_RESULTS_PATH = BASE / "connected_components_experiment_results.json"
RESULTS_OUT_PATH = BASE / "giant_component_subclustering_results.json"

DEFAULT_RESOLUTIONS = (0.5, 1.0, 2.0, 3.0, 4.0, 6.0)
HISTOGRAM_BUCKETS = ("1", "2", "3", "4", "5-9", "10-19", "20-49", "50+")


# --------------------------------------------------------------------------
# Membership
# --------------------------------------------------------------------------
def load_giant_component_membership():
    """Returns (members, source_flag) -- see module docstring re: the
    stored-field-vs-truncated-preview caveat from the spec."""
    with PARENT_RESULTS_PATH.open(encoding="utf-8") as f:
        parent = json.load(f)

    entry = parent["hub_capped"]["mutual"]["0.60"]["top_10_clusters"][0]
    members = entry["members"]
    stated_size = entry["size"]

    if len(members) != stated_size:
        raise SystemExit(
            f"Stored giant-component member list is truncated: 'size' says "
            f"{stated_size} but 'members' has {len(members)} entries. Per "
            f"the spec, this script must NOT proceed on a truncated "
            f"population -- re-derive the exact membership by re-running "
            f"phaseB_connected_components_experiment.py at 0.60/mutual-8 "
            f"and taking the largest component instead."
        )

    source_flag = (
        f"stored JSON field (hub_capped.mutual['0.60'].top_10_clusters[0].members) "
        f"-- verified NOT truncated: members length ({len(members)}) matches "
        f"the stated 'size' field ({stated_size}) exactly."
    )
    return members, source_flag


# --------------------------------------------------------------------------
# Induced subgraph
# --------------------------------------------------------------------------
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


# --------------------------------------------------------------------------
# Per-resolution analysis
# --------------------------------------------------------------------------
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
        g,
        la.RBConfigurationVertexPartition,
        weights="weight",
        resolution_parameter=resolution,
        seed=42,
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

    import numpy as np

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
        "top_10_communities": [
            {"size": len(c), "members": sorted(c)} for c in clusters[:10]
        ],
    }


def print_dist(d):
    print(f"\n--- resolution {d['resolution']} ---")
    print(f"  modularity ................ {d['modularity']:.4f}")
    print(f"  total communities .......... {d['total_communities']:,}")
    print(f"  singleton communities ...... {d['singleton_communities']:,}")
    print(f"  non-singleton communities .. {d['non_singleton_communities']:,}")
    print(f"  cards in those communities . {d['cards_in_non_singleton_communities']:,}")
    print(f"  size min/med/max ........... "
          f"{d['non_singleton_size_min']} / {d['non_singleton_size_median']} / {d['non_singleton_size_max']}")
    print(f"  histogram .................. "
          + "  ".join(f"{k}:{d['histogram'][k]}" for k in HISTOGRAM_BUCKETS))
    print(f"  largest 10 communities:")
    for c in d["top_10_communities"]:
        head = c["members"][0]
        print(f"      size {c['size']:>4}   e.g. {head}")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resolutions", type=float, nargs="+", default=list(DEFAULT_RESOLUTIONS),
                        help=f"resolution_parameter values to test (default: {DEFAULT_RESOLUTIONS})")
    parser.add_argument("--dry-run", action="store_true",
                        help="compute and print everything, write no files")
    args = parser.parse_args()

    if not EDGES_PATH.exists():
        raise SystemExit(f"Edge file not found: {EDGES_PATH}")
    if not PARENT_RESULTS_PATH.exists():
        raise SystemExit(f"Parent results file not found: {PARENT_RESULTS_PATH}")

    t0 = time.time()

    print("Loading giant-component membership from "
          f"{PARENT_RESULTS_PATH.name} ...")
    members, source_flag = load_giant_component_membership()
    print(f"  {len(members):,} cards")
    print(f"  member-list source: {source_flag}")

    print(f"\nBuilding induced subgraph from {EDGES_PATH.name} "
          "(edges with both endpoints in the giant component) ...")
    g = build_induced_subgraph(members)
    print(f"  {g.vcount():,} nodes, {g.ecount():,} edges")
    isolated = sum(1 for d in g.degree() if d == 0)
    if isolated:
        print(f"  WARNING: {isolated} node(s) have no edge >= 0.50 within "
              "the induced subgraph -- unexpected, since 0.60 edges that "
              "built this component are a subset of the 0.50-floor edge file.")

    print(f"\nRunning Leiden (RBConfigurationVertexPartition, python-igraph "
          f"{ig.__version__} / leidenalg {la.version}) at resolutions "
          f"{args.resolutions} ...")

    distributions = {}
    for res in args.resolutions:
        d = analyze(g, res)
        distributions[f"{res:g}"] = d
        print_dist(d)

    runtime = time.time() - t0

    usable_flags = {}
    for key, d in distributions.items():
        largest = d["non_singleton_size_max"] or 0
        usable_flags[key] = (
            largest <= 300 and d["non_singleton_communities"] >= 5
        )

    results = {
        "meta": {
            "script": "phaseB_giant_component_subclustering.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Giant-Component Sub-Clustering Experiment.md",
            "input_edges": str(EDGES_PATH),
            "input_parent_results": str(PARENT_RESULTS_PATH),
            "giant_component_size": len(members),
            "giant_component_member_source": source_flag,
            "induced_subgraph_nodes": g.vcount(),
            "induced_subgraph_edges": g.ecount(),
            "algorithm": "Leiden (RBConfigurationVertexPartition)",
            "library": f"python-igraph {ig.__version__} / leidenalg {la.version}",
            "resolutions_tested": args.resolutions,
            "usable_split_flag_note": (
                "Heuristic only (largest community <= 300 AND >= 5 "
                "non-singleton communities) -- Desktop makes the real call "
                "from the distributions, this is not a decision by the script."
            ),
            "usable_split_by_resolution": usable_flags,
            "runtime_seconds": round(runtime, 1),
        },
        "distributions": distributions,
    }

    if args.dry_run:
        print(f"\n[dry-run] would write results to {RESULTS_OUT_PATH.name}")
    else:
        with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\nWrote {RESULTS_OUT_PATH}")

    print(f"\n{'=' * 70}")
    print(f"Total runtime: {runtime:.1f}s")
    print(f"Library: python-igraph {ig.__version__} / leidenalg {la.version} (Leiden)")
    print(f"Resolutions tested: {args.resolutions}")
    print(f"Member-list source: {source_flag}")
    print("No model calls, no content reads -- pure graph math, per spec.")
    print("Desktop reads the distributions and picks a resolution (or a fallback).")


if __name__ == "__main__":
    main()

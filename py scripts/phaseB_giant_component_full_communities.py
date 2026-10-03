#!/usr/bin/env python3
"""
phaseB_giant_component_full_communities.py

Closes the outstanding loose end flagged in
  _Personal Archaeology/Briefs and Documentation/Giant-Component Sub-Clustering Experiment.md
("Next step" paragraph, Desktop decision 2026-09-04): the sub-clustering
experiment's results file only stores the top-10 communities per resolution
for inspectability, but the adopted production setting (resolution 6.0) has
97 non-singleton communities total -- 6 named residual themes + 91
small/medium -- and downstream work (candidate-file regeneration, Tier 3
soft-assignment in the singleton-tiers pass) needs the full membership of
all 97, not just the largest 10.

This re-runs Leiden ONLY at resolution 6.0 (the single already-adopted
setting, not a new sweep) with the identical graph construction and seed as
phaseB_giant_component_subclustering.py, and verifies the reproduction is
exact by diffing its own top-10 against that script's stored top-10 before
trusting the full output -- if leidenalg's result isn't byte-identical on
a second run, that's a correctness problem worth catching, not something to
paper over.

Pure graph math, no model calls, no content reads beyond title/archive-key.

Usage:
    python3 phaseB_giant_component_full_communities.py
    python3 phaseB_giant_component_full_communities.py --dry-run

Project: Personal Archaeology — resonance experiments
Status: done (finished experiment)
Needs: pip: igraph, leidenalg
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
SUBCLUSTERING_RESULTS_PATH = BASE / "giant_component_subclustering_results.json"
RESULTS_OUT_PATH = BASE / "giant_component_communities_full.json"

RESOLUTION = 6.0
RESIDUAL_THEME_FLOOR = 50  # size >= this => "residual theme" tier (matches the 50+ histogram bucket)


def load_giant_component_membership():
    with PARENT_RESULTS_PATH.open(encoding="utf-8") as f:
        parent = json.load(f)
    entry = parent["hub_capped"]["mutual"]["0.60"]["top_10_clusters"][0]
    members = entry["members"]
    if len(members) != entry["size"]:
        raise SystemExit("Giant-component member list is truncated -- see parent script's own check.")
    return members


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


def run_leiden(g, resolution):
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
    return clusters, partition.modularity


def verify_against_stored_top10(clusters):
    """Reproduction check: this run's largest 10 communities must match the
    top_10_communities already stored by phaseB_giant_component_subclustering.py
    for resolution 6.0, exactly (same sizes, same members, same order)."""
    with SUBCLUSTERING_RESULTS_PATH.open(encoding="utf-8") as f:
        stored = json.load(f)
    stored_top10 = stored["distributions"]["6"]["top_10_communities"]

    this_top10 = [{"size": len(c), "members": sorted(c)} for c in clusters[:10]]

    if this_top10 != stored_top10:
        mismatches = [
            i for i, (a, b) in enumerate(zip(this_top10, stored_top10)) if a != b
        ]
        raise SystemExit(
            f"Reproduction check FAILED: this run's top-10 communities at "
            f"resolution {RESOLUTION} differ from the stored run's top-10 "
            f"at positions {mismatches}. leidenalg is not reproducing "
            f"deterministically with seed=42 -- do not trust the full "
            f"mapping below without investigating this first."
        )
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and print, write no files")
    args = parser.parse_args()

    t0 = time.time()

    print(f"Loading giant-component membership from {PARENT_RESULTS_PATH.name} ...")
    members = load_giant_component_membership()
    print(f"  {len(members):,} cards")

    print(f"\nBuilding induced subgraph from {EDGES_PATH.name} ...")
    g = build_induced_subgraph(members)
    print(f"  {g.vcount():,} nodes, {g.ecount():,} edges")

    print(f"\nRe-running Leiden at resolution {RESOLUTION} (the adopted production "
          f"setting -- not a new sweep) ...")
    clusters, modularity = run_leiden(g, RESOLUTION)
    print(f"  {len(clusters):,} communities, modularity {modularity:.4f}")

    print(f"\nVerifying reproduction against stored top-10 in "
          f"{SUBCLUSTERING_RESULTS_PATH.name} ...")
    verify_against_stored_top10(clusters)
    print("  MATCH -- this run's top-10 communities are byte-identical to the "
          "already-reviewed run. Full mapping below is trustworthy.")

    residual_themes = [c for c in clusters if len(c) >= RESIDUAL_THEME_FLOOR]
    small_medium = [c for c in clusters if 2 <= len(c) < RESIDUAL_THEME_FLOOR]
    singletons = [c[0] for c in clusters if len(c) == 1]

    print(f"\nBreakdown: {len(residual_themes)} residual themes ({sum(len(c) for c in residual_themes)} cards), "
          f"{len(small_medium)} small/medium communities ({sum(len(c) for c in small_medium)} cards), "
          f"{len(singletons)} singletons.")

    runtime = time.time() - t0

    results = {
        "meta": {
            "script": "phaseB_giant_component_full_communities.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Giant-Component Sub-Clustering Experiment.md (Next-step paragraph)",
            "resolution": RESOLUTION,
            "reproduction_check": "PASSED -- top-10 byte-identical to phaseB_giant_component_subclustering.py's stored run",
            "residual_theme_size_floor": RESIDUAL_THEME_FLOOR,
            "total_communities": len(clusters),
            "residual_theme_count": len(residual_themes),
            "small_medium_count": len(small_medium),
            "singleton_count": len(singletons),
            "modularity": modularity,
            "runtime_seconds": round(runtime, 1),
        },
        "residual_themes": [
            {"community_id": i, "size": len(c), "members": sorted(c)}
            for i, c in enumerate(sorted(residual_themes, key=len, reverse=True))
        ],
        "small_medium_communities": [
            {"community_id": i, "size": len(c), "members": sorted(c)}
            for i, c in enumerate(sorted(small_medium, key=len, reverse=True))
        ],
        "singletons": sorted(singletons),
    }

    if args.dry_run:
        print(f"\n[dry-run] would write results to {RESULTS_OUT_PATH.name}")
    else:
        with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\nWrote {RESULTS_OUT_PATH}")

    print(f"\n{'=' * 70}")
    print(f"Total runtime: {runtime:.1f}s")
    print(f"{len(residual_themes)} residual themes, {len(small_medium)} small/medium communities, "
          f"{len(singletons)} singletons -- full membership for all, not just top-10.")


if __name__ == "__main__":
    main()

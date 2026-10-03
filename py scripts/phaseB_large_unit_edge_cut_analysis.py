#!/usr/bin/env python3
"""Answers Desktop's 2026-09-23 follow-up in §5 of `Facebook Cataloguing --
Resonance Review, Large-Unit Handling -- Spec for Code.md`, before its
per-unit re-clustering decision (resolution ~1.0, not 1.5/2.0) is finalized:

  1. Edge-cut count at resolution 1.0 and 1.5 across the 29 large units --
     how many of a unit's own already-known candidate edges (the ones that
     already cleared 0.60 similarity, `phaseB_candidates_new_cards_2026-09-22.jsonl`)
     end up with their two endpoints split into different Leiden sub-
     communities. Every cut edge is a pair the finer split makes
     structurally unfindable to the model, per the recall-cost tradeoff
     flagged in §4.
  2. Whether units 449 and 456 (Desktop's confirmed tight-cluster anchors,
     alongside monolith anchor 481) stay whole or fragment at resolution 1.0
     -- i.e. whether the finer split is cutting into units that were never
     the target of this whole exercise.

Re-runs Leiden *within* each of the 29 units independently, matching the
EXACT methodology of the 2026-09-23 optional experiment already written
into §4 (unit 481 alone -> 4 sub-themes at resolution 1.0) -- that means
partitioning on the same graph that experiment used: real embedding cosine
similarity at a 0.50 floor, restricted to each unit's own members (same
floor as `phaseB_new_giant_component_subcluster.py`'s whole-giant-component
pass, just re-run per-unit instead of globally). An earlier draft of this
script partitioned on the sparser 0.60-floor candidate-edge graph instead
and got wildly different, inconsistent community counts (~30 sub-units for
a 252-card unit, not 4) -- sparser graphs fragment much more under Leiden,
so that was silently a different experiment, not a re-check of the one in
§4. Fixed by clustering on the 0.50-floor embedding graph as before, and
counting the edge-cut cost separately against the actual 0.60-floor
candidate edges from `phaseB_candidates_new_cards_2026-09-22.jsonl` --
those are the specific pairs that already cleared candidacy and are what
§2's scaffolded confirm/reject would actually show the model, so a
candidate edge split across two sub-communities is the real recall cost
(that pair becomes structurally unfindable), not just any embedding-graph
edge.

Usage:
    ./phaseB_large_unit_edge_cut_analysis.py

Project: Personal Archaeology — resonance experiments
Status: done (finished experiment)
Needs: pip: igraph, leidenalg, numpy
"""

import json
from collections import defaultdict
from pathlib import Path

import igraph as ig
import leidenalg as la
import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHIVE_INDEX = paths.ARCHIVE_INDEX
REVIEW_UNITS_PATH = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-22.json"
CANDIDATES_PATH = ARCHIVE_INDEX / "phaseB_candidates_new_cards_2026-09-22.jsonl"
EMBEDDINGS_PATH = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
LARGE_UNIT_MIN = 50
EMBEDDING_FLOOR = 0.50
ANCHOR_UNITS = {449, 456, 481, 538}


def main():
    review_units = json.load(REVIEW_UNITS_PATH.open(encoding="utf-8"))["review_units"]
    large_unit_indices = [i for i, u in enumerate(review_units) if len(u) >= LARGE_UNIT_MIN]
    assert len(large_unit_indices) == 29, f"expected 29 large units, found {len(large_unit_indices)}"

    unit_of_card = {}
    for idx in large_unit_indices:
        for card in review_units[idx]:
            unit_of_card[card] = idx

    # candidate edges (already 0.60-floored) restricted to pairs where BOTH
    # endpoints fall in the SAME large unit -- these are the specific pairs
    # a scaffolded confirm/reject call for that unit would actually show the
    # model, and the ones whose recall is at stake if split across sub-units.
    candidate_edges_by_unit = defaultdict(list)
    for line in CANDIDATES_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        a, b, sim = r["card_a"], r["card_b"], r["similarity"]
        ua, ub = unit_of_card.get(a), unit_of_card.get(b)
        if ua is not None and ua == ub:
            candidate_edges_by_unit[ua].append((a, b, sim))

    # embeddings, restricted to large-unit members, for the 0.50-floor
    # induced-subgraph partitioning (same floor/technique as the
    # whole-giant-component pass and the original §4 per-unit experiment).
    large_unit_members = set(unit_of_card.keys())
    embedding_by_key = {}
    for line in EMBEDDINGS_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        if r["key"] in large_unit_members:
            embedding_by_key[r["key"]] = r["embedding"]

    resolutions = [1.0, 1.5]
    totals = {res: {"total_edges": 0, "cut_edges": 0} for res in resolutions}
    per_unit_rows = []

    for idx in large_unit_indices:
        members = review_units[idx]
        key_to_i = {k: i for i, k in enumerate(members)}

        matrix = np.array([embedding_by_key[k] for k in members], dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        normalized = matrix / norms
        sim = normalized @ normalized.T
        np.fill_diagonal(sim, -1.0)
        n = len(members)
        iu, ju = np.triu_indices(n, k=1)
        sims = sim[iu, ju]
        above = np.where(sims >= EMBEDDING_FLOOR)[0]
        g_edges = [(int(iu[i]), int(ju[i])) for i in above]
        g_weights = [float(sims[i]) for i in above]

        g = ig.Graph(n=n, edges=g_edges)
        g.es["weight"] = g_weights

        candidate_edges = candidate_edges_by_unit.get(idx, [])
        cand_g_edges = [(key_to_i[a], key_to_i[b]) for a, b, _ in candidate_edges]

        row = {"unit_index": idx, "size": len(members), "own_candidate_edges": len(candidate_edges)}
        for res in resolutions:
            partition = la.find_partition(
                g, la.RBConfigurationVertexPartition, weights="weight", resolution_parameter=res,
            )
            membership = partition.membership
            n_communities = len(set(membership))
            cut = sum(1 for (a, b) in cand_g_edges if membership[a] != membership[b])
            totals[res]["total_edges"] += len(cand_g_edges)
            totals[res]["cut_edges"] += cut
            row[f"res_{res}_communities"] = n_communities
            row[f"res_{res}_cut_edges"] = cut
            row[f"res_{res}_cut_pct"] = round(100 * cut / len(cand_g_edges), 1) if cand_g_edges else 0.0
        per_unit_rows.append(row)

    print("=== Edge-cut totals across all 29 large units ===")
    for res in resolutions:
        t = totals[res]
        pct = 100 * t["cut_edges"] / t["total_edges"] if t["total_edges"] else 0.0
        print(f"  resolution {res}: {t['cut_edges']} of {t['total_edges']} own-candidate edges cut ({pct:.1f}%)")

    print("\n=== Anchor units 449/456/481/538 at resolution 1.0 ===")
    for row in per_unit_rows:
        if row["unit_index"] in ANCHOR_UNITS:
            print(f"  unit {row['unit_index']} (size {row['size']}, {row['own_candidate_edges']} own edges): "
                  f"{row['res_1.0_communities']} sub-communities at res 1.0, "
                  f"{row['res_1.0_cut_edges']} edges cut ({row['res_1.0_cut_pct']}%); "
                  f"res 1.5: {row['res_1.5_communities']} sub-communities, "
                  f"{row['res_1.5_cut_edges']} edges cut ({row['res_1.5_cut_pct']}%)")

    print("\n=== Per-unit detail (all 29) ===")
    for row in sorted(per_unit_rows, key=lambda r: -r["size"]):
        print(f"  unit {row['unit_index']:>4} size={row['size']:>3} own_edges={row['own_candidate_edges']:>4}  "
              f"res1.0: {row['res_1.0_communities']:>2} comms, {row['res_1.0_cut_edges']:>3} cut ({row['res_1.0_cut_pct']:>4}%)  "
              f"res1.5: {row['res_1.5_communities']:>2} comms, {row['res_1.5_cut_edges']:>3} cut ({row['res_1.5_cut_pct']:>4}%)")

    out_path = ARCHIVE_INDEX / "phaseB_large_unit_edge_cut_analysis.json"
    out_path.write_text(json.dumps({"totals": totals, "per_unit": per_unit_rows}, indent=2), encoding="utf-8")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()

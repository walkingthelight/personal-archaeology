#!/usr/bin/env python3
"""
phaseB_connected_components_experiment.py

Phase B threshold experiment. Implements the spec in:
  _Personal Archaeology/Briefs and Documentation/Connected-Components Experiment.md

Pure graph math on the existing Phase B embeddings -- no model calls, no
content reads, no judgment on content. Produces the cluster-size
distributions Desktop needs to choose:
  1. the similarity threshold (0.50 / 0.55 / 0.60) for cluster-based
     resonance review, and
  2. whether hub-card edge-capping is needed.

What it does:
  1. Recompute cosine similarity from the raw vectors in
     phaseB_embeddings.jsonl directly -- full, uncapped O(n^2) pass (n ~=
     4,679, ~10.9M unique pairs; trivial for numpy). This does NOT reuse
     phaseB_candidates.jsonl, whose top-15 per-card cap would silently
     undercount edges for exactly the hub cards this experiment needs to
     see clearly.
  2. Write every pair with similarity >= --edge-floor (default 0.50) to
     phaseB_edges_full.jsonl so future threshold work in the
     [edge-floor, 1.0] band needs no recompute.
  3. For each threshold in {0.50, 0.55, 0.60}: filter the edge list, run
     connected-components (plain union-find), and report the cluster-size
     distribution + the 10 largest clusters by member card key.
  4. Repeat (3) with the hub-mitigation cap applied: each card keeps only
     its strongest --hub-cap (default 8) edges above threshold. The spec
     asks for the capped variant "at whichever threshold looks most
     usable"; since the threshold choice is Desktop's, this produces the
     capped variant at all three thresholds so the comparison is complete
     regardless of which one Desktop picks.

Outputs (into Archive Catalog/JTI_Batching/):
  phaseB_edges_full.jsonl                        -- {card_a, card_b, similarity},
      card_a < card_b, ordered by similarity descending.
  connected_components_experiment_results.json   -- meta + all distributions
      (uncapped x3 thresholds, hub-capped x3 thresholds) with top-10-cluster
      breakdowns. No prose summary -- Desktop reads the distributions and
      makes the threshold / mitigation call.

Usage:
    python3 phaseB_connected_components_experiment.py
    python3 phaseB_connected_components_experiment.py --hub-cap 5
    python3 phaseB_connected_components_experiment.py --dry-run

Project: Personal Archaeology — resonance experiments
Status: done (finished experiment)
Needs: pip: numpy
"""

import argparse
import datetime as dt
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE_INDEX
EMBEDDINGS_PATH = BASE / "phaseB_embeddings.jsonl"
EDGES_OUT_PATH = BASE / "phaseB_edges_full.jsonl"
RESULTS_OUT_PATH = BASE / "connected_components_experiment_results.json"

THRESHOLDS = (0.50, 0.55, 0.60)
HISTOGRAM_BUCKETS = ("2", "3", "4", "5-9", "10-19", "20+")


# --------------------------------------------------------------------------
# Load + similarity
# --------------------------------------------------------------------------
def load_embeddings():
    keys, vectors = [], []
    with EMBEDDINGS_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            keys.append(r["key"])
            vectors.append(r["embedding"])
    matrix = np.asarray(vectors, dtype=np.float32)
    return keys, matrix


def full_similarity(matrix):
    """Dense cosine-similarity matrix, self-similarity zeroed on the diagonal."""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0  # guard against a stray all-zero vector
    normalized = matrix / norms
    sim = (normalized @ normalized.T).astype(np.float32)
    np.fill_diagonal(sim, 0.0)
    return sim


def extract_edges(sim, edge_floor):
    """Upper-triangle pairs (i < j) with similarity >= edge_floor.

    Returns three parallel arrays (i, j, similarity) sorted by similarity
    descending.
    """
    n = sim.shape[0]
    iu, ju = np.triu_indices(n, k=1)
    vals = sim[iu, ju]
    mask = vals >= edge_floor
    ei, ej, es = iu[mask], ju[mask], vals[mask]
    order = np.argsort(-es, kind="stable")
    return ei[order].astype(np.int64), ej[order].astype(np.int64), es[order].astype(np.float64)


# --------------------------------------------------------------------------
# Union-find
# --------------------------------------------------------------------------
class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x):
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


# --------------------------------------------------------------------------
# Hub-mitigation cap
# --------------------------------------------------------------------------
def apply_hub_cap(ei, ej, es, hub_cap, mode):
    """Drop every card's edges down to its strongest `hub_cap` (by similarity).

    mode="mutual": an edge survives only if BOTH endpoints keep it -- this
        actually bounds each card's degree at `hub_cap`, matching the
        stated intent ("capping each card to its strongest 5-8 edges ... to
        stop a few recurring-theme cards from pulling unrelated cards into
        one oversized cluster").
    mode="union": an edge survives if EITHER endpoint keeps it -- a softer
        variant; a hub can still exceed `hub_cap` incident edges via cards
        that rank it in their own top-N.
    """
    incident = defaultdict(list)  # node -> [(similarity, edge_index), ...]
    for idx in range(len(ei)):
        incident[int(ei[idx])].append((float(es[idx]), idx))
        incident[int(ej[idx])].append((float(es[idx]), idx))

    kept = {}
    for node, lst in incident.items():
        lst.sort(reverse=True)
        kept[node] = {idx for _, idx in lst[:hub_cap]}

    keep_mask = np.zeros(len(ei), dtype=bool)
    for idx in range(len(ei)):
        a_keeps = idx in kept[int(ei[idx])]
        b_keeps = idx in kept[int(ej[idx])]
        keep_mask[idx] = (a_keeps and b_keeps) if mode == "mutual" else (a_keeps or b_keeps)

    return ei[keep_mask], ej[keep_mask], es[keep_mask]


# --------------------------------------------------------------------------
# Per-threshold analysis
# --------------------------------------------------------------------------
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


def analyze(keys, ei, ej, es, threshold, n, hub_cap=None, hub_cap_mode="mutual"):
    sel = es >= threshold
    tei, tej, tes = ei[sel], ej[sel], es[sel]

    if hub_cap is not None:
        tei, tej, tes = apply_hub_cap(tei, tej, tes, hub_cap, hub_cap_mode)

    degree = np.zeros(n, dtype=np.int64)
    np.add.at(degree, tei, 1)
    np.add.at(degree, tej, 1)

    uf = UnionFind(n)
    for a, b in zip(tei.tolist(), tej.tolist()):
        uf.union(a, b)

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

    return {
        "threshold": round(threshold, 2),
        "hub_cap": hub_cap,
        "hub_cap_mode": hub_cap_mode if hub_cap is not None else None,
        "edge_count": int(len(tei)),
        "node_count": n,
        "total_components": len(clusters),
        "singleton_components": singleton_count,
        "non_singleton_clusters": len(multi),
        "cards_in_non_singleton_clusters": int(sum(multi)),
        "non_singleton_size_min": (min(multi) if multi else None),
        "non_singleton_size_median": (float(np.median(multi)) if multi else None),
        "non_singleton_size_max": (max(multi) if multi else None),
        "histogram": hist,
        "degree_max": int(degree.max()) if len(tei) else 0,
        "degree_median_over_connected": (
            float(np.median(degree[degree > 0])) if np.any(degree > 0) else 0.0
        ),
        "top_20_hub_cards": [
            {"card": keys[i], "degree": int(degree[i])}
            for i in np.argsort(-degree)[:20]
            if degree[i] > 0
        ],
        "top_10_clusters": [
            {"size": len(c), "members": sorted(keys[i] for i in c)}
            for c in clusters[:10]
        ],
    }


# --------------------------------------------------------------------------
# Console rendering
# --------------------------------------------------------------------------
def print_dist(d):
    tag = "uncapped" if d["hub_cap"] is None else f"hub-cap {d['hub_cap']} ({d['hub_cap_mode']})"
    print(f"\n--- threshold {d['threshold']:.2f}  [{tag}] ---")
    print(f"  edges kept ................ {d['edge_count']:,}")
    print(f"  total components .......... {d['total_components']:,}")
    print(f"  singletons (no edge) ...... {d['singleton_components']:,}")
    print(f"  non-singleton clusters .... {d['non_singleton_clusters']:,}")
    print(f"  cards in those clusters ... {d['cards_in_non_singleton_clusters']:,}")
    print(f"  cluster size min/med/max .. "
          f"{d['non_singleton_size_min']} / {d['non_singleton_size_median']} / {d['non_singleton_size_max']}")
    print(f"  histogram ................. "
          + "  ".join(f"{k}:{d['histogram'][k]}" for k in HISTOGRAM_BUCKETS))
    print(f"  degree max / median ....... {d['degree_max']} / {d['degree_median_over_connected']}")
    if d["top_20_hub_cards"]:
        top3 = d["top_20_hub_cards"][:3]
        print("  top hub cards ............. "
              + ";  ".join(f"{h['degree']}x {h['card'].split('/')[-1]}" for h in top3))
    print(f"  largest 10 clusters:")
    for c in d["top_10_clusters"]:
        head = c["members"][0]
        print(f"      size {c['size']:>4}   e.g. {head}")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--edge-floor", type=float, default=0.50,
                        help="minimum similarity written to phaseB_edges_full.jsonl (default 0.50)")
    parser.add_argument("--hub-cap", type=int, default=8,
                        help="max edges kept per card in the hub-mitigation variant (default 8; "
                             "both 'mutual' and 'union' survivor rules are always reported)")
    parser.add_argument("--dry-run", action="store_true",
                        help="compute and print everything, write no files")
    args = parser.parse_args()

    if not EMBEDDINGS_PATH.exists():
        raise SystemExit(f"Embeddings file not found: {EMBEDDINGS_PATH}")
    if args.edge_floor > min(THRESHOLDS):
        raise SystemExit(f"--edge-floor {args.edge_floor} is above the lowest threshold {min(THRESHOLDS)}; "
                         "the 0.50 graph would be missing edges.")

    t0 = time.time()

    print(f"Loading embeddings from {EMBEDDINGS_PATH.name} ...")
    keys, matrix = load_embeddings()
    n = len(keys)
    print(f"  {n:,} cards, dim {matrix.shape[1]}")

    print("Computing full pairwise cosine similarity (uncapped O(n^2)) ...")
    sim = full_similarity(matrix)

    print(f"Extracting edges with similarity >= {args.edge_floor} ...")
    ei, ej, es = extract_edges(sim, args.edge_floor)
    print(f"  {len(ei):,} edges above the {args.edge_floor} floor "
          f"(out of {n * (n - 1) // 2:,} possible pairs)")
    del sim

    # ---- edge list output ------------------------------------------------
    if args.dry_run:
        print(f"\n[dry-run] would write {len(ei):,} edges to {EDGES_OUT_PATH.name}")
    else:
        with EDGES_OUT_PATH.open("w", encoding="utf-8") as f:
            for a, b, s in zip(ei.tolist(), ej.tolist(), es.tolist()):
                ka, kb = keys[a], keys[b]
                if kb < ka:
                    ka, kb = kb, ka
                f.write(json.dumps({"card_a": ka, "card_b": kb, "similarity": round(s, 6)},
                                   ensure_ascii=False) + "\n")
        print(f"\nWrote {len(ei):,} edges to {EDGES_OUT_PATH}")

    # ---- distributions -------------------------------------------------
    uncapped = {}
    for th in THRESHOLDS:
        d = analyze(keys, ei, ej, es, th, n)
        uncapped[f"{th:.2f}"] = d
        print_dist(d)

    # Both cap modes: 'mutual' (edge kept iff both endpoints keep it -- hard
    # degree cap, matches the "cap each card to its strongest 5-8" intent) and
    # 'union' (either endpoint -- the literal "each card keeps its top 8"
    # reading, softer on hubs). Both are cheap; Desktop compares them directly.
    hub_capped = {}
    for mode in ("mutual", "union"):
        hub_capped[mode] = {}
        for th in THRESHOLDS:
            d = analyze(keys, ei, ej, es, th, n, hub_cap=args.hub_cap, hub_cap_mode=mode)
            hub_capped[mode][f"{th:.2f}"] = d
            print_dist(d)

    runtime = time.time() - t0

    results = {
        "meta": {
            "script": "phaseB_connected_components_experiment.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Connected-Components Experiment.md",
            "input_embeddings": str(EMBEDDINGS_PATH),
            "embedded_card_count": n,
            "embedding_dim": int(matrix.shape[1]),
            "edge_floor": args.edge_floor,
            "edges_above_floor": int(len(ei)),
            "pairwise_computation": "full uncapped O(n^2) -- 0.50 result is EXACT, not an approximation",
            "pairwise_capped_at_top_n": None,
            "thresholds": list(THRESHOLDS),
            "hub_cap": args.hub_cap,
            "hub_cap_note": (
                "Spec asks for the capped variant at the single most-usable threshold; "
                "threshold choice is Desktop's, so the capped variant is produced at all "
                "three thresholds, under both survivor rules. 'mutual': an edge survives "
                "only if BOTH endpoints keep it in their strongest-N -- this hard-bounds "
                "each card's degree at N and matches the 'cap each card to its strongest "
                "5-8 edges' intent. 'union': an edge survives if EITHER endpoint keeps it "
                "-- the literal 'each card keeps its top 8' reading, softer on hubs."
            ),
            "population_caveat": (
                "Embedded population (~4,679) is not identical to the live archive "
                "(~4,623 as of 2026-08-30); a few recently-added cards are not in this "
                "graph. Fine for tuning the threshold/mitigation METHOD; a Phase B "
                "re-embed is a separate known follow-up before any chosen threshold's "
                "candidate list is treated as production-complete."
            ),
            "runtime_seconds": round(runtime, 1),
        },
        "uncapped": uncapped,
        "hub_capped": hub_capped,
    }

    if args.dry_run:
        print(f"\n[dry-run] would write results to {RESULTS_OUT_PATH.name}")
    else:
        with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\nWrote {RESULTS_OUT_PATH}")

    print(f"\n{'=' * 70}")
    print(f"Total runtime: {runtime:.1f}s")
    print("Pairwise computation: full uncapped O(n^2) -- the 0.50 result is EXACT.")
    print("No model calls, no content reads -- pure graph math, per spec.")
    print("Desktop reads the distributions and makes the threshold / hub-mitigation call.")


if __name__ == "__main__":
    main()

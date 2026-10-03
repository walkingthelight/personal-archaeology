#!/usr/bin/env python3
"""
phaseB_review_units_recluster_check.py

Post-duplicate-cleanup connectivity check for
`phaseB_new_review_units_2026-09-22.json`, per Carlos's 2026-09-24
instruction to re-cluster after removing 47 duplicate cards across two
cleanup batches (35 review units lost at least one member).

Does NOT redo the original global Leiden clustering from scratch -- that
build script no longer exists under any name (same pattern as the
Day One/Facebook registry earlier this session). Instead, checks
whether each unit's REMAINING members are still a single connected
component and splits any that fractured because a removed card was a
bridge.

CRITICAL METHODOLOGY NOTE, learned the hard way (twice this session --
see `phaseB_large_unit_edge_cut_analysis.py`'s own docstring for the
first time): the original clustering was NOT built by connectivity over
the sparse 0.60-floor candidate-edges file
(`phaseB_candidates_new_cards_2026-09-22.jsonl`) alone -- it used Leiden
community detection over a DENSER graph, real embedding cosine
similarity at a 0.50 floor (matching `phaseB_new_giant_component_
subcluster.py`'s own floor). A first version of this script checked
connectivity against the sparse candidate file directly and got
wildly fabricated fragmentation (a 251-card unit "fracturing" into 21
pieces) that had nothing to do with the actual cleanup -- purely an
artifact of using a graph sparser than the one the units were actually
built from. Fixed by rebuilding each unit's induced subgraph from
`phaseB_embeddings.jsonl` at the same 0.50 floor before checking
connectivity.

Also recomputes the size-50+ "large unit" population, since that gates
the Opus vs. Sonnet resonance-pass split, and reports isolates.

Writes a NEW file (`phaseB_new_review_units_2026-09-24_postcleanup.json`)
rather than overwriting the original in place.

Usage:
    ./phaseB_review_units_recluster_check.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: pip: numpy
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHIVE_INDEX = paths.ARCHIVE_INDEX
REVIEW_UNITS_PATH = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-22.json"
EMBEDDINGS_PATH = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
OUT_PATH = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-24_postcleanup.json"

EMBEDDING_FLOOR = 0.50


def connected_components(members, edges_within):
    parent = {m: m for m in members}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    for a, b in edges_within:
        union(a, b)

    groups = defaultdict(list)
    for m in members:
        groups[find(m)].append(m)
    return list(groups.values())


def main():
    data = json.load(REVIEW_UNITS_PATH.open(encoding="utf-8"))
    review_units = data["review_units"]

    print("Loading embeddings...")
    vecs = {}
    for line in EMBEDDINGS_PATH.open(encoding="utf-8"):
        r = json.loads(line)
        vecs[r["key"]] = np.array(r["embedding"], dtype=np.float32)

    new_units = []
    fractured_count = 0
    unchanged_count = 0
    new_isolates = []
    missing_embeddings = []

    for i, unit in enumerate(review_units):
        if len(unit) <= 1:
            new_units.append(unit)
            if len(unit) == 1:
                new_isolates.append(unit[0])
            continue

        present = [m for m in unit if m in vecs]
        absent = [m for m in unit if m not in vecs]
        if absent:
            missing_embeddings.extend(absent)

        if len(present) <= 1:
            new_units.append(present if present else unit)
            continue

        matrix = np.array([vecs[m] for m in present])
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        normalized = matrix / norms
        sim = normalized @ normalized.T
        np.fill_diagonal(sim, -1.0)

        edges_within = []
        n = len(present)
        for a_idx in range(n):
            for b_idx in range(a_idx + 1, n):
                if sim[a_idx, b_idx] >= EMBEDDING_FLOOR:
                    edges_within.append((present[a_idx], present[b_idx]))

        components = connected_components(present, edges_within)

        if len(components) == 1:
            new_units.append(present)
            unchanged_count += 1
        else:
            fractured_count += 1
            print(f"  unit {i} (was {len(unit)} cards, {len(present)} remain) fractured into "
                  f"{len(components)} components: {sorted((len(c) for c in components), reverse=True)}")
            for comp in components:
                if len(comp) == 1:
                    new_isolates.append(comp[0])
                new_units.append(comp)

    if missing_embeddings:
        print(f"\nWARNING: {len(missing_embeddings)} members had no embedding row (should be 0 post-cleanup "
              f"if index reconciliation was complete): {missing_embeddings[:10]}")

    print(f"\nUnits unchanged (still one connected component): {unchanged_count}")
    print(f"Units fractured by cleanup: {fractured_count}")
    print(f"New isolates from fracturing: {len(new_isolates)}")

    sizes = sorted((len(u) for u in new_units), reverse=True)
    large = [u for u in new_units if len(u) >= 50]
    print(f"\nTotal units after re-check: {len(new_units)}")
    print(f"Total cards: {sum(sizes)}")
    print(f"Units >= 50 cards (large-unit population for the Opus pass): {len(large)}")
    print(f"Large unit sizes: {sorted((len(u) for u in large), reverse=True)}")

    out = {"review_units": new_units,
           "note": "Post-cleanup connectivity re-check, 2026-09-24 -- embedding-based (0.50 floor), "
                   "matching original clustering methodology -- see phaseB_review_units_recluster_check.py"}
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()

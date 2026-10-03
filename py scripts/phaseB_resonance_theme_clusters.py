#!/usr/bin/env python3
"""
phaseB_resonance_theme_clusters.py

Finds the most common recurring themes/mechanisms across the resonance
pass's 1,158 unique confirmed connections (resonance_parsed.json), so
Carlos can get a "what did this pass actually find" summary without
re-reading 1,171 individual shared_mechanism sentences by hand.

Mechanical part (this script): embed each confirmed link's shared_mechanism
sentence locally via Ollama qwen3-embedding:4b (same model/pattern as
phaseB_generate_embeddings.py, no API cost), build a weighted similarity
graph, and cluster with Leiden (same technique already validated for the
giant component and Tag-Motif passes in this project) across a resolution
sweep. Reports the size distribution and the largest clusters' full member
sentences for inspection.

Reasoning part (NOT this script): reading the top clusters' sentences and
writing a human-readable theme name/summary for each -- a small, cheap task
handed back to Desktop/Carlos directly rather than another API pass, since
it's only ~20-40 short sentences total for the top 5.

Reuses the same collect_candidate_links / dedup_pairs logic from
phaseB_resonance_build_writeback.py (imported, not reimplemented) to get
the exact same 1,158 unique (card_a, card_b, shared_mechanism) population
already used for the write-back -- not a fresh derivation.

Usage:
    python3 phaseB_resonance_theme_clusters.py --dry-run
    python3 phaseB_resonance_theme_clusters.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: pip: igraph, leidenalg, numpy; Ollama (qwen3-embedding:4b)
"""

import argparse
import json
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from phaseB_resonance_build_writeback import collect_candidate_links, dedup_pairs  # noqa: E402
from phaseB_connected_components_experiment import UnionFind  # noqa: E402

import igraph as ig
import leidenalg as la

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
JTI = BASE / "Archive Index"
PARSED_PATH = JTI / "resonance_parsed.json"
MANIFEST_PATH = JTI / "resonance_manifest.json"
RESULTS_OUT_PATH = JTI / "resonance_theme_clusters.json"

OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
EMBED_MODEL = "qwen3-embedding:4b"

RESOLUTIONS = (0.5, 1.0, 2.0, 3.0)
TOP_N_TO_SHOW = 5


def embed_batch(texts, retries=3):
    payload = json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"})
    last_err = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
            embeddings = data.get("embeddings")
            if not embeddings or len(embeddings) != len(texts):
                raise RuntimeError(f"expected {len(texts)} embeddings, got {len(embeddings) if embeddings else 0}")
            return embeddings
        except Exception as e:
            last_err = e
            time.sleep(2)
    raise RuntimeError(f"embed_batch failed after {retries} attempts: {last_err}")


def full_similarity(matrix):
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    normalized = matrix / norms
    sim = (normalized @ normalized.T).astype(np.float32)
    np.fill_diagonal(sim, 0.0)
    return sim


def build_graph(sentences, sim, floor):
    n = len(sentences)
    iu, ju = np.triu_indices(n, k=1)
    vals = sim[iu, ju]
    mask = vals >= floor
    edges = list(zip(iu[mask].tolist(), ju[mask].tolist()))
    weights = vals[mask].tolist()
    g = ig.Graph(n=n, edges=edges)
    g.es["weight"] = weights
    return g


def run_leiden(g, resolution):
    partition = la.find_partition(
        g, la.RBConfigurationVertexPartition,
        weights="weight", resolution_parameter=resolution, seed=42,
    )
    communities = defaultdict(list)
    for idx, comm_id in enumerate(partition.membership):
        communities[comm_id].append(idx)
    clusters = sorted(communities.values(), key=len, reverse=True)
    return clusters, partition.modularity


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and print, write no files")
    parser.add_argument("--sim-floor", type=float, default=0.55,
                        help="minimum cosine similarity to keep an edge (default 0.55)")
    args = parser.parse_args()

    if not PARSED_PATH.exists():
        raise SystemExit(f"Required input not found: {PARSED_PATH}")

    t0 = time.time()

    print("Loading confirmed links from resonance_parsed.json ...")
    parsed = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    candidates = collect_candidate_links(parsed, json.loads(MANIFEST_PATH.read_text(encoding="utf-8")))[0]
    kept, duplicates = dedup_pairs(candidates)
    print(f"  {len(kept):,} unique confirmed pairs ({len(duplicates)} duplicate confirmations dropped)")

    sentences = [c["shared_mechanism"] for c in kept]

    if args.dry_run:
        print(f"\n[dry-run] would embed {len(sentences):,} sentences via Ollama ({EMBED_MODEL}), "
              f"cluster, and write results. Sample sentence:\n  {sentences[0]!r}")
        return

    print(f"\nEmbedding {len(sentences):,} shared_mechanism sentences via Ollama ({EMBED_MODEL}) ...")
    BATCH = 64
    vectors = []
    for i in range(0, len(sentences), BATCH):
        batch = sentences[i:i + BATCH]
        vectors.extend(embed_batch(batch))
        print(f"  embedded {min(i + BATCH, len(sentences)):,}/{len(sentences):,}", end="\r")
    print()
    matrix = np.asarray(vectors, dtype=np.float32)
    print(f"  matrix shape: {matrix.shape}")

    print(f"\nComputing pairwise similarity and building graph (floor={args.sim_floor}) ...")
    sim = full_similarity(matrix)
    g = build_graph(sentences, sim, args.sim_floor)
    print(f"  {g.vcount():,} nodes, {g.ecount():,} edges")

    print(f"\nRunning Leiden across resolutions {RESOLUTIONS} ...")
    all_results = {}
    for res in RESOLUTIONS:
        clusters, modularity = run_leiden(g, res)
        sizes = [len(c) for c in clusters]
        singleton_count = sum(1 for s in sizes if s == 1)
        print(f"\n--- resolution {res} --- modularity={modularity:.4f}, "
              f"{len(clusters)} clusters, {singleton_count} singletons")
        top5 = clusters[:TOP_N_TO_SHOW]
        for i, cl in enumerate(top5):
            print(f"  cluster #{i} (size {len(cl)}):")
            for idx in cl[:6]:
                print(f"      - {sentences[idx]}")
            if len(cl) > 6:
                print(f"      ... +{len(cl) - 6} more")
        all_results[f"{res:g}"] = {
            "modularity": modularity,
            "total_clusters": len(clusters),
            "singleton_clusters": singleton_count,
            "top_clusters": [
                {"size": len(cl), "sentences": [sentences[idx] for idx in cl],
                 "pairs": [{"card_a": kept[idx]["card_a"], "card_b": kept[idx]["card_b"]} for idx in cl]}
                for cl in clusters[:TOP_N_TO_SHOW]
            ],
        }

    runtime = time.time() - t0

    results = {
        "meta": {
            "script": "phaseB_resonance_theme_clusters.py",
            "unique_confirmed_pairs": len(kept),
            "sim_floor": args.sim_floor,
            "resolutions_tested": list(RESOLUTIONS),
            "runtime_seconds": round(runtime, 1),
        },
        "by_resolution": all_results,
    }
    with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nWrote {RESULTS_OUT_PATH}")
    print(f"Runtime: {runtime:.1f}s")


if __name__ == "__main__":
    main()

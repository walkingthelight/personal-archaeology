#!/usr/bin/env python3
"""Consolidates the Vignette Subcategory label pool via local embeddings,
per `Facebook Cataloguing — Vignette Subcategory Classification — Spec for
Code.md` §3/§4 -- canonicalization happens post-hoc via semantic clustering
(qwen3-embedding:4b, local Ollama, same infra as Phase B and the companion
Essay pass's sub-label consolidation), not exact string-match.

Much larger vocabulary than the Essay pass's sub-label pool (963 distinct
raw labels across 1,322 units vs. 56) -- pairwise cosine similarity over
963 labels is ~463K pairs, vectorized with numpy rather than pure-Python
nested loops for speed.

Pool: every proposed_label from the full run (1,322 units: 483 new Facebook
drafts + 839 existing cards), one open-vocabulary question asked once
across both populations (unlike the Essay pass, there's no population
asymmetry here -- confirmed by the spec's own §2/§3).

Carlos, 2026-09-20 (same call carried over from the Essay pass): a cluster
that still has only 1 total occurrence after semantic merging is dropped
entirely, not carried forward as queue noise -- only genuine convergence
(3+, or 2 as a queued near-miss) is worth keeping.

Threshold calibrated against the real similarity matrix before use, same
house convention as every threshold decision in this pipeline.

Usage:
    ./facebook_vignette_cluster.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: pip: numpy, scipy; Ollama (qwen3-embedding:4b)
"""

import json
import urllib.request
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

OUT_DIR = paths.EXCAVATION_TOOLS / "facebook_vignette_subcategory"
PARSED_PATH = OUT_DIR / "vignette_full_parsed.jsonl"
REPORT_OUT = OUT_DIR / "vignette_cluster_report.json"

OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"

SEED_VOCAB = {
    "named-pet-vignette", "bar-nightlife-scene", "chorus-rehearsal-scene",
    "family-gathering-scene", "transit-stranger-encounter",
    "bear-community-cruising-scene", "domestic-relationship-moment",
}

SIMILARITY_THRESHOLD = 0.80  # calibrated below against the real matrix before use
EMBED_BATCH_SIZE = 100


def embed_batch(texts, retries=3):
    payload = json.dumps({"model": MODEL, "input": texts}).encode("utf-8")
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read())
            embeddings = data.get("embeddings")
            if not embeddings or len(embeddings) != len(texts):
                raise RuntimeError(f"expected {len(texts)} embeddings, got {len(embeddings) if embeddings else 0}")
            return embeddings
        except Exception as e:
            last_err = e
    raise RuntimeError(f"embed_batch failed after {retries} attempts: {last_err}")


def embed_all(labels):
    all_vecs = []
    for i in range(0, len(labels), EMBED_BATCH_SIZE):
        chunk = labels[i:i + EMBED_BATCH_SIZE]
        print(f"  embedding {i}-{i+len(chunk)} of {len(labels)}...")
        all_vecs.extend(embed_batch(chunk))
    return np.array(all_vecs, dtype=np.float32)


def complete_linkage_cluster(labels, sim_matrix, threshold):
    """Complete-linkage agglomerative clustering, NOT single-linkage
    union-find. Confirmed necessary by direct check: union-find at this
    same threshold chained 'office-banter-scene' and 'celebrity-encounter-
    elegy' into one 73-member cluster despite a direct similarity of only
    0.546 -- each was independently >=threshold to some third label,
    transitively merging two genuinely unrelated concepts. Complete linkage
    requires every pair within a cluster to be within the distance
    threshold (not just a chain of neighbors), which is what "3+
    independently-proposing entries converge on it" actually means -- real
    mutual agreement, not guilt by transitive association."""
    n = len(labels)
    dist = 1.0 - sim_matrix
    np.fill_diagonal(dist, 0.0)
    dist = np.clip(dist, 0, None)
    condensed = squareform(dist, checks=False)
    Z = linkage(condensed, method="complete")
    flat = fcluster(Z, t=1.0 - threshold, criterion="distance")

    clusters = {}
    for i, c in enumerate(flat):
        clusters.setdefault(c, []).append(i)
    return clusters


def main():
    rows = [json.loads(l) for l in PARSED_PATH.open(encoding="utf-8")]
    pool = [r["record"]["proposed_label"] for r in rows if r["record"] and r["record"].get("proposed_label")]
    counts = Counter(pool)
    labels = sorted(counts)
    print(f"Pool: {len(pool)} raw labels, {len(labels)} distinct")
    print(f"Seed reuse: {sum(n for l, n in counts.items() if l in SEED_VOCAB)}")
    print(f"Non-seed distinct: {sum(1 for l in labels if l not in SEED_VOCAB)}, "
          f"occurrences: {sum(n for l, n in counts.items() if l not in SEED_VOCAB)}")

    print(f"\nEmbedding {len(labels)} distinct labels via {MODEL}...")
    embeddings = embed_all(labels)
    norm = embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)
    sim_matrix = norm @ norm.T

    n = len(labels)
    iu, ju = np.triu_indices(n, k=1)
    sims = sim_matrix[iu, ju]
    top_idx = np.argsort(-sims)[:30]
    print("\n=== Similarity matrix calibration (top 30 highest-similarity pairs) ===")
    for idx in top_idx:
        i, j = int(iu[idx]), int(ju[idx])
        print(f"  {sims[idx]:.3f}  {labels[i]!r} <-> {labels[j]!r}")

    clusters = complete_linkage_cluster(labels, sim_matrix, SIMILARITY_THRESHOLD)

    promotable, queued, dropped = [], [], []
    seed_merges = []
    for root, member_idxs in clusters.items():
        members = [labels[i] for i in member_idxs]
        total = sum(counts[m] for m in members)
        seed_members = [m for m in members if m in SEED_VOCAB]
        new_members = [m for m in members if m not in SEED_VOCAB]
        if not new_members:
            continue
        if seed_members:
            seed_merges.append({"seed": seed_members[0], "merged": new_members, "added_count": sum(counts[m] for m in new_members)})
            continue
        entry = {"members": sorted(new_members, key=lambda m: -counts[m]), "total": total,
                 "canonical": max(new_members, key=lambda m: counts[m])}
        if total >= 3:
            promotable.append(entry)
        elif total == 2:
            queued.append(entry)
        else:
            dropped.append(new_members[0])

    promotable.sort(key=lambda e: -e["total"])
    queued.sort(key=lambda e: -e["total"])

    print(f"\n=== Merges into existing seed terms ===")
    for m in seed_merges:
        print(f"  {m['seed']!r} (+{m['added_count']}): {m['merged']}")

    print(f"\n=== Promotable new subcategories (3+) ===")
    for e in promotable:
        print(f"  total={e['total']:3d}  canonical={e['canonical']!r}  members={e['members']}")

    print(f"\n=== Queued (2, below 3+ threshold) ===")
    for e in queued:
        print(f"  {e['members']}")

    print(f"\nPromotable: {len(promotable)} clusters, {sum(e['total'] for e in promotable)} total units")
    print(f"Queued: {len(queued)} clusters")
    print(f"Dropped (true singletons even after semantic clustering): {len(dropped)}")

    report = {
        "pool_size": len(pool), "distinct_labels": len(labels),
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "seed_merges": seed_merges, "promotable": promotable, "queued": queued,
        "dropped_singletons": dropped,
    }
    REPORT_OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nWrote {REPORT_OUT}")


if __name__ == "__main__":
    main()

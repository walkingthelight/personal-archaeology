#!/usr/bin/env python3
"""
phaseB_find_candidates.py

Phase B, step 2: turn phaseB_embeddings.jsonl (one 2560-dim vector per live
JTI catalog card, from phaseB_generate_embeddings.py) into a shortlist of
candidate cross-reference pairs for a later reasoning pass to read and
judge against the sec6a.1 resonance rubric (Finalized
JTI_Batch_Drafting_Pipeline_Brief.md).

This script does NOT judge anything -- it's pure recall/triage, exactly as
scoped in sec6b.4: cosine similarity narrows ~4,846 cards' worth of
C(4846,2) ~= 11.7M possible pairs down to a shortlist small enough for a
reasoning pass to actually read. All the math is local numpy (already
installed) -- zero API calls, zero Ollama calls, this step is pure
arithmetic on vectors that already exist on disk.

Two modes:

  --stats   Look at the real similarity-score distribution on this specific
            corpus/model before committing to a --threshold. No prior
            basis to assume any particular cutoff (e.g. 0.75) is right for
            qwen3-embedding:4b on personal essays/fiction specifically --
            run this first. Prints percentiles of each card's best-match
            score, plus a handful of concrete example top-3 matches so the
            numbers can be sanity-checked against real titles, not just
            eyeballed as abstract statistics.

  (default) Compute top-K nearest neighbors per card, flag mutual-nearest-
            neighbor pairs (both cards rank each other in their own top-K --
            a stronger signal than one-directional similarity alone), filter
            by --threshold, and write every surviving pair once (deduped,
            card_a < card_b) to --out (default phaseB_candidate_pairs.jsonl), sorted by
            similarity descending.

Usage:
    python3 phaseB_find_candidates.py --stats
    python3 phaseB_find_candidates.py --top-k 15 --threshold 0.75 --dry-run
    python3 phaseB_find_candidates.py --top-k 15 --threshold 0.75

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: pip: numpy
"""

import argparse
import json
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

EMBEDDINGS_PATH = paths.ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
# NOT "phaseB_candidates.jsonl": that name belongs to the review-UNIT file written by
# phaseB_build_candidates.py (consumed by the resonance retry). This script writes PAIRS, and writing
# them under that name overwrote the original unit file on 2026-09-22. Default output is distinct and
# an existing file is never overwritten without --overwrite.
DEFAULT_OUTPUT = paths.ARCHIVE_INDEX / "phaseB_candidate_pairs.jsonl"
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
    matrix = np.array(vectors, dtype=np.float32)
    return keys, matrix


def cosine_similarity_matrix(matrix):
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0  # guard against a stray all-zero vector
    normalized = matrix / norms
    sim = normalized @ normalized.T
    np.fill_diagonal(sim, -1.0)  # exclude self-similarity from any top-K
    return sim


def top_k_indices(sim, k):
    """Return, for each row, the indices of its top-k highest-similarity
    columns (descending), excluding the diagonal (already set to -1)."""
    k = min(k, sim.shape[1] - 1)
    part = np.argpartition(-sim, kth=k, axis=1)[:, :k]
    # argpartition doesn't guarantee order within the partition; sort those k
    row_idx = np.arange(sim.shape[0])[:, None]
    order = np.argsort(-sim[row_idx, part], axis=1)
    return part[row_idx, order]


def run_stats(keys, sim, sample_n=8):
    n = sim.shape[0]
    best = sim.max(axis=1)  # each card's single best match, self excluded
    print(f"Corpus size: {n} cards\n")
    print("Distribution of each card's BEST match similarity:")
    for p in (1, 5, 10, 25, 50, 75, 90, 95, 99, 100):
        print(f"  p{p:>3}: {np.percentile(best, p):.4f}")

    top5_mean = np.sort(sim, axis=1)[:, -5:].mean(axis=1)
    print("\nDistribution of each card's TOP-5 mean similarity:")
    for p in (10, 25, 50, 75, 90):
        print(f"  p{p:>3}: {np.percentile(top5_mean, p):.4f}")

    # A large random sample of the off-diagonal population, for a sense of
    # the "background" (mostly-unrelated) similarity level.
    rng = np.random.default_rng(0)
    i_idx = rng.integers(0, n, size=200_000)
    j_idx = rng.integers(0, n, size=200_000)
    mask = i_idx != j_idx
    background = sim[i_idx[mask], j_idx[mask]]
    print("\nBackground (random pair) similarity distribution:")
    for p in (50, 75, 90, 95, 99):
        print(f"  p{p:>3}: {np.percentile(background, p):.4f}")

    print(f"\n{'=' * 70}")
    print(f"Example top-3 matches for {sample_n} sample cards (for a qualitative gut-check):")
    sample_idx = rng.choice(n, size=sample_n, replace=False)
    for i in sample_idx:
        print(f"\n  {keys[i]}")
        top3 = np.argsort(-sim[i])[:3]
        for j in top3:
            print(f"      {sim[i, j]:.4f}  {keys[j]}")


def run_candidates(keys, sim, top_k, threshold, dry_run, output_path, overwrite=False):
    n = sim.shape[0]
    neighbors = top_k_indices(sim, top_k)  # shape (n, top_k)
    neighbor_sets = [set(row.tolist()) for row in neighbors]

    pairs = {}  # (i, j) with i < j -> (similarity, mutual)
    for i in range(n):
        for j in neighbors[i]:
            j = int(j)
            score = float(sim[i, j])
            if score < threshold:
                continue
            a, b = (i, j) if i < j else (j, i)
            mutual = j in [int(x) for x in neighbors[i]] and i in neighbor_sets[j]
            existing = pairs.get((a, b))
            if existing is None or mutual:
                pairs[(a, b)] = (score, mutual or (existing[1] if existing else False))

    results = [
        {"card_a": keys[a], "card_b": keys[b], "similarity": round(score, 4), "mutual_nn": mutual}
        for (a, b), (score, mutual) in pairs.items()
    ]
    results.sort(key=lambda r: r["similarity"], reverse=True)

    mutual_count = sum(1 for r in results if r["mutual_nn"])
    print(f"Corpus size: {n} cards")
    print(f"top-k={top_k}, threshold={threshold}")
    print(f"Candidate pairs found: {len(results)} ({mutual_count} mutual-nearest-neighbor)")

    if dry_run:
        print("\nDRY RUN -- top 20 by similarity (not written):")
        for r in results[:20]:
            flag = "  [mutual]" if r["mutual_nn"] else ""
            print(f"  {r['similarity']:.4f}{flag}  {r['card_a']}  <->  {r['card_b']}")
        return

    if output_path.exists() and not overwrite:
        raise SystemExit(f"Refusing to overwrite {output_path} (pass --overwrite, or choose another --out).")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(results)} candidate pairs to {output_path}")
    print("This is a recall/triage list only -- every pair still needs a reasoning")
    print("pass against the sec6a.1 rubric before any cross-reference note is written.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", action="store_true", help="print similarity-score distribution and exit")
    parser.add_argument("--top-k", type=int, default=15, help="neighbors considered per card (default 15)")
    parser.add_argument("--threshold", type=float, default=None, help="minimum cosine similarity to keep a pair")
    parser.add_argument("--dry-run", action="store_true", help="report candidates without writing output")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT,
                        help="output file for the pairs (default: Archive Index/phaseB_candidate_pairs.jsonl; "
                             "a bare name goes in Archive Index/)")
    parser.add_argument("--overwrite", action="store_true", help="allow replacing an existing output file")
    args = parser.parse_args()

    if not EMBEDDINGS_PATH.exists():
        raise SystemExit(f"Embeddings file not found: {EMBEDDINGS_PATH}")

    keys, matrix = load_embeddings()
    sim = cosine_similarity_matrix(matrix)

    if args.stats:
        run_stats(keys, sim)
        return

    if args.threshold is None:
        raise SystemExit("--threshold is required unless --stats is passed. Run --stats first to pick one.")

    out = args.out if args.out.is_absolute() else paths.ARCHIVE_INDEX / args.out
    run_candidates(keys, sim, args.top_k, args.threshold, args.dry_run, out, args.overwrite)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
writings_step1_dedup_check.py

Writings excavation, Step 1: check every extracted candidate against the
LIVE ARCHIVE before anything gets triaged or drafted from it -- the one
structural change this excavation applies that the original LiveJournal/
Day One pipeline never had. That pipeline only ever found duplicates
reactively, after the fact, via a dedicated multi-round investigation once
167 of them had already been written as separate cards (see the Project
Log's 2026-08-29 dedup entries). Here it's cheap to check first: reuses
the exact same local embedding infrastructure Phase B already built and
calibrated (phaseB_generate_embeddings.py / phaseB_find_candidates.py --
Ollama, qwen3-embedding:4b, cosine similarity, no new dependency), just
pointed at a different, smaller population.

Two stages in one script, run in order:

  1. Embed every writings_step0_5_candidates.jsonl row (same batched,
     resumable /api/embed call pattern as phaseB_generate_embeddings.py)
     into writings_step1_embeddings.jsonl. Kept as its OWN file, not
     merged into phaseB_embeddings.jsonl -- these are not live catalog
     cards yet, and mixing an unreviewed candidate population into the
     archive's own resonance-calibration data would contaminate it.

  2. For every Writings embedding, compute cosine similarity against
     every vector in the live archive's phaseB_embeddings.jsonl and keep
     the top 3 matches. Flag anything at or above --threshold as
     likely_duplicate for a human confirm/reject -- default 0.75, a
     starting point informed by but not identical to the 2026-08-29
     investigation's finding that real duplicate pairs there clustered
     >=0.80 (that was diary-fragment-vs-diary-fragment; a finished
     manuscript vs. a catalog card summarizing it is a different kind of
     comparison, so this threshold is a reasonable starting point to
     calibrate against real output, not a proven cutoff for this corpus).

Text truncated to the same 8000-char cap phaseB_generate_embeddings.py
uses, for consistency (embedding a very long play in full buys nothing
extra for similarity purposes and just costs more compute).

Usage:
    python3 writings_step1_dedup_check.py --embed --dry-run
    python3 writings_step1_dedup_check.py --embed
    python3 writings_step1_dedup_check.py --check --threshold 0.75
    python3 writings_step1_dedup_check.py --embed --check --threshold 0.75

Project: Personal Archaeology — Writings/Vlog extraction
Status: done
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BATCHING_DIR = paths.ARCHIVE_INDEX
CANDIDATES_PATH = BATCHING_DIR / "writings_step0_5_candidates.jsonl"
WRITINGS_EMBEDDINGS_PATH = BATCHING_DIR / "writings_step1_embeddings.jsonl"
ARCHIVE_EMBEDDINGS_PATH = BATCHING_DIR / "phaseB_embeddings.jsonl"
DEDUP_FLAGS_PATH = BATCHING_DIR / "writings_step1_dedup_flags.jsonl"

OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"
MAX_CHARS = 8000
BATCH_SIZE_DEFAULT = 8
TOP_N_MATCHES = 3
DEFAULT_THRESHOLD = 0.75


def load_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def embed_batch(texts, retries=3):
    payload = json.dumps({"model": MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"}
    )
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            embeddings = data.get("embeddings")
            if not embeddings or len(embeddings) != len(texts):
                raise ValueError(
                    f"expected {len(texts)} embeddings, got "
                    f"{len(embeddings) if embeddings else 0}"
                )
            return embeddings
        except (urllib.error.URLError, ValueError, json.JSONDecodeError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"embed_batch failed after {retries} attempts: {last_err}")


def do_embed(batch_size, limit, dry_run):
    candidates = load_jsonl(CANDIDATES_PATH)
    if not candidates:
        raise SystemExit(
            f"No candidates found in {CANDIDATES_PATH}\n"
            "Run writings_step0_5_extract_text.py first."
        )

    existing_keys = {r["relative_path"] for r in load_jsonl(WRITINGS_EMBEDDINGS_PATH)}
    todo = [r for r in candidates if r["relative_path"] not in existing_keys]

    print(f"Candidates: {len(candidates)} total, {len(existing_keys)} already embedded, {len(todo)} remaining")

    if limit is not None:
        todo = todo[:limit]
        print(f"--limit applied: embedding {len(todo)} this run.")

    if not todo:
        print("Nothing to embed.")
        return

    if dry_run:
        print("\nDRY RUN -- would embed:")
        for r in todo[:20]:
            print(f"  + {r['relative_path']}")
        if len(todo) > 20:
            print(f"  ... and {len(todo) - 20} more")
        return

    BATCHING_DIR.mkdir(parents=True, exist_ok=True)
    embedded, errors = 0, []
    start = time.time()
    with WRITINGS_EMBEDDINGS_PATH.open("a", encoding="utf-8") as out:
        for i in range(0, len(todo), batch_size):
            batch = todo[i : i + batch_size]
            texts = [r["text"][:MAX_CHARS] for r in batch]
            try:
                vectors = embed_batch(texts)
            except RuntimeError as e:
                for r in batch:
                    errors.append(f"{r['relative_path']}: {e}")
                continue
            for r, vector in zip(batch, vectors):
                out.write(json.dumps({
                    "relative_path": r["relative_path"],
                    "extension": r["extension"],
                    "dim": len(vector),
                    "embedding": vector,
                }, ensure_ascii=False) + "\n")
                embedded += 1
            out.flush()
            elapsed = time.time() - start
            print(f"  {embedded}/{len(todo)} embedded ({elapsed:.0f}s elapsed)", end="\r")

    print()
    print(f"\nEmbedded: {embedded}  ->  {WRITINGS_EMBEDDINGS_PATH}")
    if errors:
        print(f"Errors: {len(errors)}")
        for e in errors[:20]:
            print(f"  ! {e}")


def do_check(threshold, dry_run):
    writings_rows = load_jsonl(WRITINGS_EMBEDDINGS_PATH)
    archive_rows = load_jsonl(ARCHIVE_EMBEDDINGS_PATH)

    if not writings_rows:
        raise SystemExit(f"No embeddings in {WRITINGS_EMBEDDINGS_PATH} -- run --embed first.")
    if not archive_rows:
        raise SystemExit(
            f"No archive embeddings found at {ARCHIVE_EMBEDDINGS_PATH} -- "
            "this should already exist from Phase B; check the path."
        )

    w_keys = [r["relative_path"] for r in writings_rows]
    w_matrix = np.array([r["embedding"] for r in writings_rows], dtype=np.float32)
    a_keys = [r["key"] for r in archive_rows]
    a_matrix = np.array([r["embedding"] for r in archive_rows], dtype=np.float32)

    w_norms = np.linalg.norm(w_matrix, axis=1, keepdims=True)
    w_norms[w_norms == 0] = 1.0
    a_norms = np.linalg.norm(a_matrix, axis=1, keepdims=True)
    a_norms[a_norms == 0] = 1.0
    sim = (w_matrix / w_norms) @ (a_matrix / a_norms).T  # shape (n_writings, n_archive)

    print(f"Writings candidates: {len(w_keys)}")
    print(f"Live archive cards:  {len(a_keys)}")
    print(f"Threshold: {threshold}\n")

    results = []
    for i, w_key in enumerate(w_keys):
        top_idx = np.argsort(-sim[i])[:TOP_N_MATCHES]
        matches = [
            {"archive_key": a_keys[j], "similarity": round(float(sim[i, j]), 4)}
            for j in top_idx
        ]
        best = matches[0]["similarity"] if matches else 0.0
        results.append({
            "relative_path": w_key,
            "best_match_similarity": best,
            "likely_duplicate": best >= threshold,
            "top_matches": matches,
        })

    results.sort(key=lambda r: r["best_match_similarity"], reverse=True)
    flagged = [r for r in results if r["likely_duplicate"]]

    print(f"Flagged as likely_duplicate (>= {threshold}): {len(flagged)} of {len(results)}\n")
    print("Highest-similarity candidates (for a gut-check regardless of threshold):")
    for r in results[:15]:
        flag = "  [FLAGGED]" if r["likely_duplicate"] else ""
        print(f"  {r['best_match_similarity']:.4f}{flag}  {r['relative_path']}")
        print(f"      -> {r['top_matches'][0]['archive_key']}")

    if dry_run:
        print("\nDRY RUN -- nothing written.")
        return

    BATCHING_DIR.mkdir(parents=True, exist_ok=True)
    with DEDUP_FLAGS_PATH.open("w", encoding="utf-8") as out:
        for r in results:
            out.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"\nWrote {len(results)} rows to {DEDUP_FLAGS_PATH}")
    print(f"\n{flagged and len(flagged) or 0} file(s) flagged likely_duplicate -- these need a human")
    print("confirm/reject (does this Writings file match an existing card, or is the")
    print("similarity coincidental?) before Step 2 triage, not an automatic exclusion.")
    print("\nEverything NOT flagged is the real Step 2 triage population.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embed", action="store_true", help="run the embedding stage")
    parser.add_argument("--check", action="store_true", help="run the dedup-comparison stage")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE_DEFAULT)
    parser.add_argument("--limit", type=int, default=None, help="embed stage only: cap candidates processed (smoke testing)")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help=f"check stage only: similarity cutoff for likely_duplicate (default {DEFAULT_THRESHOLD})")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.embed and not args.check:
        raise SystemExit("Pass --embed, --check, or both. See --help.")

    if args.embed:
        print("=== Stage 1: embed ===")
        do_embed(args.batch_size, args.limit, args.dry_run)

    if args.check:
        print("\n=== Stage 2: check against live archive ===")
        do_check(args.threshold, args.dry_run)


if __name__ == "__main__":
    main()

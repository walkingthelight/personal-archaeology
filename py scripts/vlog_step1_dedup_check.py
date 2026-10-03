#!/usr/bin/env python3
"""
vlog_step1_dedup_check.py

Vlog Transcripts excavation, Step 1: check every extracted transcript
against the LIVE ARCHIVE before anything gets triaged or drafted from it.

This is where the "second review" question from the 2026-08-31 audit
gets resolved mechanically rather than by hand: roughly 13-15 of this
corpus's transcripts already produced catalog cards back on 2026-07-10
(confirmed still live, still embedded-eligible, per that audit). Rather
than build a special exclusion list for those specific files, this
script relies on the same universal mechanism used for every other
source (see Excavation Part 2.md's "Step 1 is universal" decision):
embed every candidate and check it against the archive's existing
phaseB_embeddings.jsonl. Anything that matches an already-live card gets
flagged for a human confirm/reject, exactly like any other duplicate --
no vlog-specific logic required.

Two stages, run in order -- identical structure to
writings_step1_dedup_check.py, same Ollama/qwen3-embedding:4b setup
Phase B already calibrated:

  1. Embed every vlog_step0_candidates.jsonl row into
     vlog_step1_embeddings.jsonl. Kept as its own file, not merged into
     phaseB_embeddings.jsonl, since this is an unreviewed candidate
     population, not live catalog cards.

  2. For every vlog embedding, compute cosine similarity against every
     vector in the live archive's phaseB_embeddings.jsonl, keep the top 3
     matches, flag anything >= --threshold (default 0.75, same starting
     point used for Writings) as likely_duplicate for a human
     confirm/reject.

Text truncated to the same 8000-char cap used elsewhere for consistency.

Usage:
    python3 vlog_step1_dedup_check.py --embed --dry-run
    python3 vlog_step1_dedup_check.py --embed
    python3 vlog_step1_dedup_check.py --check --threshold 0.75
    python3 vlog_step1_dedup_check.py --embed --check --threshold 0.75

Project: Personal Archaeology — Writings/Vlog extraction
Status: blocked (waits on the 18 pending Vlog dedup flags)
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BATCHING_DIR = paths.ARCHIVE_INDEX
CANDIDATES_PATH = BATCHING_DIR / "vlog_step0_candidates.jsonl"
VLOG_EMBEDDINGS_PATH = BATCHING_DIR / "vlog_step1_embeddings.jsonl"
ARCHIVE_EMBEDDINGS_PATH = BATCHING_DIR / "phaseB_embeddings.jsonl"
DEDUP_FLAGS_PATH = BATCHING_DIR / "vlog_step1_dedup_flags.jsonl"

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
            "Run vlog_step0_inventory_extract.py first."
        )

    existing_keys = {r["relative_path"] for r in load_jsonl(VLOG_EMBEDDINGS_PATH)}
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
    with VLOG_EMBEDDINGS_PATH.open("a", encoding="utf-8") as out:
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
                    "dim": len(vector),
                    "embedding": vector,
                }, ensure_ascii=False) + "\n")
                embedded += 1
            out.flush()
            elapsed = time.time() - start
            print(f"  {embedded}/{len(todo)} embedded ({elapsed:.0f}s elapsed)", end="\r")

    print()
    print(f"\nEmbedded: {embedded}  ->  {VLOG_EMBEDDINGS_PATH}")
    if errors:
        print(f"Errors: {len(errors)}")
        for e in errors[:20]:
            print(f"  ! {e}")


def do_check(threshold, dry_run):
    vlog_rows = load_jsonl(VLOG_EMBEDDINGS_PATH)
    archive_rows = load_jsonl(ARCHIVE_EMBEDDINGS_PATH)

    if not vlog_rows:
        raise SystemExit(f"No embeddings in {VLOG_EMBEDDINGS_PATH} -- run --embed first.")
    if not archive_rows:
        raise SystemExit(
            f"No archive embeddings found at {ARCHIVE_EMBEDDINGS_PATH} -- "
            "this should already exist from Phase B; check the path."
        )

    v_keys = [r["relative_path"] for r in vlog_rows]
    v_matrix = np.array([r["embedding"] for r in vlog_rows], dtype=np.float32)
    a_keys = [r["key"] for r in archive_rows]
    a_matrix = np.array([r["embedding"] for r in archive_rows], dtype=np.float32)

    v_norms = np.linalg.norm(v_matrix, axis=1, keepdims=True)
    v_norms[v_norms == 0] = 1.0
    a_norms = np.linalg.norm(a_matrix, axis=1, keepdims=True)
    a_norms[a_norms == 0] = 1.0
    sim = (v_matrix / v_norms) @ (a_matrix / a_norms).T  # shape (n_vlog, n_archive)

    print(f"Vlog transcript candidates: {len(v_keys)}")
    print(f"Live archive cards:         {len(a_keys)}")
    print(f"Threshold: {threshold}\n")

    results = []
    for i, v_key in enumerate(v_keys):
        top_idx = np.argsort(-sim[i])[:TOP_N_MATCHES]
        matches = [
            {"archive_key": a_keys[j], "similarity": round(float(sim[i, j]), 4)}
            for j in top_idx
        ]
        best = matches[0]["similarity"] if matches else 0.0
        results.append({
            "relative_path": v_key,
            "best_match_similarity": best,
            "likely_duplicate": best >= threshold,
            "top_matches": matches,
        })

    results.sort(key=lambda r: r["best_match_similarity"], reverse=True)
    flagged = [r for r in results if r["likely_duplicate"]]

    print(f"Flagged as likely_duplicate (>= {threshold}): {len(flagged)} of {len(results)}\n")
    print("Highest-similarity candidates (for a gut-check regardless of threshold):")
    for r in results[:20]:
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
    print(f"\n{len(flagged)} file(s) flagged likely_duplicate -- expected to land mostly on the")
    print("~13-15 transcripts already known to have produced cards on 2026-07-10. Each still")
    print("needs a human confirm/reject (real duplicate vs. coincidental similarity) before")
    print("Step 2 triage, not an automatic exclusion.")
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

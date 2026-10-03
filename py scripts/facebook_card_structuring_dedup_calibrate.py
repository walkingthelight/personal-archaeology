#!/usr/bin/env python3
"""Dedup threshold calibration, per §2(d) of `Facebook Cataloguing — Card
Structuring Pass — Spec for Code.md`. Follows the spec's exact 3-step
procedure rather than guessing a round number:

1. Compute the confirmed "Difficulty Tier" true-positive pair's real
   title+summary embedding similarity (the Facebook draft the pilot
   flagged, `f2510b74-5d49-5431-b854-0c3bdd29ff2d`, and its matching live
   card `Fiction/Speculative & Game Premises/Difficulty Tier (Game Show).md`).
2. Draw a stratified ~40-draft test batch (Fiction/Essay x Buckets A/B/C)
   and record each one's real top-1 similarity against the full
   `phaseB_embeddings.jsonl` index -- the actual noise-floor score, not a
   guessed cutoff.
3. Compare the two ranges and report the numbers -- this script does not
   pick a threshold itself; per the spec, that's a judgment call for
   Desktop if the ranges overlap, or a mechanical "round toward the noise
   floor" if there's a clean gap, made explicit here for a human to confirm
   either way rather than silently baked into a follow-on script.

Usage:
    ./facebook_card_structuring_dedup_calibrate.py

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import json
import re
import urllib.request
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
CATALOG = ARCHIVE / "Catalog"

STRUCTURED_PATH = ARCHIVE_INDEX / "facebook_drafts_structured.jsonl"
TAGS_PATH = ARCHIVE_INDEX / "facebook_tags.jsonl"
EMBEDDINGS_PATH = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
OUT_DIR = ARCHIVE / "Excavation Tools" / "facebook_card_structuring"

OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"

DIFFICULTY_TIER_DRAFT_UID = "f2510b74-5d49-5431-b854-0c3bdd29ff2d"
DIFFICULTY_TIER_CARD_PATH = "Fiction/Speculative & Game Premises/Difficulty Tier (Game Show).md"

SEED = 20260922
TEST_BATCH_SIZE = 40


def embed_batch(texts, retries=3):
    payload = json.dumps({"model": MODEL, "input": texts}).encode("utf-8")
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
            embeddings = data.get("embeddings")
            if not embeddings or len(embeddings) != len(texts):
                raise RuntimeError(f"expected {len(texts)} embeddings, got {len(embeddings) if embeddings else 0}")
            return embeddings
        except Exception as e:
            last_err = e
    raise RuntimeError(f"embed_batch failed after {retries} attempts: {last_err}")


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def card_title_summary(path):
    text = path.read_text(encoding="utf-8")
    h1 = re.search(r"^# (.+)$", text, re.MULTILINE)
    title = h1.group(1).strip() if h1 else path.stem
    summary_m = re.search(r"^## Summary\s*\n(.+?)(?=\n## )", text, re.MULTILINE | re.DOTALL)
    summary = summary_m.group(1).strip() if summary_m else ""
    return title, summary


def stratified_sample(rows, n, rng):
    import random
    buckets = {}
    for r in rows:
        key = (r["category"], r.get("_bucket", "?"))
        buckets.setdefault(key, []).append(r)
    picks = []
    keys = list(buckets.keys())
    per_key = max(1, n // len(keys))
    for k in keys:
        picks.extend(rng.sample(buckets[k], min(per_key, len(buckets[k]))))
    if len(picks) > n:
        picks = rng.sample(picks, n)
    return picks


def main():
    import random

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    structured = load_jsonl(STRUCTURED_PATH)
    tags_by_uid = {r["uid"]: r for r in load_jsonl(TAGS_PATH)}
    for r in structured:
        r["_bucket"] = tags_by_uid.get(r["uid"], {}).get("corpus", "?")

    live_embeddings = load_jsonl(EMBEDDINGS_PATH)
    live_matrix = np.array([e["embedding"] for e in live_embeddings], dtype=np.float32)
    live_matrix = live_matrix / np.linalg.norm(live_matrix, axis=1, keepdims=True)
    live_keys = [e["key"] for e in live_embeddings]

    # --- Step 1: Difficulty Tier ground truth ---
    dt_draft = next(r for r in structured if r["uid"] == DIFFICULTY_TIER_DRAFT_UID)
    dt_draft_text = f"{dt_draft['title']} {dt_draft['summary']}"
    dt_card_path = CATALOG / DIFFICULTY_TIER_CARD_PATH
    dt_card_title, dt_card_summary = card_title_summary(dt_card_path)
    dt_card_text = f"{dt_card_title} {dt_card_summary}"

    dt_embs = embed_batch([dt_draft_text, dt_card_text])
    dt_v1 = np.array(dt_embs[0]) / np.linalg.norm(dt_embs[0])
    dt_v2 = np.array(dt_embs[1]) / np.linalg.norm(dt_embs[1])
    dt_similarity = float(np.dot(dt_v1, dt_v2))
    print(f"=== Step 1: Difficulty Tier ground-truth true positive ===")
    print(f"Draft: {dt_draft['title']!r}")
    print(f"Card:  {dt_card_title!r} ({DIFFICULTY_TIER_CARD_PATH})")
    print(f"Similarity: {dt_similarity:.4f}\n")

    # --- Step 2: stratified 40-draft test batch, real top-1 similarity ---
    rng = random.Random(SEED)
    test_batch = stratified_sample(structured, TEST_BATCH_SIZE, rng)
    print(f"=== Step 2: test batch (n={len(test_batch)}), real top-1 similarity against phaseB_embeddings ===")

    test_texts = [f"{r['title']} {r['summary']}" for r in test_batch]
    test_embs = embed_batch(test_texts)
    test_matrix = np.array(test_embs, dtype=np.float32)
    test_matrix = test_matrix / np.linalg.norm(test_matrix, axis=1, keepdims=True)

    sims = test_matrix @ live_matrix.T  # (n_test, n_live)
    top1_idx = np.argmax(sims, axis=1)
    top1_sim = sims[np.arange(len(test_batch)), top1_idx]

    results = []
    for i, r in enumerate(test_batch):
        results.append({
            "uid": r["uid"], "category": r["category"], "bucket": r["_bucket"], "title": r["title"],
            "top1_similarity": float(top1_sim[i]), "top1_match": live_keys[top1_idx[i]],
        })
    results.sort(key=lambda x: -x["top1_similarity"])
    for res in results:
        print(f"  {res['top1_similarity']:.4f}  [{res['category']}/{res['bucket']}] {res['title']!r} ~ {res['top1_match']}")

    noise_floor_max = max(r["top1_similarity"] for r in results)
    print(f"\nTest batch max top-1 similarity (noise floor): {noise_floor_max:.4f}")

    # --- Step 3: compare ---
    print(f"\n=== Step 3: comparison ===")
    print(f"Difficulty Tier true positive: {dt_similarity:.4f}")
    print(f"Test batch noise-floor max:     {noise_floor_max:.4f}")
    gap = dt_similarity - noise_floor_max
    print(f"Gap: {gap:.4f}")
    if gap > 0.02:
        suggested = noise_floor_max + gap * 0.3  # round toward the noise floor, not the true positive
        print(f"Clean gap found. Suggested threshold (rounded toward noise floor): {suggested:.4f}")
    else:
        print("NO CLEAN GAP -- ranges overlap or are too close. Per spec: stop and report to Desktop before locking anything.")

    report = {
        "difficulty_tier_similarity": dt_similarity,
        "test_batch_results": results,
        "noise_floor_max": noise_floor_max,
        "gap": gap,
    }
    (OUT_DIR / "dedup_calibration_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT_DIR / 'dedup_calibration_report.json'}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Full dedup check for the Card Structuring pass, per spec §2(d). Combines
two signals, not one:

1. **Registry-hash matches (high confidence)** -- found while calibrating
   the embedding threshold: `dayone_facebook_duplicates.jsonl` already
   identifies 2,623 Facebook items (by content hash) that duplicate a Day
   One entry, 1,749 of which already have a live card. The exclusion meant
   to keep these out of the tagging/drafting population
   (`load_already_collected_fb_keys()` in `mint_source_uids.py`) only
   applies to `mint_facebook()` (posts) -- never to `mint_facebook_comments
   ()` -- and even for posts, matches on an exact (content_hash, unix_ts)
   PAIR that a real case proved fragile (a genuine duplicate's two records
   differed by 22 seconds, silently defeating the exact match). Redone here
   as a content-hash-only join (safe for a flag-don't-block check, unlike
   the original exclusion's deliberately conservative pair-match) against
   the full 6,703-unit population: **19 units matched, 15 already carded.**
2. **Embedding similarity (general check)**, per the spec's original
   design -- title+summary embedded via `qwen3-embedding:4b`, compared
   against `phaseB_embeddings.jsonl`, threshold 0.6983 (calibrated in
   `facebook_card_structuring_dedup_calibrate.py`: the confirmed
   "Difficulty Tier" true positive at 0.7466 vs. a corrected noise-floor
   max of 0.6722 -- the raw calibration run's apparent "no clean gap" was
   itself an artifact of signal #1: the highest "noise" sample was actually
   a second real duplicate the registry already knew about, not organic
   noise. Excluded and recalibrated before locking the threshold).

Flag, don't block -- neither signal removes anything from
`facebook_drafts_structured.jsonl` or blocks Card Structuring; this is a
review queue.

Usage:
    ./facebook_card_structuring_dedup_full.py

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import json
import urllib.request
from datetime import datetime
from pathlib import Path

import numpy as np
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"

STRUCTURED_PATH = ARCHIVE_INDEX / "facebook_drafts_structured.jsonl"
SOURCE_UID_INDEX_PATH = ARCHIVE_INDEX / "source_uid_index.jsonl"
DUPLICATES_REGISTRY_PATH = ARCHIVE_INDEX / "dayone_facebook_duplicates.jsonl"
EMBEDDINGS_PATH = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
OUT_PATH = ARCHIVE_INDEX / "facebook_drafts_possible_duplicates.jsonl"

OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"
EMBEDDING_THRESHOLD = 0.6983
EMBED_BATCH_SIZE = 100


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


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


def find_registry_matches(structured):
    registry = {r["facebook_content_hash"]: r for r in load_jsonl(DUPLICATES_REGISTRY_PATH)}
    content_hash_by_uid = {}
    for r in load_jsonl(SOURCE_UID_INDEX_PATH):
        if r.get("corpus") in ("facebook", "facebook_comment"):
            content_hash_by_uid[r["uid"]] = r.get("content_hash")

    matches = {}
    for d in structured:
        ch = content_hash_by_uid.get(d["uid"])
        if ch and ch in registry:
            matches[d["uid"]] = registry[ch]
    return matches


def find_embedding_matches(structured):
    live = load_jsonl(EMBEDDINGS_PATH)
    live_matrix = np.array([e["embedding"] for e in live], dtype=np.float32)
    live_matrix = live_matrix / np.linalg.norm(live_matrix, axis=1, keepdims=True)
    live_keys = [e["key"] for e in live]

    texts = [f"{d['title']} {d['summary']}" for d in structured]
    all_embs = []
    for i in range(0, len(texts), EMBED_BATCH_SIZE):
        chunk = texts[i:i + EMBED_BATCH_SIZE]
        print(f"  embedding {i}-{i+len(chunk)} of {len(texts)}...")
        all_embs.extend(embed_batch(chunk))
    draft_matrix = np.array(all_embs, dtype=np.float32)
    draft_matrix = draft_matrix / np.linalg.norm(draft_matrix, axis=1, keepdims=True)

    sims = draft_matrix @ live_matrix.T
    top1_idx = np.argmax(sims, axis=1)
    top1_sim = sims[np.arange(len(structured)), top1_idx]

    matches = {}
    for i, d in enumerate(structured):
        if top1_sim[i] >= EMBEDDING_THRESHOLD:
            matches[d["uid"]] = {"similarity": float(top1_sim[i]), "matched_key": live_keys[top1_idx[i]]}
    return matches


def main():
    structured = load_jsonl(STRUCTURED_PATH)
    print(f"Checking {len(structured)} structured drafts for possible duplicates...")

    registry_matches = find_registry_matches(structured)
    print(f"\nRegistry-hash matches: {len(registry_matches)}")

    embedding_matches = find_embedding_matches(structured)
    print(f"\nEmbedding matches (threshold {EMBEDDING_THRESHOLD}): {len(embedding_matches)}")

    all_uids = set(registry_matches) | set(embedding_matches)
    rows = []
    for d in structured:
        uid = d["uid"]
        if uid not in all_uids:
            continue
        row = {
            "uid": uid, "card_uid": d["card_uid"], "title": d["title"], "idea_date": d["idea_date"],
            "signals": [],
        }
        if uid in registry_matches:
            reg = registry_matches[uid]
            row["signals"].append({
                "type": "registry_hash", "has_card": reg.get("has_card"), "card_path": reg.get("card_path"),
                "dayone_uuid": reg.get("dayone_uuid"), "dayone_date": reg.get("dayone_date"),
            })
        if uid in embedding_matches:
            em = embedding_matches[uid]
            row["signals"].append({"type": "embedding", "similarity": em["similarity"], "matched_key": em["matched_key"]})
        rows.append(row)

    # sort: registry-confirmed-with-card first (highest confidence), then by embedding similarity descending
    def sort_key(r):
        has_registry_card = any(s["type"] == "registry_hash" and s.get("has_card") for s in r["signals"])
        max_sim = max((s.get("similarity", 0) for s in r["signals"] if s["type"] == "embedding"), default=0)
        return (not has_registry_card, -max_sim)
    rows.sort(key=sort_key)

    print(f"\nTotal flagged (either signal): {len(rows)}")
    both = sum(1 for r in rows if len(r["signals"]) == 2)
    print(f"Confirmed by both signals: {both}")

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()

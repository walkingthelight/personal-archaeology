#!/usr/bin/env python3
"""Consolidates the Self & Psychology sub-label pool via local embeddings,
per `Facebook Cataloguing — Essay Subfolder Classification — Spec for
Code.md` §3a/§4: canonicalization happens post-hoc via semantic clustering
(qwen3-embedding:4b, local Ollama -- same infra as Phase B), not exact
string-match, since a wide-open vocabulary needs synonyms to merge on
meaning ("attachment-relational-psychology" / "attachment-style") not
shared substrings.

Pool: every genuine sub_label from the corrected Call A output
(facebook_essays_subfolder_new.jsonl, subfolder==Self & Psychology) plus
every Call B card still physically in Self & Psychology post-recategorization
(facebook_essays_subfolder_existing.jsonl, cross-checked against the live
folder listing -- a card that got moved out no longer contributes to this
vocabulary). 1,578 raw labels, 58 distinct strings: 1,530 already match one
of the 10 seed terms exactly; 48 are new, and (confirmed by direct count)
every one of those 48 is currently a raw-string singleton.

Clusters the 48 new strings against each other AND against the 10 seed
terms by cosine similarity, so a near-synonym of an existing seed term
merges into it rather than becoming a spurious new candidate. Carlos,
2026-09-20: ignore singletons -- a cluster that still has only 1 total
occurrence after semantic merging (no real convergence, semantic or
otherwise) is dropped from the output entirely, not carried forward as
queue noise. The whole point of running this step is to let genuinely
convergent-but-differently-worded proposals find each other; only what's
left over after that chance is a true singleton.

Threshold calibrated by direct inspection of the actual pairwise similarity
matrix (per house convention: a real number from a real small batch, not
picked cold) -- printed for the record before the cluster cutoff is applied.

Usage:
    ./facebook_essays_sublabel_cluster.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: Ollama (qwen3-embedding:4b)
"""

import json
import urllib.request
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
SELF_PSYCH_DIR = ARCHIVE / "Catalog" / "Essays" / "Self & Psychology"
OUT_DIR = ARCHIVE / "Excavation Tools" / "facebook_essays_subfolder"
CALLB_FULL = OUT_DIR / "full_parsed.jsonl"

OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"

SEED_VOCAB = {
    "adhd-neurodivergence", "attachment-relational-psychology", "shame-guilt-self-worth",
    "body-image-size", "anxiety-emotional-regulation", "grief-loss-processing",
    "identity-self-concept", "dating-singleness-psychology", "addiction-recovery-coping",
    "loneliness-isolation",
}

SIMILARITY_THRESHOLD = 0.80  # calibrated below against the real matrix before use

# A third contamination pattern found in the raw pool (2 occurrences, both
# from Call B cards held back as genuinely ambiguous misfiles -- never
# moved, so they still contribute a sub_label): the model writes the
# literal placeholder "misfile" or "misfile_flag" instead of a real content
# label when it's already decided the card doesn't belong in Self &
# Psychology at all. Not real vocabulary -- excluded from the pool.
GARBAGE_LABELS = {"misfile", "misfile_flag"}


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def build_pool():
    new_rows = load_jsonl(ARCHIVE_INDEX / "facebook_essays_subfolder_new.jsonl")
    existing_rows = load_jsonl(ARCHIVE_INDEX / "facebook_essays_subfolder_existing.jsonl")
    callb_full = [r for r in load_jsonl(CALLB_FULL) if r["call"] == "B"]
    uid_to_filename = {r["uid"]: r.get("filename") for r in callb_full}
    live_filenames = {p.name for p in SELF_PSYCH_DIR.glob("*.md")}

    pool = []
    for r in new_rows:
        if r["subfolder"] == "Self & Psychology" and r["sub_label"] and r["sub_label"] not in GARBAGE_LABELS:
            pool.append(r["sub_label"])
    for r in existing_rows:
        fn = uid_to_filename.get(r["uid"])
        if fn and fn in live_filenames and r["sub_label"] and r["sub_label"] not in GARBAGE_LABELS:
            pool.append(r["sub_label"])
    return pool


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


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return dot / (na * nb)


def union_find_cluster(labels, embeddings, threshold):
    parent = {l: l for l in labels}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    pairs = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            sim = cosine(embeddings[i], embeddings[j])
            pairs.append((labels[i], labels[j], sim))
            if sim >= threshold:
                union(labels[i], labels[j])

    clusters = {}
    for l in labels:
        clusters.setdefault(find(l), []).append(l)
    return clusters, pairs


def main():
    from collections import Counter

    pool = build_pool()
    counts = Counter(pool)
    new_labels = sorted(l for l in counts if l not in SEED_VOCAB)
    print(f"Pool: {len(pool)} raw labels, {len(counts)} distinct, {len(new_labels)} new (non-seed)")

    all_labels = sorted(SEED_VOCAB) + new_labels
    print(f"Embedding {len(all_labels)} distinct label strings via {MODEL}...")
    embeddings = embed_batch(all_labels)
    emb_by_label = dict(zip(all_labels, embeddings))

    clusters, pairs = union_find_cluster(all_labels, [emb_by_label[l] for l in all_labels], SIMILARITY_THRESHOLD)

    print(f"\n=== Similarity matrix calibration (top 20 highest-similarity pairs) ===")
    for a, b, sim in sorted(pairs, key=lambda p: -p[2])[:20]:
        print(f"  {sim:.3f}  {a!r} <-> {b!r}")

    print(f"\n=== Clusters at threshold {SIMILARITY_THRESHOLD} ===")
    promotable, queued, dropped = [], [], []
    for root, members in clusters.items():
        total = sum(counts[m] for m in members)
        seed_members = [m for m in members if m in SEED_VOCAB]
        new_members = [m for m in members if m not in SEED_VOCAB]
        if not new_members:
            continue  # a seed term with no new members merging in -- nothing to report
        if seed_members:
            print(f"  MERGES INTO SEED {seed_members[0]!r} (+{total - counts.get(seed_members[0],0)}): {new_members}")
            continue
        if total >= 3:
            promotable.append({"members": new_members, "total": total})
            print(f"  PROMOTABLE (total={total}): {new_members}")
        elif total == 2:
            queued.append({"members": new_members, "total": total})
            print(f"  QUEUED (total={total}, below 3+ threshold): {new_members}")
        else:
            dropped.append(new_members[0])

    print(f"\nPromotable (3+): {len(promotable)} clusters")
    print(f"Queued (2, below threshold): {len(queued)} clusters")
    print(f"Dropped (true singletons, even after semantic clustering): {len(dropped)}")

    report = {
        "pool_size": len(pool), "distinct_labels": len(counts), "new_label_count": len(new_labels),
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "promotable": promotable, "queued": queued, "dropped_singletons": dropped,
    }
    out_path = OUT_DIR / "sublabel_cluster_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()

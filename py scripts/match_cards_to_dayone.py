#!/usr/bin/env python3
"""
match_cards_to_dayone.py

Carlos placed a fuller Day One export (09-06-2026 JTI Addendum) with entries
through Sept 2026 -- after the last export. The 197 `no-citation` cards were
written by Desktop from conversations and/or Day One entries it was pointed
at, with no citation recorded. This finds which of those cards match a Day
One entry, so a source can be attached.

n-gram matching does NOT work here (a card's Detailed Description is Desktop's
expansion, not a paraphrase -- tested: a known Zealot/Revolt pair scores 0.04
on 4-gram overlap). So this uses SEMANTIC similarity: the same local
Ollama / qwen3-embedding:4b setup Phase B used.

  1. Embed every Day One entry from the addendum journals (dedup by uuid;
     skip trivially short ones)          -> dayone_addendum_embeddings.jsonl
  2. For each no-citation card, cosine its existing phaseB embedding against
     every Day One entry, keep top 3, flag >= --threshold.

Output is candidates for a human confirm/reject -- NOT auto-applied to cards.

Usage:
    python3 match_cards_to_dayone.py --embed
    python3 match_cards_to_dayone.py --match --threshold 0.72
    python3 match_cards_to_dayone.py --embed --match

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

import numpy as np

BASE = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive"
)
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
DAYONE_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Raw Source Data/DayOne"
)
ADDENDUM = DAYONE_DIR / (DAYONE_DIR / "CURRENT_EXPORT.txt").read_text().strip()
CARD_EMB = JTI / "phaseB_embeddings.jsonl"
SRR = JTI / "source_resolvability_report.json"
DO_EMB = JTI / "dayone_addendum_embeddings.jsonl"
OUT = JTI / "nocitation_dayone_match_candidates.jsonl"

OLLAMA = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"
MAX_CHARS = 4000          # first ~4k chars is plenty for a similarity signal
MIN_WORDS = 25
BATCH = 24


def norm_do(s):
    return re.sub(r"\\([.\-()!\[\]'\"])", r"\1", s or "")


def embed_batch(texts, retries=3):
    payload = json.dumps({"model": MODEL, "input": texts}).encode()
    req = urllib.request.Request(OLLAMA, data=payload,
                                 headers={"Content-Type": "application/json"})
    for a in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())["embeddings"]
        except Exception as e:
            if a == retries - 1:
                raise
            time.sleep(2 * (a + 1))


def load_jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] \
        if p.exists() else []


# Per Carlos (2026-09-06): the no-citation cards were authored by Desktop from
# the "Just The Ideas" journal (done) and, for the rest, the "Musings" journal
# limited to post-2026-07-01 entries.
IDEA_JOURNALS = {"Just The Ideas, sir.", "Musings"}


def do_embed(all_journals=False, journals=None, since=None):
    want = set(journals) if journals else IDEA_JOURNALS
    entries, seen = [], set()
    for jf in sorted(ADDENDUM.glob("*.json")):
        if not all_journals and jf.stem not in want:
            continue
        d = json.loads(jf.read_text(encoding="utf-8"))
        for e in d.get("entries", []):
            u = (e.get("uuid") or "").upper()
            if not u or u in seen:
                continue
            date = (e.get("creationDate") or "")[:10]
            if since and date < since:
                continue
            txt = norm_do(e.get("text") or "").strip()
            if len(txt.split()) < MIN_WORDS:
                continue
            seen.add(u)
            entries.append({"uuid": u, "journal": jf.stem, "date": date, "text": txt})
    done = {r["uuid"] for r in load_jsonl(DO_EMB)}
    todo = [e for e in entries if e["uuid"] not in done]
    print(f"Day One entries (>= {MIN_WORDS} words, deduped): {len(entries)}; "
          f"{len(done)} embedded, {len(todo)} to go")
    with DO_EMB.open("a", encoding="utf-8") as out:
        for i in range(0, len(todo), BATCH):
            b = todo[i:i + BATCH]
            vs = embed_batch([e["text"][:MAX_CHARS] for e in b])
            for e, v in zip(b, vs):
                out.write(json.dumps({**{k: e[k] for k in ("uuid", "journal", "date")},
                                      "embedding": v}, ensure_ascii=False) + "\n")
            out.flush()
            print(f"  {min(i+BATCH, len(todo))}/{len(todo)}", end="\r")
    print("\nembedded.")


def do_match(threshold, journal_filter=None):
    srr = json.loads(SRR.read_text(encoding="utf-8"))
    targets = {r["card_path"] for r in srr["per_card"] if r["bucket"] == "no-citation"}
    # already-resolved by an earlier apply pass -> drop from the target set
    resolved = set()
    for r in srr["per_card"]:
        p = IDEAS / r["card_path"]
        if p.exists() and "| dayone | whole | matched to `Just The Ideas" in p.read_text(encoding="utf-8"):
            resolved.add(r["card_path"])
    targets -= resolved
    card_emb = {r["key"]: r["embedding"] for r in load_jsonl(CARD_EMB) if r["key"] in targets}
    do_rows = [r for r in load_jsonl(DO_EMB) if journal_filter is None or r["journal"] in journal_filter]
    if not do_rows:
        raise SystemExit("run --embed first")
    print(f"(excluding {len(resolved)} already-resolved cards)")

    print(f"no-citation cards with an embedding: {len(card_emb)} / {len(targets)}")
    print(f"Day One entries embedded: {len(do_rows)}")

    dm = np.array([r["embedding"] for r in do_rows], dtype=np.float32)
    dm /= np.linalg.norm(dm, axis=1, keepdims=True)

    hits = []
    for path, ce in sorted(card_emb.items()):
        v = np.array(ce, dtype=np.float32)
        v /= np.linalg.norm(v)
        sims = dm @ v
        top = np.argsort(-sims)[:3]
        best = float(sims[top[0]])
        rec = {"card_path": path, "best_similarity": round(best, 4),
               "matches": [{"uuid": do_rows[j]["uuid"], "journal": do_rows[j]["journal"],
                            "date": do_rows[j]["date"], "similarity": round(float(sims[j]), 4)}
                           for j in top]}
        hits.append(rec)

    hits.sort(key=lambda r: -r["best_similarity"])
    flagged = [h for h in hits if h["best_similarity"] >= threshold]
    tag = "_" + "_".join(sorted(j.split(",")[0].replace(" ", "") for j in journal_filter)) \
        if journal_filter else ""
    outp = OUT.with_name(OUT.stem + tag + OUT.suffix)
    with outp.open("w", encoding="utf-8") as f:
        for h in hits:
            f.write(json.dumps(h, ensure_ascii=False) + "\n")
    globals()["_last_out"] = outp

    print(f"\n>= {threshold}: {len(flagged)} of {len(hits)} no-citation cards have a "
          f"candidate Day One source\n")
    for h in flagged:
        m = h["matches"][0]
        print(f"  {h['best_similarity']:.3f}  {h['card_path'].split('/')[-1][:46]:48}"
              f" -> {m['journal'][:22]:24} {m['date']}  {m['uuid'][:12]}")
    print(f"\nall {len(hits)} ranked -> {outp}")
    print("These are CANDIDATES for a human confirm/reject, not auto-applied.")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--all", action="store_true", help="embed diary journals too")
    ap.add_argument("--match", action="store_true")
    ap.add_argument("--journal", action="append",
                    help="restrict embed+match to this journal (repeatable)")
    ap.add_argument("--since", help="embed only entries on/after this YYYY-MM-DD")
    ap.add_argument("--threshold", type=float, default=0.72)
    a = ap.parse_args()
    if not (a.embed or a.match):
        raise SystemExit("pass --embed and/or --match")
    jf = set(a.journal) if a.journal else None
    if a.embed:
        do_embed(a.all, journals=a.journal, since=a.since)
    if a.match:
        do_match(a.threshold, journal_filter=jf)


if __name__ == "__main__":
    main()

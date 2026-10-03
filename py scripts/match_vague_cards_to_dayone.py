#!/usr/bin/env python3
"""
match_vague_cards_to_dayone.py

The 39 "vague" residual no-citation cards (from bold_source_recovery_report.json)
carry a rough period — "journal, Aug 2022", "dictated note Jan 2022" — but no
id/exact date. They are almost all 2021–2025, i.e. the **Day One** era, not
LiveJournal (LJ trails off ~2010). So this matches them semantically against
Day One, windowed to each card's hinted month ± WINDOW_DAYS to keep the embed
small and precision high.

Reuses `match_cards_to_dayone.py`'s embeddings file. Ollama qwen3-embedding:4b,
each card's existing phaseB vector.

Usage:
    python3 match_vague_cards_to_dayone.py --embed
    python3 match_vague_cards_to_dayone.py --match --threshold 0.72
    python3 match_vague_cards_to_dayone.py --embed --match

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import argparse
import json
import re
import time
import urllib.request
from datetime import date, timedelta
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
DO_EMB = JTI / "dayone_addendum_embeddings.jsonl"
RECOVERY = JTI / "bold_source_recovery_report.json"
OUT = JTI / "vague_cards_dayone_candidates.jsonl"

OLLAMA = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"
MAX_CHARS = 4000
MIN_WORDS = 20
BATCH = 24
WINDOW_DAYS = 75

MONTHS = {m: i for i, m in enumerate(
    ["", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
     "nov", "dec"])}


def norm_do(s):
    return re.sub(r"\\([.\-()!\[\]'\"#])", r"\1", s or "")


def load_jsonl(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] \
        if p.exists() else []


def embed_batch(texts, retries=3):
    payload = json.dumps({"model": MODEL, "input": texts}).encode()
    req = urllib.request.Request(OLLAMA, data=payload,
                                 headers={"Content-Type": "application/json"})
    for a in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())["embeddings"]
        except Exception:
            if a == retries - 1:
                raise
            time.sleep(2 * (a + 1))


def vague_cards():
    d = json.loads(RECOVERY.read_text(encoding="utf-8"))
    out = []
    for r in d["residual"]:
        if r["bucket"] not in ("vague", "no-marker", "lj-date-only",
                               "dayone-nodate", "dayone-date-ambiguous"):
            continue
        line = r["line"]
        m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
                      r"(20\d\d)\b", line, re.I)
        y = re.search(r"\b(20\d\d)\b", line)
        if m:
            mo, yr = MONTHS[m.group(1).lower()], int(m.group(2))
            centre = date(yr, mo, 15)
            lo = (centre - timedelta(days=WINDOW_DAYS)).isoformat()
            hi = (centre + timedelta(days=WINDOW_DAYS)).isoformat()
        elif y:
            lo, hi = f"{y.group(1)}-01-01", f"{y.group(1)}-12-31"
        else:
            lo, hi = "2021-01-01", "2026-12-31"
        out.append({"card": r["card"], "line": line[:200], "lo": lo, "hi": hi})
    return out


def all_do_entries():
    seen, entries = set(), {}
    for jf in ADDENDUM.glob("*.json"):
        for e in json.loads(jf.read_text(encoding="utf-8")).get("entries", []):
            u = (e.get("uuid") or "").upper()
            if not u or u in seen:
                continue
            seen.add(u)
            txt = norm_do(e.get("text") or "").strip()
            if len(txt.split()) < MIN_WORDS:
                continue
            entries[u] = {"uuid": u, "journal": jf.stem,
                          "date": (e.get("creationDate") or "")[:10], "text": txt}
    return entries


def do_embed(cards):
    entries = all_do_entries()
    windows = [(c["lo"], c["hi"]) for c in cards]
    need = {u: e for u, e in entries.items()
            if any(lo <= e["date"] <= hi for lo, hi in windows)}
    done = {r["uuid"] for r in load_jsonl(DO_EMB)}
    todo = [e for u, e in need.items() if u not in done]
    print(f"entries in the union of card windows: {len(need)}; "
          f"{len(need) - len(todo)} embedded, {len(todo)} to go")
    with DO_EMB.open("a", encoding="utf-8") as out:
        for i in range(0, len(todo), BATCH):
            b = todo[i:i + BATCH]
            vs = embed_batch([e["text"][:MAX_CHARS] for e in b])
            for e, v in zip(b, vs):
                out.write(json.dumps({k: e[k] for k in ("uuid", "journal", "date")}
                                     | {"embedding": v}, ensure_ascii=False) + "\n")
            out.flush()
            print(f"  {min(i + BATCH, len(todo))}/{len(todo)}", end="\r")
    print("\nembedded.")


def do_match(cards, threshold):
    do_rows = load_jsonl(DO_EMB)
    by_uuid = {r["uuid"]: r for r in do_rows}
    card_emb = {r["key"]: r["embedding"] for r in load_jsonl(CARD_EMB)}

    hits = []
    for c in cards:
        ce = card_emb.get(c["card"])
        if ce is None:
            hits.append({**c, "best": None, "note": "no phaseB embedding for this card"})
            continue
        v = np.array(ce, dtype=np.float32)
        v /= np.linalg.norm(v)
        pool = [r for r in do_rows if c["lo"] <= r["date"] <= c["hi"]]
        if not pool:
            hits.append({**c, "best": None, "note": "no Day One entries embedded in window"})
            continue
        dm = np.array([r["embedding"] for r in pool], dtype=np.float32)
        dm /= np.linalg.norm(dm, axis=1, keepdims=True)
        sims = dm @ v
        top = np.argsort(-sims)[:3]
        hits.append({**c, "best": round(float(sims[top[0]]), 4),
                     "matches": [{"uuid": pool[j]["uuid"], "journal": pool[j]["journal"],
                                  "date": pool[j]["date"],
                                  "similarity": round(float(sims[j]), 4)} for j in top]})

    hits.sort(key=lambda h: -(h["best"] or 0))
    with OUT.open("w", encoding="utf-8") as f:
        for h in hits:
            f.write(json.dumps(h, ensure_ascii=False) + "\n")

    flagged = [h for h in hits if h["best"] and h["best"] >= threshold]
    print(f"\n>= {threshold}: {len(flagged)} of {len(cards)} vague cards have a candidate\n")
    for h in hits:
        if h["best"] is None:
            print(f"  --    {h['card'].split('/')[-1][:44]:46}  ({h['note']})")
            continue
        m = h["matches"][0]
        flag = " <<" if h["best"] >= threshold else ""
        print(f"  {h['best']:.3f}  {h['card'].split('/')[-1][:44]:46} -> "
              f"{m['journal'][:20]:22} {m['date']}  {m['uuid'][:10]}{flag}")
    print(f"\nall ranked -> {OUT}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--match", action="store_true")
    ap.add_argument("--threshold", type=float, default=0.72)
    a = ap.parse_args()
    if not (a.embed or a.match):
        raise SystemExit("pass --embed and/or --match")
    cards = vague_cards()
    print(f"residual cards to place: {len(cards)}")
    if a.embed:
        do_embed(cards)
    if a.match:
        do_match(cards, a.threshold)


if __name__ == "__main__":
    main()

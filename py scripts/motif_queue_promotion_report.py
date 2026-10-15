#!/usr/bin/env python3
"""
motif_queue_promotion_report.py

Evidence for Carlos's post-prototype decision on promoting queued motif terms
(Tagging and Resonance Prep — Spec for Code, Part 2). Read-only: nothing is promoted and the
queue is not touched.

Reconciles the figures quoted in the decisions brief against the queue first (4,308 distinct
motif terms; 7 with 3+ distinct proposing cards, of which 3 are already in use as motifs and
4 never were promoted) and stops, writing nothing, if any differs. A proposing card is
counted once however many times it proposed the term; "distinct" is by queue key, and the
report also resolves each key to a live card via tags_index_reconcile_coverage.json (a key
that never resolved is reported as such, because it can make a term's live-card count
lower than its proposer count).

For each never-promoted term: its proposers (card_uid, path, title, subfolder) and the 3
nearest in-use motifs by cosine similarity of the term strings, embedded with the local
qwen3-embedding:4b (hyphens read as spaces). For the already-in-use terms: which motif
they match.

Output: Archive Index/motif_queue_promotion_candidates_<date>.md

Usage:
    python3 motif_queue_promotion_report.py
    python3 motif_queue_promotion_report.py --no-embed     # skip Ollama; omit nearest-motif lists

Project: Personal Archaeology — tagging prep (2026-10)
Status: done (re-runnable; per-term heading also reports distinct source-uids, Addendum 5 E5)
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""
import argparse
import datetime as dt
import json
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, paths  # noqa: E402
from pa import motif_vocab  # noqa: E402

AI = paths.ARCHIVE_INDEX
QUEUE = AI / "tag_candidates_queue.json"
TAGS = AI / "tags_index_reconciled.json"
COVERAGE = AI / "tags_index_reconcile_coverage.json"
CARD_UIDS = paths.CARD_UID_INDEX
OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
EMBED_MODEL = "qwen3-embedding:4b"

EXPECTED = {"distinct_terms": 4308, "ge3": 7, "in_use": 3, "never_promoted": 4}


def embed(texts):
    payload = json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        vecs = np.array(json.load(resp)["embeddings"], dtype=np.float32)
    return vecs / np.linalg.norm(vecs, axis=1, keepdims=True)


def term_text(term):
    return term.replace("-", " ")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-embed", action="store_true")
    args = ap.parse_args()

    queue = json.loads(QUEUE.read_text(encoding="utf-8"))["motif_candidates"]
    tags = json.loads(TAGS.read_text(encoding="utf-8"))
    in_use = sorted({m for e in tags.values() for m in e["motifs"]})

    proposers = defaultdict(set)
    for r in queue:
        proposers[r["term"]].add(r["proposed_by"])
    ge3 = {t: ks for t, ks in proposers.items() if len(ks) >= 3}
    ge3_in_use = sorted(t for t in ge3 if t in in_use)
    ge3_never = sorted(t for t in ge3 if t not in in_use)
    actual = {"distinct_terms": len(proposers), "ge3": len(ge3), "in_use": len(ge3_in_use),
              "never_promoted": len(ge3_never)}
    print("reconciliation:", actual, "expected:", EXPECTED)
    if actual != EXPECTED:
        raise SystemExit(f"STOP: figures differ from the decisions brief. expected {EXPECTED}, found {actual}. "
                         "Nothing written; report to Carlos.")

    coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))["detail"]
    resolved = {r["tags_index_key"]: r["resolved_path"] for r in coverage["resolved"]}
    unresolved = {r["tags_index_key"]: r["reason"] for r in coverage["unresolved"]}
    path_to_uid = {}
    for line in CARD_UIDS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            path_to_uid[r["path"]] = r["uid"]

    def describe(key):
        path = resolved.get(key)
        if path is None:
            return {"key": key, "path": None, "uid": None, "title": None, "subfolder": None,
                    "note": unresolved.get(key, "key not in coverage report")}
        card = paths.CATALOG / path
        title = cardtext.parse_card(card.read_text(encoding="utf-8"))["title"] if card.exists() else None
        return {"key": key, "path": path, "uid": path_to_uid.get(path), "title": title,
                "subfolder": "/".join(path.split("/")[:2]), "note": "" if card.exists() else "file missing"}

    nearest = {}
    if not args.no_embed:
        vecs = embed([term_text(t) for t in in_use + ge3_never])
        use_v, cand_v = vecs[: len(in_use)], vecs[len(in_use):]
        for i, term in enumerate(ge3_never):
            sims = use_v @ cand_v[i]
            top = np.argsort(-sims)[:3]
            nearest[term] = [(in_use[j], float(sims[j])) for j in top]

    today = dt.date.today().isoformat()
    L = [f"# Queued motif terms with 3+ proposers — promotion evidence ({today})", "",
         "**By:** Claude Code (Tagging and Resonance Prep, Part 2). Read-only; nothing promoted, queue untouched.", "",
         "## Reconciliation", "",
         "| Figure | Brief | Found |", "|---|---|---|",
         f"| Distinct queued motif terms | {EXPECTED['distinct_terms']:,} | {actual['distinct_terms']:,} |",
         f"| Terms with 3+ distinct proposing cards | {EXPECTED['ge3']} | {actual['ge3']} |",
         f"| …already in use as motifs | {EXPECTED['in_use']} | {actual['in_use']} |",
         f"| …never promoted | {EXPECTED['never_promoted']} | {actual['never_promoted']} |", "",
         "All figures match. Proposers are counted by distinct queue key (a card proposing a term twice counts once). "
         f"The queue holds {len(queue):,} proposals, all dated 2026-08-22. Queue keys are pre-reconcile ids "
         "(post ids and hex ids), resolved to live cards below through `tags_index_reconcile_coverage.json`.", "",
         "## The 4 never-promoted terms", ""]
    for term in ge3_never:
        infos = [describe(k) for k in sorted(ge3[term])]
        live = {i["path"] for i in infos if i["path"]}
        n_sources, n_unres = motif_vocab.distinct_sources(
            [(i["uid"], cardtext.source_uids((paths.CATALOG / i["path"]).read_text(encoding="utf-8")))
             for i in infos if i["path"] and (paths.CATALOG / i["path"]).exists()])
        L += [f"### `{term}` — {len(ge3[term])} distinct proposing keys, {len(live)} distinct live cards, "
              f"{n_sources} distinct source-uids", ""]
        if n_sources != len(live):
            L += [f"**Distinct sources differ from live cards:** {len(live)} cards share {n_sources} source-uids"
                  + (f" ({n_unres} card(s) with an unresolved source count as their own)." if n_unres else "."), ""]
        L += ["| Queue key | card_uid | Path | Title | Subfolder |", "|---|---|---|---|---|"]
        for i in infos:
            if i["path"]:
                L.append(f"| `{i['key']}` | `{i['uid']}` | {i['path']} | {i['title']} | {i['subfolder']} |")
            else:
                L.append(f"| `{i['key']}` | — | **unresolved** | — | — |")
        for i in infos:
            if not i["path"]:
                L += ["", f"*Unresolved key `{i['key']}`:* {i['note']}"]
        if len(live) < len(ge3[term]):
            L += ["", f"**Note:** only {len(live)} live cards back this term, below the 3-proposer rule once "
                  "unresolved keys are discounted."]
        if term in nearest:
            L += ["", "Nearest in-use motifs (cosine, term strings, qwen3-embedding:4b):", ""]
            L += [f"- `{m}` — {s:.3f}" for m, s in nearest[term]]
        L.append("")
    L += ["## The 3 already in use (3+ proposers, already in the vocabulary)", "",
          "| Term | Distinct proposing keys | Matches motif |", "|---|---|---|"]
    for term in ge3_in_use:
        L.append(f"| `{term}` | {len(ge3[term])} | `{term}` (exact string, already carried by "
                 f"{sum(1 for e in tags.values() if term in e['motifs'])} tagged cards) |")
    L += ["", "## Not covered", "", "- Person candidates (deferred to the dedicated person-disambiguation pass).",
          "- No promotion, no queue edit."]

    out = AI / f"motif_queue_promotion_candidates_{today}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()

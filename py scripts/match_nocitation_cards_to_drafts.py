#!/usr/bin/env python3
"""
match_nocitation_cards_to_drafts.py

Tests Carlos's hypothesis (2026-09-06): the cards we can't resolve a source
for (the ~197 `no-citation` bucket from tag_source_resolvability.py) should
match up with drafts we know we made -- i.e. a card was printed from a Batch
API draft record but the source line got lost, and the draft record still
holds the source id.

Mechanism: step2_print_cards.py copies a draft's `detailed_description`
VERBATIM into the printed card's Detailed Description. So a card printed
from a draft has near-identical description text. This script fingerprints
every draft description and every no-citation (and, optionally, every 601)
card description and looks for that near-identical match -- ignoring titles
entirely, since a rename is exactly what would have hidden the link.

Draft sources: essay_drafts.json (1,053), dtc_drafts.json (2,585),
fiction_worthy_summaries.json (609).

Usage:
    python3 match_nocitation_cards_to_drafts.py
    python3 match_nocitation_cards_to_drafts.py --all-601   # not just no-citation
    python3 match_nocitation_cards_to_drafts.py --report

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import difflib
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
SRR = JTI / "source_resolvability_report.json"
OUT = JTI / "nocitation_draft_match_report.json"

DRAFT_FILES = ["essay_drafts.json", "dtc_drafts.json", "fiction_worthy_summaries.json"]


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower())).strip()


def shingles(txt, k=4):
    w = txt.split()
    return {" ".join(w[i:i + k]) for i in range(len(w) - k + 1)}


def src_id(r):
    if r.get("comment_id"):
        return f"c{r['comment_id']}"
    for k in ("post_id", "key"):
        if r.get(k) not in (None, ""):
            return str(r[k])
    return None


def card_description(text):
    m = re.search(r"##\s+(?:Detailed Description|Description)\s*\n(.+?)(?:\n##\s|\Z)",
                  text, re.S)
    if not m:
        return ""
    body = m.group(1)
    # drop the leading "**Source material (...):**" / "*Source: ...*" line
    body = re.sub(r"^\s*\*\*Source material[^\n]*\n", "", body)
    body = re.sub(r"^\s*\*Source:[^\n]*\n", "", body)
    return body.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all-601", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    srr = json.loads(SRR.read_text(encoding="utf-8"))
    if args.all_601:
        targets = [(r["card_path"], r["bucket"]) for r in srr["per_card"]]
    else:
        targets = [(r["card_path"], r["bucket"]) for r in srr["per_card"]
                   if r["bucket"] == "no-citation"]
    print(f"target cards: {len(targets)}  ({'all 601' if args.all_601 else 'no-citation only'})")

    # index every draft's description
    drafts = []
    for f in DRAFT_FILES:
        for r in json.loads((JTI / f).read_text(encoding="utf-8")):
            dd = norm(r.get("detailed_description") or "")
            if len(dd.split()) < 20:
                continue
            drafts.append({
                "file": f, "source_id": src_id(r),
                "source_type": r.get("source", "livejournal"),
                "date": (r.get("date") or "")[:10],
                "title": r.get("title"),
                "dd_norm": dd, "dd_head": " ".join(dd.split()[:40]),
                "shingles": shingles(dd),
            })
    print(f"draft descriptions indexed: {len(drafts)}")

    # crude inverted index on the first 40 words to prune before difflib
    head_index = {}
    for i, d in enumerate(drafts):
        for sh in list(d["shingles"])[:0]:
            pass
    results = []
    for path, bucket in targets:
        ctext = (IDEAS / path).read_text(encoding="utf-8", errors="replace")
        cdd = norm(card_description(ctext))
        if len(cdd.split()) < 20:
            results.append({"card_path": path, "bucket": bucket,
                            "best": None, "reason": "card description too short"})
            continue
        c_sh = shingles(cdd)
        c_head = " ".join(cdd.split()[:40])
        # rank drafts by shingle overlap first
        scored = []
        for d in drafts:
            inter = len(c_sh & d["shingles"])
            if inter < 3:
                continue
            jac = inter / (len(c_sh | d["shingles"]) or 1)
            scored.append((jac, d))
        scored.sort(key=lambda x: -x[0])
        best = None
        for jac, d in scored[:5]:
            ratio = difflib.SequenceMatcher(None, cdd[:1500], d["dd_norm"][:1500]).ratio()
            head_ratio = difflib.SequenceMatcher(None, c_head, d["dd_head"]).ratio()
            combined = max(jac, ratio)
            if best is None or combined > best["score"]:
                best = {"score": round(combined, 3), "jaccard": round(jac, 3),
                        "ratio": round(ratio, 3), "head_ratio": round(head_ratio, 3),
                        "source_id": d["source_id"], "source_type": d["source_type"],
                        "date": d["date"], "draft_file": d["file"],
                        "draft_title": d["title"]}
        results.append({"card_path": path, "bucket": bucket, "best": best})

    strong = [r for r in results if r["best"] and r["best"]["score"] >= 0.60]
    medium = [r for r in results if r["best"] and 0.40 <= r["best"]["score"] < 0.60]
    none_ = [r for r in results if not r["best"] or r["best"]["score"] < 0.40]

    print(f"\n{'=' * 70}")
    print(f"STRONG draft match (>=0.60): {len(strong)}   <- source recoverable")
    for r in strong:
        b = r["best"]
        print(f"  {r['card_path']}")
        print(f"     -> {b['source_type']} {b['source_id']} ({b['date']})  "
              f"score {b['score']}  draft:'{b['draft_title']}'")
    print(f"\nMEDIUM / uncertain (0.40-0.60): {len(medium)}")
    for r in medium:
        b = r["best"]
        print(f"  {r['card_path']}  -> {b['source_type']} {b['source_id']} "
              f"score {b['score']} (jac {b['jaccard']}, ratio {b['ratio']})")
    print(f"\nNO usable draft match (<0.40): {len(none_)}")

    if args.report:
        OUT.write_text(json.dumps({
            "targets": len(targets), "strong": strong, "medium": medium,
            "no_match_count": len(none_),
            "no_match": [r["card_path"] for r in none_],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()

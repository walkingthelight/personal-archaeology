#!/usr/bin/env python3
"""
vlog_resonance_registry.py

Turn the model's vlog resonance verdicts (`Archive Index/vlog_resonance/vlog_resonance_parsed.json`) into the
vlog resonance registry (`Archive Index/vlog_resonance_registry.jsonl`), applying the rules Carlos agreed on
2026-11-30 after the read-through of 40 confirms:

  kept      verified confirms with high or medium confidence;
            a quote outside the 8-50 word band is accepted when it is 4 to 100 words (Carlos, 2026-11-30: no word-count
            audit; hold only quotes 2-4x beyond the limit) (`repaired: length-accepted`);
            near-identical quotes (the same language turning up in two items) are KEPT as "recurs", also for an idea
            card: not a resonance, but recurrence is a data point worth keeping (`note: near-identical wording`);
            a hand correction in `vlog_resonance/vlog_resonance_overrides.json` (custom_id -> quote_a, quote_b, note)
            replaces the model's quotes when they then verify (`repaired: manual`);
            a confirm whose two quotes were only in the wrong order is repaired by swapping them and kept when
            the swapped quotes then verify (`repaired: swapped-quotes`)
            a quote the model altered (a word dropped or added, a quotation mark) is replaced by the text's own words
            when a passage of the text matches at 90% or better and the change does not flip a negation
            (`repaired: snapped-quote`); identical quotes in two items (the same sentence in both texts) are kept
            as "recurs" like near-identical ones;
            when exactly one side's quote still cannot be found, that side shows [Quote Not Found] and the link is kept
            (`repaired: quote-not-found`; both sides missing stays held);
  held      low confidence (`low-confidence`);
            a part-card pair where the idea card already cites the passage's own vlog (`same-source`);
            every other quote failure stays out (`quote-failure:<class>`)
  relation  part-part  ->  "recurs"     (the same claim returning across vlogs, usually one long processing arc;
                                         not an independent arrival at the same claim)
            part-card  ->  "resonates"  (a vlog passage that orbits an existing Essays / Fiction idea card)

Rejects are not recorded. Nothing is written into any card; the cards' Resonance sections stay "Not yet run."
until Carlos approves this registry. Dry run (counts only) unless --apply. No API call.

Usage:
    python3 "py scripts/vlog_resonance_registry.py"
    python3 "py scripts/vlog_resonance_registry.py" --apply

Project: Personal Archaeology — resonance (Journaling)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only (no API call; imports pa.passes.vlog_resonance, which uses ANTHROPIC_API_KEY only to submit and fetch)
"""
import argparse
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402
from pa.passes import resonance_quotes as rq  # noqa: E402
from pa.passes import vlog_resonance as vr  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402

OUT = paths.ARCHIVE_INDEX / "vlog_resonance_registry.jsonl"
NEAR_IDENTICAL = 0.85
LEN_LOW, LEN_HIGH = 4, 100
NOT_FOUND = "[Quote Not Found]"
OVERRIDES = paths.ARCHIVE_INDEX / "vlog_resonance" / "vlog_resonance_overrides.json"


def quote_similarity(a, b):
    return difflib.SequenceMatcher(None, rq.normalize_quote(a), rq.normalize_quote(b)).ratio()


def snap_quote(q, text):
    """The text's own words for a quote the model altered, or None (no passage at 90%, or a negation changed)."""
    w = vs.nearest_window(q, text, 0.9)
    return w if w and vs._neg(w) == vs._neg(q) else None


def try_snap(qa, qb, texts):
    """-> (qa, qb) with each altered quote replaced by the text's own words, or None when one cannot be."""
    out = []
    for q, t in zip((qa, qb), texts):
        if rq.contains(t, q):
            out.append(q)
            continue
        w = snap_quote(q, t)
        if w is None:
            return None
        out.append(w)
    return tuple(out)


def decide(rec, texts, card_cites_own_vlog):
    """-> (status, reason, quote_a, quote_b, repaired). `texts` are the two sent texts in member order."""
    qa, qb, repaired = rec["quote_a"], rec["quote_b"], None
    cls = rec["classification"]
    if cls == "invalid-length" and all(LEN_LOW <= rq.word_count(rq.normalize_quote(q)) <= LEN_HIGH for q in (qa, qb)):
        cls, repaired = "verified", "length-accepted"
    if cls == "quotes-swapped":
        if rq.classify(qb, qa, texts[0], texts[1])["classification"] == "verified":
            qa, qb, repaired, cls = qb, qa, "swapped-quotes", "verified"
    if cls == "identical-quotes" and all(rq.contains(t, qa) for t in texts):
        cls = "verified"             # the same sentence stands in both items: recurrence, kept below as "recurs"
    elif cls in ("quote-unverified", "invalid-length", "quotes-swapped"):
        fixed = try_snap(qa, qb, texts)
        if fixed and rq.classify(fixed[0], fixed[1], texts[0], texts[1])["classification"] in ("verified", "identical-quotes"):
            qa, qb, repaired, cls = fixed[0], fixed[1], "snapped-quote", "verified"
    if cls in ("quote-unverified", "identical-quotes"):
        # one side's quote cannot be found even after snapping: show [Quote Not Found] there (Carlos, 2026-11-30)
        ok = [rq.contains(t, q) for q, t in zip((qa, qb), texts)]
        if sum(ok) == 1:
            qa, qb = (qa if ok[0] else NOT_FOUND), (qb if ok[1] else NOT_FOUND)
            cls, repaired = "verified", "quote-not-found"
    if cls != "verified":
        return "held", f"quote-failure:{cls}", qa, qb, None
    if rec["confidence"] == "low":
        return "held", "low-confidence", qa, qb, repaired
    if card_cites_own_vlog:
        return "held", "same-source", qa, qb, repaired
    if NOT_FOUND not in (qa, qb) and quote_similarity(qa, qb) >= NEAR_IDENTICAL:
        return "kept", "near-identical", qa, qb, repaired
    return "kept", None, qa, qb, repaired


def card_sources(path, cache):
    if path not in cache:
        text = (paths.CATALOG / path).read_text(encoding="utf-8")
        cache[path] = set(re.findall(r"source-uid:([0-9a-f-]{36})", text))
    return cache[path]


def apply_override(rec, texts, override):
    """A hand correction: the given quotes replace the model's, and must verify against the text that was sent."""
    c = rq.classify(override["quote_a"], override["quote_b"], texts[0], texts[1])
    if c["classification"] != "verified":
        raise SystemExit(f"STOP: manual override does not verify ({c['classification']}): {override}")
    return {**rec, "quote_a": override["quote_a"], "quote_b": override["quote_b"], "classification": "verified"}


def build(parsed, corpus, card_uid_of, read_sources, overrides=None):
    rows = []
    overrides = overrides or {}
    for cid, r in sorted(parsed.items()):
        if r["verdict"] != "confirm":
            continue
        members = r["members"]
        texts = [corpus.texts(k)[1] for k in members]
        own = False
        if r["kind"] == "part-card":
            part = next(m for m in members if "#p" in m)
            card = next(m for m in members if "#p" not in m)
            own = corpus.reg[part.split("#")[0]]["source_uid"] in read_sources(card)
        if cid in overrides:
            r = apply_override(r, texts, overrides[cid])
        status, reason, qa, qb, repaired = decide(r, texts, own)
        repaired = "manual" if cid in overrides else repaired
        near = reason == "near-identical"
        if near:
            reason = None
        rows.append({
            "id": cid, "relation": "recurs" if r["kind"] == "part-part" or near else "resonates", "kind": r["kind"],
            "note": "near-identical wording" if near else None,
            "members": members,
            "card_uids": [m.split("#")[0] if "#p" in m else card_uid_of.get(m) for m in members],
            "similarity": r["similarity"], "confidence": r["confidence"], "status": status, "hold_reason": reason,
            "repaired": repaired, "shared_mechanism": r["shared_mechanism"], "quote_a": qa, "quote_b": qb,
            "model_prompt": "vlog-resonance-2026-11-30"})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help=f"write {OUT.name}")
    args = ap.parse_args()
    parsed = json.loads((vr.DATA_DIR / "vlog_resonance_parsed.json").read_text(encoding="utf-8"))["parsed"]
    card_uid_of = {}
    with paths.CARD_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            card_uid_of[r["path"]] = r["uid"]
    cache = {}
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8")) if OVERRIDES.exists() else {}
    rows = build(parsed, vr.Corpus(), card_uid_of, lambda p: card_sources(p, cache), overrides)
    print(f"confirms read: {len(rows)}")
    print("status:", dict(Counter(r["status"] for r in rows)))
    print("held reasons:", dict(Counter(r["hold_reason"] for r in rows if r["status"] == "held")))
    kept = [r for r in rows if r["status"] == "kept"]
    print("kept by relation / confidence:", dict(Counter((r["relation"], r["confidence"]) for r in kept)))
    print("kept after repair:", dict(Counter(r["repaired"] for r in kept if r["repaired"])),
          "| near-identical kept as recurs:", sum(1 for r in kept if r["note"]))
    print("cards with at least one kept link:", len({u for r in kept for u in r["card_uids"] if u}))
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    tmp = OUT.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(OUT)
    print(f"\nWrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()

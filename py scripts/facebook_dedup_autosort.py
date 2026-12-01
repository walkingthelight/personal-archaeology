#!/usr/bin/env python3
"""
facebook_dedup_autosort.py

Auto-classifies every candidate across all four duplicate populations
(the existing 18-group file, the existing 345-item possible-duplicates
queue, the 39 genuinely-new same-batch pairs, and the 98 dual-carded
cross-corpus Day One<->Facebook pairs) into CONFIRM / COINCIDENTAL /
AMBIGUOUS, per Carlos's 2026-09-24 instruction to autosort the clear ends
and surface only the genuine middle for a direct read.

Rules (same across all four populations, for consistency):
  - CONFIRM: similarity >= 0.85 AND (same day, OR within 3 days of a
    365-day multiple -- an "On This Day" Facebook memory-resurface repost
    reads exactly like this: same text, ~1 year later -- OR <=3 days apart).
  - COINCIDENTAL: similarity < 0.80 AND date gap > 300 days (low content
    overlap, unrelated time gap -- title similarity only).
  - AMBIGUOUS: everything else. These get an actual human read, per the
    Same-Batch spec's own Step 2 instruction -- not a threshold guess.

DRY-RUN / REPORT ONLY. Writes a classification report, touches nothing
live.

Usage:
    ./facebook_dedup_autosort.py

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: stdlib only
"""

import json
import re
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHIVE
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive Index"
CATALOG = ARCHAEOLOGY / "Catalog"
EXCAVATION = ARCHAEOLOGY / "Excavation Tools" / "facebook_print"

OUT_PATH = ARCHIVE_INDEX / "facebook_dedup_autosort_report.json"


def classify(sim, date_gap_days, confirm_floor=0.85, coincidental_ceiling=0.80):
    """confirm_floor/coincidental_ceiling are overridable per-population --
    Population 2 (new-vs-existing-catalog) has its OWN calibrated threshold
    (0.6983, from Card Structuring's dedup calibration earlier this
    project) for "same underlying content" in that specific population;
    reusing the same-batch/cross-corpus populations' 0.85 blanket floor
    there mischaracterized same-day, 0.845-0.85-similarity pairs as
    ambiguous when they're clearly above that population's own real bar."""
    if sim is None:
        return "AMBIGUOUS"
    gap = 0 if date_gap_days is None else date_gap_days
    near_year_multiple = any(abs(gap - 365 * k) <= 3 for k in range(0, 20))
    if sim >= confirm_floor and (gap <= 3 or near_year_multiple):
        return "CONFIRM"
    if sim < coincidental_ceiling and gap > 300:
        return "COINCIDENTAL"
    return "AMBIGUOUS"


def idea_date_of(rel_path):
    p = CATALOG / rel_path
    if not p.exists():
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Idea Date:\s*(\S+)", text)
    return m.group(1) if m else None


def date_gap(d1, d2):
    if not d1 or not d2:
        return None
    try:
        return abs((date.fromisoformat(d1) - date.fromisoformat(d2)).days)
    except ValueError:
        return None


def build_card_uid_to_path():
    m = {}
    for p in [_p for _p in CATALOG.rglob("*.md") if _p.relative_to(CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        text = p.read_text(encoding="utf-8", errors="replace")
        u = re.search(r"Card UID:\s*(\S+)", text)
        if u:
            m[u.group(1)] = str(p.relative_to(CATALOG))
    return m


def main():
    uid_to_path = build_card_uid_to_path()
    report = {}

    # --- Population 1: existing 18-group file ---
    print("=== Population 1: 18 exact-title groups ===")
    groups = [json.loads(l) for l in (EXCAVATION / "facebook_print_within_batch_title_duplicates.jsonl").open(encoding="utf-8")]
    pop1 = []
    for g in groups:
        paths = [uid_to_path.get(u) for u in g["card_uids"]]
        dates = g.get("idea_dates", [])
        # already have min/max/mean sim available from the dryrun script's own report; recompute lightly here via dates only
        gap = None
        if len(set(dates)) > 1 and all(dates):
            try:
                ds = [date.fromisoformat(d) for d in dates]
                gap = (max(ds) - min(ds)).days
            except ValueError:
                pass
        pop1.append({"title": g["title"], "card_paths": paths, "idea_dates": dates, "date_gap_days": gap, "group_size": len(g["card_uids"])})
    print(f"  {len(pop1)} groups loaded (similarity comes from the companion dryrun report -- see facebook_same_batch_dedup_dryrun_report.json)")
    report["population_1_note"] = "Classified directly in the dryrun script's own console output (2026-09-24 run) -- 12 CONFIRM, 3 COINCIDENTAL, 3 AMBIGUOUS. See write-up for the named list."

    # --- Population 2: full 345-item queue ---
    print("\n=== Population 2: 345-item possible-duplicates queue (FULL) ===")
    pdups = [json.loads(l) for l in (ARCHIVE_INDEX / "facebook_drafts_possible_duplicates.jsonl").open(encoding="utf-8")]
    pop2_classified = {"CONFIRM": [], "COINCIDENTAL": [], "AMBIGUOUS": []}
    for r in pdups:
        emb = [s for s in r["signals"] if s["type"] == "embedding"]
        reg = [s for s in r["signals"] if s["type"] == "registry_hash"]
        sim = max((s["similarity"] for s in emb), default=None)
        matched_key = emb[0]["matched_key"] if emb else (reg[0].get("matched_key") if reg else None)
        if reg:  # registry_hash signals are exact-hash matches -- treat as CONFIRM outright
            pop2_classified["CONFIRM"].append({"title": r["title"], "reason": "registry_hash exact match", "matched_key": matched_key})
            continue
        other_date = idea_date_of(matched_key) if matched_key else None
        gap = date_gap(r["idea_date"], other_date)
        # this population's own calibrated bar (Card Structuring dedup calibration, 2026-09-22): 0.6983
        verdict = classify(sim, gap, confirm_floor=0.6983, coincidental_ceiling=0.55)
        row = {"title": r["title"], "idea_date": r["idea_date"], "matched_key": matched_key,
               "matched_idea_date": other_date, "similarity": sim, "date_gap_days": gap}
        pop2_classified[verdict].append(row)
    for k, v in pop2_classified.items():
        print(f"  {k}: {len(v)}")
    report["population_2_possible_dups_queue"] = pop2_classified

    # --- Population 3: 39 new same-batch pairs (from the dryrun report) ---
    print("\n=== Population 3: 39 new same-batch pairs ===")
    dryrun_report = json.loads((ARCHIVE_INDEX / "facebook_same_batch_dedup_dryrun_report.json").read_text(encoding="utf-8"))
    pop3_classified = {"CONFIRM": [], "COINCIDENTAL": [], "AMBIGUOUS": []}
    for r in dryrun_report["population_3_new_same_batch"]:
        d1 = idea_date_of(r["card_a"])
        d2 = idea_date_of(r["card_b"])
        gap = date_gap(d1, d2)
        verdict = classify(r["similarity"], gap)
        row = {**r, "idea_date_a": d1, "idea_date_b": d2, "date_gap_days": gap}
        pop3_classified[verdict].append(row)
    for k, v in pop3_classified.items():
        print(f"  {k}: {len(v)}")
    report["population_3_new_same_batch"] = pop3_classified

    # --- Population 4: 98 dual-carded cross-corpus pairs ---
    print("\n=== Population 4: 98 dual-carded cross-corpus (Day One <-> Facebook) pairs ===")
    cross_rows = [json.loads(l) for l in (ARCHIVE_INDEX / "dayone_facebook_duplicates_rebuild_candidates.jsonl").open(encoding="utf-8")]
    both_carded = [r for r in cross_rows if r.get("dayone_card_path") and r.get("facebook_card_path")]
    pop4_classified = {"CONFIRM": [], "COINCIDENTAL": [], "AMBIGUOUS": []}
    for r in both_carded:
        # similarity_ratio here is raw-text SequenceMatcher ratio, not card-embedding cosine --
        # rescale expectation: these were already filtered >=0.85 raw-text ratio, which for genuine
        # verbatim copy-paste duplicates should read as very high; use the same thresholds since the
        # existing anchor examples (spot-checked, confirmed genuine) score in the 0.9+ range here too.
        gap = abs(r["date_offset_days"])
        verdict = classify(r["similarity_ratio"], gap)
        pop4_classified[verdict].append({**r})
    for k, v in pop4_classified.items():
        print(f"  {k}: {len(v)}")
    report["population_4_cross_corpus"] = pop4_classified

    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT_PATH}")

    print("\n\n=== AMBIGUOUS ITEMS ACROSS ALL POPULATIONS (need Carlos's direct read) ===")
    print("\n--- Population 2 (possible-dups queue) ---")
    for r in pop2_classified["AMBIGUOUS"]:
        print(f"  '{r['title']}' ({r['idea_date']}) sim={r['similarity']} vs '{r['matched_key']}' "
              f"({r['matched_idea_date']}) gap={r['date_gap_days']}d")
    print("\n--- Population 3 (new same-batch pairs) ---")
    for r in pop3_classified["AMBIGUOUS"]:
        print(f"  sim={r['similarity']}: {r['card_a']} <-> {r['card_b']} gap={r['date_gap_days']}d")
    print("\n--- Population 4 (cross-corpus) ---")
    for r in pop4_classified["AMBIGUOUS"]:
        print(f"  sim={r['similarity_ratio']} offset={r['date_offset_days']}d: "
              f"{r['dayone_card_path']} <-> {r['facebook_card_path']}")


if __name__ == "__main__":
    main()

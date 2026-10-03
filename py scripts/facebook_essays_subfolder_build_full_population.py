#!/usr/bin/env python3
"""Builds the full-run population files for the Facebook Essay Subfolder
Classification pass, now that the test wave (`test_wave_callA/B.jsonl`) came
back clean -- 55/55 succeeded, 0 flagged, 0 new sub-labels outside the
10-term seed. Full population, no more sampling:

  Call A: all 5,980 Essays-category drafts from facebook_drafts.jsonl.
  Call B: all 1,213 existing Self & Psychology cards, parsed with the same
    section-header parser validated by the test wave (handles the "##
    Description" 33-card template variant and the harmless "Idea Date
    updated to match FB." annotation).

Reuses the identical `parse_card()` logic from
facebook_essays_subfolder_select_test_wave.py (imported directly, not
reimplemented) so the full run is parsed exactly the way the validated
sample was.

Output:
  Excavation Tools/facebook_essays_subfolder/full_callA.jsonl
  Excavation Tools/facebook_essays_subfolder/full_callB.jsonl

Usage:
    ./facebook_essays_subfolder_build_full_population.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import json
from pathlib import Path

import facebook_essays_subfolder_select_test_wave as tw
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index"
SELF_PSYCH_DIR = ARCHAEOLOGY / "Archive" / "Catalog" / "Essays" / "Self & Psychology"
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_essays_subfolder"

DRAFTS_PATH = ARCHIVE_INDEX / "facebook_drafts.jsonl"
CALL_A_OUT = OUT_DIR / "full_callA.jsonl"
CALL_B_OUT = OUT_DIR / "full_callB.jsonl"


def build_call_a():
    rows = [r for r in tw.load_jsonl(DRAFTS_PATH) if r["category"] == "Essays"]
    units = [{
        "uid": r["uid"], "title": r["title"], "summary": r["summary"],
        "detailed_description": r["detailed_description"],
    } for r in rows]
    print(f"Call A full population: {len(units)}")
    return units


def build_call_b():
    paths = sorted(SELF_PSYCH_DIR.glob("*.md"))
    units = []
    incomplete = 0
    for p in paths:
        record, wrinkle_flagged, template_variant = tw.parse_card(p)
        if not record["card_uid"] or not record["summary"] or not record["detailed_description"]:
            incomplete += 1
            print(f"  WARNING: incomplete parse, skipping -- {p.name}")
            continue
        units.append({
            "uid": record["card_uid"], "filename": p.name, "title": record["title"],
            "summary": record["summary"], "detailed_description": record["detailed_description"],
        })
    print(f"Call B full population: {len(units)} (skipped {incomplete})")
    return units


def main():
    call_a_units = build_call_a()
    call_b_units = build_call_b()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with CALL_A_OUT.open("w", encoding="utf-8") as f:
        for u in call_a_units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    with CALL_B_OUT.open("w", encoding="utf-8") as f:
        for u in call_b_units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(call_a_units)} rows to {CALL_A_OUT}")
    print(f"Wrote {len(call_b_units)} rows to {CALL_B_OUT}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Builds the full population for the Vignette Subcategory Classification
pass, per §2 of `Facebook Cataloguing — Vignette Subcategory Classification
— Spec for Code.md`.

New population (483): Facebook Fiction-category drafts whose tag
combination routes to `Character Studies & Vignettes` per the Card
Structuring pass's priority table (`Facebook Cataloguing — Card Structuring
Pass — Spec for Code.md` §1) -- Vignette alone, Fiction+Vignette,
Monologue+Vignette, bare Fiction, Fiction+Monologue. Recomputed directly
from facebook_tags.jsonl + facebook_drafts.jsonl rather than trusting the
spec's cached counts, same discipline as every other population-building
step in this pipeline.

Existing population (839): every live card in
`Catalog/Fiction/Character Studies & Vignettes/`, parsed by section header
(confirmed uniform `## Detailed Description` across all 839 -- no template
variant the way 33 Essays cards had).

Output:
  Excavation Tools/facebook_vignette_subcategory/vignette_population_new.jsonl
    {uid, title, summary, detailed_description}
  Excavation Tools/facebook_vignette_subcategory/vignette_population_existing.jsonl
    {uid, filename, title, summary, detailed_description}

Usage:
    ./facebook_vignette_build_population.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
VIGNETTE_DIR = ARCHIVE / "Catalog" / "Fiction" / "Character Studies & Vignettes"
OUT_DIR = ARCHIVE / "Excavation Tools" / "facebook_vignette_subcategory"

TAGS_PATH = ARCHIVE_INDEX / "facebook_tags.jsonl"
DRAFTS_PATH = ARCHIVE_INDEX / "facebook_drafts.jsonl"
NEW_OUT = OUT_DIR / "vignette_population_new.jsonl"
EXISTING_OUT = OUT_DIR / "vignette_population_existing.jsonl"

# Card Structuring priority table §1 -- combinations that resolve to
# Character Studies & Vignettes (Premise-involving and Monologue-alone are
# handled elsewhere and excluded here). The routing decision only looks at
# the four Fiction-mapped tags (Premise/Vignette/Fiction/Monologue) --
# Journaling (or any other tag) riding alongside one of these is routing-
# irrelevant noise, exactly as the Card Structuring table's own cached
# counts already treat it (confirmed by direct reconstruction: 174 raw
# `Vignette`-only + 222 raw `Journaling, Vignette` = 396, matching that
# table's row exactly) -- an EXACT full-classification-set match undercounts
# by more than half, since ~299 of the 689 Fiction drafts also carry
# Journaling. Filter to the routing-relevant tags before matching.
ROUTING_TAGS = {"Premise", "Vignette", "Fiction", "Monologue"}
CSV_TAG_SETS = [
    frozenset({"Vignette"}),
    frozenset({"Fiction", "Vignette"}),
    frozenset({"Monologue", "Vignette"}),
    frozenset({"Fiction"}),
    frozenset({"Fiction", "Monologue"}),
]


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def build_new_population():
    tags_by_uid = {r["uid"]: r for r in load_jsonl(TAGS_PATH)}
    drafts = [r for r in load_jsonl(DRAFTS_PATH) if r["category"] == "Fiction"]

    units = []
    counts = {}
    for d in drafts:
        tag_row = tags_by_uid.get(d["uid"])
        if not tag_row:
            continue
        tagset = frozenset(tag_row["classification"]) & ROUTING_TAGS
        if tagset in CSV_TAG_SETS:
            units.append({
                "uid": d["uid"], "title": d["title"], "summary": d["summary"],
                "detailed_description": d["detailed_description"],
            })
            counts[tagset] = counts.get(tagset, 0) + 1

    print("New population by tag combination:")
    for tagset, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {sorted(tagset)}: {n}")
    print(f"Total new: {len(units)}")
    return units


def parse_card(path):
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    h1_idx = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    title = lines[h1_idx][2:].strip() if h1_idx is not None else None
    header_lines = lines[:h1_idx] if h1_idx is not None else []
    card_uid = None
    for line in header_lines:
        stripped = line.strip()
        if stripped.startswith("Card UID:"):
            card_uid = stripped[len("Card UID:"):].strip()

    def section(name):
        pattern = re.compile(rf"^## {re.escape(name)}\s*$", re.MULTILINE)
        m = pattern.search(text)
        if not m:
            return None
        start = m.end()
        next_heading = re.search(r"^## ", text[start:], re.MULTILINE)
        end = start + next_heading.start() if next_heading else len(text)
        return text[start:end].strip()

    return {
        "title": title, "card_uid": card_uid,
        "summary": section("Summary"), "detailed_description": section("Detailed Description"),
    }


def build_existing_population():
    paths = sorted(VIGNETTE_DIR.glob("*.md"))
    units = []
    incomplete = 0
    for p in paths:
        record = parse_card(p)
        if not record["card_uid"] or not record["summary"] or not record["detailed_description"]:
            incomplete += 1
            print(f"  WARNING: incomplete parse, skipping -- {p.name}")
            continue
        units.append({
            "uid": record["card_uid"], "filename": p.name, "title": record["title"],
            "summary": record["summary"], "detailed_description": record["detailed_description"],
        })
    print(f"Existing population: {len(units)} (skipped {incomplete} of {len(paths)})")
    return units


def main():
    new_units = build_new_population()
    existing_units = build_existing_population()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with NEW_OUT.open("w", encoding="utf-8") as f:
        for u in new_units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    with EXISTING_OUT.open("w", encoding="utf-8") as f:
        for u in existing_units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(new_units)} rows to {NEW_OUT}")
    print(f"Wrote {len(existing_units)} rows to {EXISTING_OUT}")


if __name__ == "__main__":
    main()

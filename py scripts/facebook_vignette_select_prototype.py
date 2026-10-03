#!/usr/bin/env python3
"""§5 of `Facebook Cataloguing — Vignette Subcategory Classification — Spec
for Code.md`: builds a 25-unit stratified prototype (by description length,
same convention as every prior prototype in this pipeline) spanning both
the new (483) and existing (839) populations before any full commitment.

Fixed random seed for reproducibility.

Output: Excavation Tools/facebook_vignette_subcategory/vignette_prototype.jsonl
  {uid, corpus, title, summary, detailed_description}

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import random
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

OUT_DIR = paths.EXCAVATION_TOOLS / "facebook_vignette_subcategory"
NEW_POPULATION = OUT_DIR / "vignette_population_new.jsonl"
EXISTING_POPULATION = OUT_DIR / "vignette_population_existing.jsonl"
OUT_PATH = OUT_DIR / "vignette_prototype.jsonl"

SEED = 20260921


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def stratified_pick(rows, n, rng):
    if n <= 0 or not rows:
        return []
    ordered = sorted(rows, key=lambda r: len(r["detailed_description"]))
    n = min(n, len(ordered))
    bin_size = len(ordered) / n
    picks = []
    for i in range(n):
        lo = int(i * bin_size)
        hi = int((i + 1) * bin_size) if i < n - 1 else len(ordered)
        picks.append(rng.choice(ordered[lo:hi]))
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-new", type=int, default=13)
    ap.add_argument("--n-existing", type=int, default=12)
    args = ap.parse_args()

    rng = random.Random(SEED)
    new_pool = load_jsonl(NEW_POPULATION)
    existing_pool = load_jsonl(EXISTING_POPULATION)

    new_picks = stratified_pick(new_pool, args.n_new, rng)
    existing_picks = stratified_pick(existing_pool, args.n_existing, rng)

    units = []
    for r in new_picks:
        units.append({"uid": r["uid"], "corpus": "facebook_new", "title": r["title"],
                       "summary": r["summary"], "detailed_description": r["detailed_description"]})
    for r in existing_picks:
        units.append({"uid": r["uid"], "corpus": "existing_card", "title": r["title"],
                       "summary": r["summary"], "detailed_description": r["detailed_description"]})

    print(f"Selected {len(units)} units: {len(new_picks)} new, {len(existing_picks)} existing")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for u in units:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()

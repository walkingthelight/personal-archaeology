#!/usr/bin/env python3
"""Builds the 40-unit Call A test wave + 15-unit Call B test wave for the
Facebook Cataloguing Essay Subfolder Classification pass, per §6 of
`Facebook Cataloguing — Essay Subfolder Classification — Spec for Code.md`.

Call A (new Facebook essay drafts, eventual population 5,980): the test
wave's job is partly cost/mechanics validation (house convention) and partly
vocabulary-completeness validation for the Self & Psychology sub-label seed
list (Carlos, 2026-09-20) -- a flat stratified sample would waste most of
its budget on non-Self-&-Psychology units, which say nothing about whether
the seed vocabulary holds up. So the sample is split:
  - ~25 units keyword-biased toward likely Self & Psychology content (a
    prefilter against the ten seed-vocabulary glosses -- ADHD, attachment,
    shame, body image, anxiety, grief-mechanism, identity, dating,
    addiction, loneliness), to get real yield on the question that matters.
  - ~15 units plain word-count-stratified, unbiased, so a genuinely
    S&P-shaped unit that happens to avoid every prefilter keyword isn't
    structurally excluded from the sample.
The keyword prefilter is a sampling aid only -- it does not decide anything
about the real classification, which is the model's job.

Call B (existing Self & Psychology cards, eventual population 1,213): the
test wave's job is to validate the section-header markdown parser against
real header irregularities before trusting it at scale. Two real
irregularities were found by scanning the full population before writing
this selector (not assumed from the single `200 Flights...` sample alone):
  1. 665 of 1,213 cards (54.8%) carry a known, uniform annotation line,
     "Idea Date updated to match FB.", inside the header block. This
     doesn't actually break section-header parsing (Card UID is still
     found by its own line prefix regardless of what else is in the
     header), so it's excluded from the wrinkle count below -- it's an
     expected, harmless, already-common pattern, not a real parsing risk
     worth over-sampling for.
  2. 33 of 1,213 cards use a different card template entirely: `##
     Description` instead of `## Detailed Description`, plus an unrelated
     `## Variations & Expansions` section these standard-template cards
     don't have. This is the real, genuine parsing risk -- the section
     extractor needs a fallback heading name, and the test wave
     deliberately over-samples this variant.
This script scans every card's header block for any *other* unrecognized
line (i.e., excluding the known FB-date-correction annotation) and
separately flags the `## Description`-only template variant, then
over-samples both categories before filling the rest at random.

Fixed random seed for reproducibility.

Output:
  Excavation Tools/facebook_essays_subfolder/test_wave_callA.jsonl
    {uid, title, summary, detailed_description, keyword_biased}
  Excavation Tools/facebook_essays_subfolder/test_wave_callB.jsonl
    {uid, filename, title, summary, detailed_description, wrinkle_flagged}

Usage:
    ./facebook_essays_subfolder_select_test_wave.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import json
import random
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index"
SELF_PSYCH_DIR = ARCHAEOLOGY / "Archive" / "Catalog" / "Essays" / "Self & Psychology"
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_essays_subfolder"

DRAFTS_PATH = ARCHIVE_INDEX / "facebook_drafts.jsonl"
CALL_A_OUT = OUT_DIR / "test_wave_callA.jsonl"
CALL_B_OUT = OUT_DIR / "test_wave_callB.jsonl"

SEED = 20260920
N_A_KEYWORD = 25
N_A_STRATIFIED = 15
N_B_TOTAL = 15
N_B_WRINKLE_TARGET = 5  # over-sample wrinkle cases, fill the rest at random

# Loose sampling aid only, mirrors the ten seed-vocabulary glosses --
# case-insensitive, word-boundary matched against detailed_description.
KEYWORD_RE = re.compile(
    r"\b("
    r"adhd|adderall|vyvanse|executive function|rejection sensitive|rsd|working memory|"
    r"attachment|codependen\w*|object constancy|love language\w*|"
    r"shame|guilt|self-worth|self worth|"
    r"body image|body-image|"
    r"anxiety|anxious|emotional regulation|panic attack\w*|"
    r"grief|mourning|bereave\w*|"
    r"identity|self-concept|self concept|"
    r"dating|single(?:ness)?|"
    r"addiction|recovery|sober(?:riety)?|"
    r"lonel\w*|isolation|isolated"
    r")\b",
    re.IGNORECASE,
)

# Expected header line prefixes for a well-formed card.
EXPECTED_HEADER_PREFIXES = ("Category:", "Card Created Date:", "Card Modified Date:", "Idea Date:", "Card UID:")
# Confirmed-common, harmless annotation (665/1213 cards) -- doesn't break
# parsing, excluded from the wrinkle count so over-sampling targets genuine
# unrecognized irregularities instead of this already-ubiquitous one.
KNOWN_HARMLESS_HEADER_LINE = "Idea Date updated to match FB."


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def stratified_pick(rows, n, rng, key):
    if n <= 0 or not rows:
        return []
    ordered = sorted(rows, key=key)
    n = min(n, len(ordered))
    bin_size = len(ordered) / n
    picks = []
    for i in range(n):
        lo = int(i * bin_size)
        hi = int((i + 1) * bin_size) if i < n - 1 else len(ordered)
        picks.append(rng.choice(ordered[lo:hi]))
    return picks


def select_call_a(rng):
    rows = [r for r in load_jsonl(DRAFTS_PATH) if r["category"] == "Essays"]
    print(f"Call A population (Essays drafts): {len(rows)}")

    keyword_pool = [r for r in rows if KEYWORD_RE.search(r["detailed_description"])]
    print(f"  keyword-matched pool: {len(keyword_pool)}")
    keyword_picks = rng.sample(keyword_pool, min(N_A_KEYWORD, len(keyword_pool)))
    keyword_uids = {r["uid"] for r in keyword_picks}

    remaining_pool = [r for r in rows if r["uid"] not in keyword_uids]
    stratified_picks = stratified_pick(
        remaining_pool, N_A_STRATIFIED, rng, key=lambda r: len(r["detailed_description"])
    )

    units = []
    for r in keyword_picks + stratified_picks:
        units.append({
            "uid": r["uid"], "title": r["title"], "summary": r["summary"],
            "detailed_description": r["detailed_description"],
            "keyword_biased": r["uid"] in keyword_uids,
        })

    print(f"  selected: {len(units)} ({len(keyword_picks)} keyword-biased, {len(stratified_picks)} stratified)")
    return units


def parse_card(path):
    """Parses a live .md card by section header, not fixed line offset.
    Returns (record, wrinkle_flagged, template_variant)."""
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")

    h1_idx = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    title = lines[h1_idx][2:].strip() if h1_idx is not None else None
    header_lines = lines[:h1_idx] if h1_idx is not None else []

    card_uid = None
    wrinkle_flagged = False
    for line in header_lines:
        stripped = line.strip()
        if not stripped or stripped == KNOWN_HARMLESS_HEADER_LINE:
            continue
        if stripped.startswith("Card UID:"):
            card_uid = stripped[len("Card UID:"):].strip()
            continue
        if any(stripped.startswith(p) for p in EXPECTED_HEADER_PREFIXES):
            continue
        wrinkle_flagged = True  # a genuinely unrecognized non-blank header line

    def section(*names):
        for name in names:
            pattern = re.compile(rf"^## {re.escape(name)}\s*$", re.MULTILINE)
            m = pattern.search(text)
            if not m:
                continue
            start = m.end()
            next_heading = re.search(r"^## ", text[start:], re.MULTILINE)
            end = start + next_heading.start() if next_heading else len(text)
            return text[start:end].strip()
        return None

    detailed_description = section("Detailed Description")
    template_variant = False
    if detailed_description is None:
        detailed_description = section("Description")
        template_variant = detailed_description is not None  # the confirmed 33-card alternate template

    record = {
        "title": title, "card_uid": card_uid,
        "summary": section("Summary"), "detailed_description": detailed_description,
    }
    return record, wrinkle_flagged, template_variant


def select_call_b(rng):
    paths = sorted(SELF_PSYCH_DIR.glob("*.md"))
    print(f"Call B population (existing Self & Psychology cards): {len(paths)}")

    parsed = []
    wrinkle_count = template_variant_count = 0
    for p in paths:
        record, wrinkle_flagged, template_variant = parse_card(p)
        if not record["card_uid"] or not record["summary"] or not record["detailed_description"]:
            print(f"  WARNING: incomplete parse, skipping -- {p.name}")
            continue
        wrinkle_count += wrinkle_flagged
        template_variant_count += template_variant
        parsed.append({
            "uid": record["card_uid"], "filename": p.name, "title": record["title"],
            "summary": record["summary"], "detailed_description": record["detailed_description"],
            "wrinkle_flagged": wrinkle_flagged, "template_variant": template_variant,
        })
    print(f"  parsed: {len(parsed)}  wrinkle-flagged headers: {wrinkle_count}  "
          f"'## Description' template variant: {template_variant_count}")

    priority_pool = [r for r in parsed if r["wrinkle_flagged"] or r["template_variant"]]
    priority_picks = rng.sample(priority_pool, min(N_B_WRINKLE_TARGET, len(priority_pool)))
    priority_uids = {r["uid"] for r in priority_picks}

    remaining_pool = [r for r in parsed if r["uid"] not in priority_uids]
    n_fill = max(0, N_B_TOTAL - len(priority_picks))
    fill_picks = rng.sample(remaining_pool, min(n_fill, len(remaining_pool)))

    units = priority_picks + fill_picks
    print(f"  selected: {len(units)} ({len(priority_picks)} wrinkle/template-variant, {len(fill_picks)} random fill)")
    return units


def main():
    rng = random.Random(SEED)
    call_a_units = select_call_a(rng)
    call_b_units = select_call_b(rng)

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

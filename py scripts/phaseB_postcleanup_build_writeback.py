#!/usr/bin/env python3
"""
phaseB_postcleanup_build_writeback.py

Converts the 2026-09-25 post-cleanup production run's two parsed result
files -- `large_unit_production_parsed.json` (28-unit Opus 5.5 Shape C
pass, `confirmed_pairs`) and `smallmed_production_parsed.json` (478-unit
Sonnet 5 Shape A/B pass, `confirmed_links`) -- into
`step2_apply_reciprocal_edits.py`'s exact input shape:
{"target_file": <path>, "note": "**Connection to <Title>:** <shared_mechanism>"}.

Adapted from `phaseB_resonance_build_writeback.py` (the original
production pass's equivalent script) -- reuses its title-extraction,
unordered-pair dedup, and reciprocal (two-records-per-link) write logic
verbatim, but reads the two new parsed files' own field names
(`confirmed_pairs` / `confirmed_links`) instead of the original
`unit_type`-keyed `links` field, since this run's card ids were already
validated to be real archive paths during the 2026-09-25 cross-check
(one bad subfolder path found and corrected in
smallmed_production_parsed.json directly) -- no unit-scoped fuzzy
resolution needed here.

confidence is diagnostic only, never a gate (same standing decision as
the original pass) -- every confirmed link gets written back regardless
of high/medium/low.

Dedup: a card can appear in more than one unit (e.g. a large unit and a
small unit, or two units sharing a card via the additive tag-motif
design), so the same pair could in principle be confirmed twice.
Deduplicated by the unordered pair -- first occurrence wins (sorted by
source custom_id for determinism), duplicates reported explicitly.

Usage:
    python3 phaseB_postcleanup_build_writeback.py --dry-run
    python3 phaseB_postcleanup_build_writeback.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS_BASE = BASE / "Catalog"
JTI = BASE / "Archive Index"

LARGE_PARSED_PATH = JTI / "large_unit_production_parsed.json"
SMALLMED_PARSED_PATH = JTI / "smallmed_production_parsed.json"
WRITEBACK_PATH = JTI / "postcleanup_resonance_writeback.jsonl"
REPORT_PATH = JTI / "postcleanup_resonance_writeback_report.json"

TITLE_RE = re.compile(r"^# (.+)$", re.MULTILINE)


def extract_title(path, cache):
    if path in cache:
        return cache[path]
    full_path = IDEAS_BASE / path
    if not full_path.exists():
        cache[path] = None
        return None
    text = full_path.read_text(encoding="utf-8")
    m = TITLE_RE.search(text)
    title = m.group(1).strip() if m else None
    cache[path] = title
    return title


def collect_candidate_links():
    """Returns a list of dicts: {card_a, card_b, shared_mechanism, confidence,
    source_unit_id} -- every confirmed link from both parsed files, before dedup."""
    candidates = []

    large = json.loads(LARGE_PARSED_PATH.read_text(encoding="utf-8"))
    for cid, record in sorted(large["parsed"].items()):
        for link in record.get("confirmed_pairs", []):
            if not link.get("card_a") or not link.get("card_b") or not link.get("shared_mechanism"):
                continue
            candidates.append({
                "card_a": link["card_a"], "card_b": link["card_b"],
                "shared_mechanism": link["shared_mechanism"],
                "confidence": link.get("confidence"),
                "source_unit_id": f"large:{cid}",
            })

    smallmed = json.loads(SMALLMED_PARSED_PATH.read_text(encoding="utf-8"))
    for cid, record in sorted(smallmed["parsed"].items()):
        for link in record.get("confirmed_links", []):
            if not link.get("card_a") or not link.get("card_b") or not link.get("shared_mechanism"):
                continue
            candidates.append({
                "card_a": link["card_a"], "card_b": link["card_b"],
                "shared_mechanism": link["shared_mechanism"],
                "confidence": link.get("confidence"),
                "source_unit_id": f"smallmed:{cid}",
            })

    return candidates


def dedup_pairs(candidates):
    """First occurrence (by source_unit_id, sorted) wins per unordered pair.
    Returns (kept, duplicates_dropped)."""
    seen = {}
    duplicates = []
    for c in candidates:
        if c["card_a"] == c["card_b"]:
            duplicates.append({**c, "reason": "self-referencing link, dropped"})
            continue
        key = frozenset((c["card_a"], c["card_b"]))
        if key in seen:
            duplicates.append({**c, "reason": f"duplicate of {seen[key]['source_unit_id']}"})
            continue
        seen[key] = c
    return list(seen.values()), duplicates


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and report, write nothing")
    args = parser.parse_args()

    for p in (LARGE_PARSED_PATH, SMALLMED_PARSED_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    print("Collecting confirmed links from both parsed result files ...")
    candidates = collect_candidate_links()
    print(f"  {len(candidates):,} confirmed links (pre-dedup)")

    kept, duplicates = dedup_pairs(candidates)
    print(f"  {len(kept):,} unique pairs after dedup ({len(duplicates)} dropped: "
          f"{sum(1 for d in duplicates if 'self-referencing' in d['reason'])} self-referencing, "
          f"{sum(1 for d in duplicates if 'duplicate of' in d['reason'])} duplicate confirmations)")

    title_cache = {}
    writeback_records = []
    title_failures = []
    missing_files = []

    for c in kept:
        for path in (c["card_a"], c["card_b"]):
            if not (IDEAS_BASE / path).exists():
                missing_files.append(path)

        title_a = extract_title(c["card_a"], title_cache)
        title_b = extract_title(c["card_b"], title_cache)
        if title_a is None:
            title_failures.append(c["card_a"])
        if title_b is None:
            title_failures.append(c["card_b"])
        if title_a is None or title_b is None:
            continue  # can't write a "Connection to <Title>" note without a title

        writeback_records.append({
            "target_file": c["card_a"],
            "note": f"**Connection to {title_b}:** {c['shared_mechanism']}",
        })
        writeback_records.append({
            "target_file": c["card_b"],
            "note": f"**Connection to {title_a}:** {c['shared_mechanism']}",
        })

    if missing_files:
        print(f"\n  WARNING: {len(set(missing_files))} card path(s) referenced in confirmed links "
              f"don't exist on disk: {sorted(set(missing_files))[:5]}")
    if title_failures:
        print(f"\n  WARNING: {len(set(title_failures))} card(s) failed title extraction "
              f"(no '# Title' line found or file missing): {sorted(set(title_failures))[:5]}")

    print(f"\n{len(writeback_records):,} write-back records ready "
          f"({len(writeback_records) // 2:,} confirmed pairs x 2, reciprocal)")

    per_card_counts = defaultdict(int)
    for r in writeback_records:
        per_card_counts[r["target_file"]] += 1
    multi_note_cards = {k: v for k, v in per_card_counts.items() if v > 1}
    print(f"Cards receiving 2+ new notes in this pass: {len(multi_note_cards)}")

    report = {
        "meta": {
            "script": "phaseB_postcleanup_build_writeback.py",
            "confirmed_links_pre_dedup": len(candidates),
            "unique_pairs_after_dedup": len(kept),
            "duplicates_dropped": len(duplicates),
            "missing_files": sorted(set(missing_files)),
            "title_extraction_failures": sorted(set(title_failures)),
            "writeback_record_count": len(writeback_records),
            "cards_receiving_2plus_notes": len(multi_note_cards),
        },
        "duplicates_detail": duplicates,
        "multi_note_cards": multi_note_cards,
    }

    if args.dry_run:
        print(f"\n[dry-run] would write {len(writeback_records):,} records to {WRITEBACK_PATH.name}")
        print(f"[dry-run] would write report to {REPORT_PATH.name}")
        if writeback_records:
            print(f"\nExample record:\n{json.dumps(writeback_records[0], ensure_ascii=False, indent=2)}")
        return

    with WRITEBACK_PATH.open("w", encoding="utf-8") as f:
        for r in writeback_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nWrote {WRITEBACK_PATH}")

    with REPORT_PATH.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"Wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()

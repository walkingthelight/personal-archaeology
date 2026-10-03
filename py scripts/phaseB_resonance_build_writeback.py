#!/usr/bin/env python3
"""
phaseB_resonance_build_writeback.py

Stage 4 of the production Resonance-by-API pass. Converts
resonance_parsed.json's confirmed links into step2_apply_reciprocal_edits.py's
exact input shape: {"target_file": <path>, "note": "**Connection to <Title>:**
<shared_mechanism>"}.

Every confirmed link produces TWO records (reciprocal -- one written onto
each card, per that script's own "note it both ways" docstring). Card IDs
are already real archive paths (Fix 1), so this is a direct field copy, no
lookup step required.

confidence is diagnostic only, never a gate (per Resonance by API's own
decision) -- every confirmed link gets written back regardless of
high/medium/low.

Dedup: a card can legitimately belong to two review units now (the additive
tag-motif design), so the same pair could in principle be confirmed twice
by two different units. Deduplicated by the unordered pair -- first
occurrence wins (sorted by unit_id for determinism), duplicates reported
explicitly rather than left to the target script's idempotency check to
silently absorb.

Usage:
    python3 phaseB_resonance_build_writeback.py --dry-run
    python3 phaseB_resonance_build_writeback.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: stdlib only
"""

import argparse
import difflib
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

PARSED_PATH = JTI / "resonance_parsed.json"
MANIFEST_PATH = JTI / "resonance_manifest.json"
WRITEBACK_PATH = JTI / "resonance_writeback.jsonl"
REPORT_PATH = JTI / "resonance_writeback_report.json"

SHAPE_A_TYPES = {
    "main_partition_cluster", "giant_subcluster_small_medium",
    "giant_residual_theme_batch", "tier2_secondary_cluster", "tag_motif_cluster",
}
SHAPE_B_TYPES = {"tier3_micro_cluster"}

TITLE_RE = re.compile(r"^# (.+)$", re.MULTILINE)


def normalize_filename(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def resolve_card_id(raw_id, unit_members):
    """The model was explicitly instructed to reference only the cards
    actually given to it, so a raw id that doesn't exist live is resolved
    within THAT SAME UNIT'S OWN member list only -- never an open-ended
    archive-wide guess. Found necessary: 11/1,171 confirmed links referenced
    a card by the right filename but the wrong subfolder (e.g. "Relationships
    & Love" instead of the real "Self & Psychology"), a dropped punctuation
    mark, or a one-letter typo -- all traced to a real, unique member of the
    same unit. Returns the corrected id, or None if it can't be resolved
    this way (a genuinely unresolvable reference, not silently dropped)."""
    if raw_id in unit_members:
        return raw_id

    raw_filename = raw_id.split("/")[-1]
    exact = [m for m in unit_members if m.split("/")[-1] == raw_filename]
    if len(exact) == 1:
        return exact[0]

    norm_target = normalize_filename(raw_filename)
    normalized = [m for m in unit_members if normalize_filename(m.split("/")[-1]) == norm_target]
    if len(normalized) == 1:
        return normalized[0]

    # Third tier: a real typo (one substituted letter, not just dropped
    # punctuation) needs actual fuzzy matching, not exact/normalized
    # comparison. Still scoped to the same unit's own member list only --
    # a high similarity cutoff (0.85) against a small (<=~49) candidate set
    # is a safe, well-justified correction, not an open-ended guess.
    close = difflib.get_close_matches(raw_filename, [m.split("/")[-1] for m in unit_members],
                                       n=1, cutoff=0.85)
    if close:
        matches = [m for m in unit_members if m.split("/")[-1] == close[0]]
        if len(matches) == 1:
            return matches[0]

    return None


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


def collect_candidate_links(parsed, manifest):
    """Returns (candidates, unresolved_ids) -- candidates is a list of dicts:
    {card_a, card_b, shared_mechanism, confidence, source_unit_id}, every
    confirmed link (Shape A and B) with both ids resolved against their own
    unit's real member list, before dedup."""
    candidates = []
    unresolved = []

    for cid, record in sorted(parsed["parsed"].items()):
        unit_type = record.get("unit_type")
        unit_members = manifest.get(cid, {}).get("members", [])

        if unit_type in SHAPE_A_TYPES:
            for link in record.get("links", []):
                if not link.get("card_a") or not link.get("card_b") or not link.get("shared_mechanism"):
                    continue  # malformed, already flagged upstream if it mattered
                card_a = resolve_card_id(link["card_a"], unit_members)
                card_b = resolve_card_id(link["card_b"], unit_members)
                if card_a is None or card_b is None:
                    unresolved.append({"source_unit_id": cid, "raw_card_a": link["card_a"],
                                        "raw_card_b": link["card_b"]})
                    continue
                candidates.append({
                    "card_a": card_a,
                    "card_b": card_b,
                    "shared_mechanism": link["shared_mechanism"],
                    "confidence": link.get("confidence"),
                    "source_unit_id": cid,
                })

        elif unit_type in SHAPE_B_TYPES:
            if record.get("verdict") == "confirm":
                members = record.get("members", [])
                if len(members) != 2 or not record.get("shared_mechanism"):
                    continue
                candidates.append({
                    "card_a": members[0],
                    "card_b": members[1],
                    "shared_mechanism": record["shared_mechanism"],
                    "confidence": record.get("confidence"),
                    "source_unit_id": cid,
                })

    return candidates, unresolved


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

    for p in (PARSED_PATH, MANIFEST_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    parsed = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    print("Collecting confirmed links from resonance_parsed.json ...")
    candidates, unresolved_refs = collect_candidate_links(parsed, manifest)
    print(f"  {len(candidates):,} confirmed links (pre-dedup)")
    if unresolved_refs:
        print(f"  WARNING: {len(unresolved_refs)} link(s) referenced a card id that couldn't be "
              f"resolved even within its own unit's member list (dropped, not guessed): {unresolved_refs}")

    kept, duplicates = dedup_pairs(candidates)
    print(f"  {len(kept):,} unique pairs after dedup ({len(duplicates)} dropped: "
          f"{sum(1 for d in duplicates if 'self-referencing' in d['reason'])} self-referencing, "
          f"{sum(1 for d in duplicates if 'duplicate of' in d['reason'])} duplicate confirmations)")

    title_cache = {}
    writeback_records = []
    title_failures = []

    for c in kept:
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

    if title_failures:
        print(f"\n  WARNING: {len(set(title_failures))} card(s) failed title extraction "
              f"(no '# Title' line found or file missing): {sorted(set(title_failures))[:5]}")

    print(f"\n{len(writeback_records):,} write-back records ready "
          f"({len(writeback_records) // 2:,} confirmed pairs x 2, reciprocal)")

    # per-card sanity: how many cards receive more than one new note?
    per_card_counts = defaultdict(int)
    for r in writeback_records:
        per_card_counts[r["target_file"]] += 1
    multi_note_cards = {k: v for k, v in per_card_counts.items() if v > 1}
    print(f"Cards receiving 2+ new notes in this pass: {len(multi_note_cards)}")

    report = {
        "meta": {
            "script": "phaseB_resonance_build_writeback.py",
            "confirmed_links_pre_dedup": len(candidates),
            "unresolved_card_references": len(unresolved_refs),
            "unique_pairs_after_dedup": len(kept),
            "duplicates_dropped": len(duplicates),
            "title_extraction_failures": sorted(set(title_failures)),
            "writeback_record_count": len(writeback_records),
            "cards_receiving_2plus_notes": len(multi_note_cards),
        },
        "unresolved_card_references_detail": unresolved_refs,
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

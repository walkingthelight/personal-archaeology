#!/usr/bin/env python3
"""Acts on Call B's `misfile_flag` findings from the Essay Subfolder
Classification pass (`Facebook Cataloguing — Essay Subfolder Classification
— Spec for Code.md`, §3.2): moves live cards out of `Essays/Self &
Psychology/` into the subfolder the model determined they actually belong
in. Carlos, 2026-09-20: accept the model's determination without manual
review, given the 40.5% misfile rate (491/1213) reads as a genuine,
large-scale mis-filing problem rather than the model being trigger-happy on
spot-check.

Two contamination patterns filtered out first (via
pa.passes.facebook_essays_subfolder.is_genuine_misfile, imported
directly): (1) misfile_flag text that raises the possibility and then
rejects it ("...so no misfile") -- 4/491; (2) the literal word "none"
written instead of omitting the line -- another handful. Of the 487
genuinely-flagged cards, 419 name exactly one of the other 10 subfolders
cleanly; the remaining ~64 name two or more candidate folders without
committing to one -- that's not a real determination to act on, so those
are held back into a review sidecar rather than picked arbitrarily.

Follows the exact precedent and conventions of
`recategorize_speculative_to_standalone.py` (2026-09-08, 21 Fiction cards):
  - Card files moved byte-identical; `Card Modified Date` NOT bumped (a
    folder move is metadata, not a content edit, Carlos's original call).
  - No in-card provenance note -- the move's record of truth is this
    script's own report output plus the Project Log entry, not the card
    body itself.
  - Every live, path-keyed piece of archive infrastructure updated so
    nothing dangles; batch request/response/parsed files, Phase B
    experiment outputs, dedup analyses, resonance_writeback*, and *.bak_*
    files are deliberately left untouched (point-in-time records, per the
    same precedent).

Usage:
    ./facebook_essays_recategorize_misfiled.py --dry-run
    ./facebook_essays_recategorize_misfiled.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: ANTHROPIC_API_KEY
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa.passes import facebook_essays_subfolder as fr  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
CATALOG = ARCHIVE / "Catalog"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
OUT_DIR = ARCHIVE / "Excavation Tools" / "facebook_essays_subfolder"

PARSED_PATH = OUT_DIR / "full_parsed.jsonl"
AMBIGUOUS_OUT = OUT_DIR / "callB_misfile_ambiguous_review.jsonl"

SRC_SUB = "Self & Psychology"
FOLDERS = [
    "Family, Grief & Memory", "Media & Pop Culture Criticism", "Philosophy & Frameworks",
    "Politics, Law & Society", "Queer Identity & Bear Culture", "Race, Language & Latino Identity",
    "Relationships & Love", "Sports", "Work, Money & Ambition", "Writing, Voice & Craft",
]

# Live, path-keyed infra confirmed by direct inspection (2026-09-20) to
# reference "Essays/Self & Psychology/<filename>" paths. Excludes anything
# matching the precedent's frozen categories (batch request/response/
# manifest/parsed files, Phase B experiment outputs, dedup analyses,
# resonance_writeback*, *.bak_*, *_deprecated, dated inventory snapshots).
PLAIN_REPLACE_FILES = [
    "tags_index.json",
    "tags_index_reconciled.json",
    "tags_index_reconcile_coverage.json",
    "persons_index.json",
    "tag_candidates_queue.json",
    "card_uid_index.jsonl",
    "dayone_facebook_duplicates.jsonl",
    "named_file_dispositions.json",
    "source_resolvability_report.json",
    "source_files_backfill_report.json",
    "bold_source_recovery_report.json",
    "nocitation_draft_match_report.json",
    "essay_draft_exclusion_audit.json",  # uses an "Ideas/Essays/..." path prefix variant -- handled below
    "writings_fuller_draft_rewrite_report.json",
]


def load_moves():
    rows = [json.loads(l) for l in PARSED_PATH.open(encoding="utf-8")]
    call_b = [r for r in rows if r["call"] == "B"]
    genuine = [r for r in call_b if r["record"] and fr.is_genuine_misfile(r["record"].get("misfile_flag"))]

    resolved, ambiguous = [], []
    for r in genuine:
        text = r["record"]["misfile_flag"]
        hits = [f for f in FOLDERS if f in text]
        if len(hits) == 1:
            resolved.append((r["filename"], hits[0], text))
        else:
            ambiguous.append({"filename": r["filename"], "uid": r["uid"], "candidates": hits, "misfile_flag": text})
    return resolved, ambiguous


def update_phaseb_embeddings(path_map, dry):
    p = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
    if not p.exists():
        print("phaseB_embeddings.jsonl: not found, skipped")
        return
    lines = p.read_text(encoding="utf-8").splitlines()
    changed = 0
    out = []
    for ln in lines:
        if not ln.strip():
            out.append(ln)
            continue
        d = json.loads(ln)
        old_key = d.get("key")
        if old_key in path_map:
            d["key"] = path_map[old_key]
            d["subfolder"] = path_map[old_key].split("/")[1]
            changed += 1
            out.append(json.dumps(d, ensure_ascii=False))
        else:
            out.append(ln)
    print(f"phaseB_embeddings.jsonl: {changed} rows updated")
    if not dry:
        p.write_text("\n".join(out) + "\n", encoding="utf-8")


def _expanded_pairs(path_map):
    """A path containing a literal double-quote (13 of the 418 moved
    filenames, e.g. `Five Reasons "More" Isn't Happening.md`) appears
    JSON-escaped (\\") inside every JSON/JSONL registry -- a plain-text
    replace using the unescaped path silently misses those rows. Expand
    every pair with its JSON-escaped variant too, longest-first so the
    escaped form (a superstring of the unescaped one) is tried first and
    isn't partially matched by the shorter unescaped pattern first."""
    pairs = []
    for old, new in path_map.items():
        escaped_old, escaped_new = old.replace('"', '\\"'), new.replace('"', '\\"')
        if escaped_old != old:
            pairs.append((escaped_old, escaped_new))
        pairs.append((old, new))
    return pairs


def update_resonance_registry(path_map, dry):
    p = ARCHIVE_INDEX / "resonance_links_registry.jsonl"
    if not p.exists():
        print("resonance_links_registry.jsonl: not found, skipped")
        return
    raw = p.read_text(encoding="utf-8")
    hits = 0
    for old, new in _expanded_pairs(path_map):
        c = raw.count(old)
        hits += c
        raw = raw.replace(old, new)
    print(f"resonance_links_registry.jsonl: {hits} path strings replaced")
    if not dry:
        p.write_text(raw, encoding="utf-8")


def update_plain_replace_files(path_map, dry):
    ideas_path_map = {f"Ideas/{old}": f"Ideas/{new}" for old, new in path_map.items()}
    all_pairs = _expanded_pairs(path_map) + _expanded_pairs(ideas_path_map)
    for name in PLAIN_REPLACE_FILES:
        p = ARCHIVE_INDEX / name
        if not p.exists():
            print(f"{name}: (not found, skipped)")
            continue
        raw = p.read_text(encoding="utf-8")
        h = 0
        for old, new in all_pairs:
            h += raw.count(old)
            raw = raw.replace(old, new)
        print(f"{name}: {h} path strings replaced")
        if h and not dry:
            p.write_text(raw, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dry = args.dry_run

    resolved, ambiguous = load_moves()
    print(f"Cleanly resolved moves: {len(resolved)}")
    print(f"Held back as ambiguous (2+ candidate folders named): {len(ambiguous)}")

    by_dest = {}
    for fn, dest, _ in resolved:
        by_dest.setdefault(dest, []).append(fn)
    for dest, fns in sorted(by_dest.items(), key=lambda kv: -len(kv[1])):
        print(f"  -> {dest}: {len(fns)}")

    # sanity: source exists, destination doesn't already have a same-named file
    # (a real collision -- two independently-titled cards sharing a filename,
    # not a duplicate to merge per Phase 2 §5 -- is held out for a manual
    # look rather than silently overwritten or used to abort the whole run)
    ok = True
    path_map = {}
    collisions = []
    to_move = []
    src_dir = CATALOG / "Essays" / SRC_SUB
    for fn, dest, text in resolved:
        src = src_dir / fn
        dst = CATALOG / "Essays" / dest / fn
        if not src.exists():
            print(f"  !! missing source: {fn}")
            ok = False
            continue
        if dst.exists():
            print(f"  !! title collision, held out: Essays/{dest}/{fn} already exists")
            collisions.append({"filename": fn, "destination": dest, "misfile_flag": text})
            continue
        path_map[f"Essays/{SRC_SUB}/{fn}"] = f"Essays/{dest}/{fn}"
        to_move.append((fn, dest))
    if not ok:
        print("aborting -- fix the above first.")
        return 1

    print(f"\n{len(path_map)} files to move ({len(collisions)} held out as title collisions).")

    for fn, dest in to_move:
        old = src_dir / fn
        new = CATALOG / "Essays" / dest / fn
        if not dry:
            old.rename(new)
    print("card files moved." if not dry else "(dry run -- no files moved)")

    update_phaseb_embeddings(path_map, dry)
    update_resonance_registry(path_map, dry)
    update_plain_replace_files(path_map, dry)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with AMBIGUOUS_OUT.open("w", encoding="utf-8") as f:
        for row in ambiguous:
            f.write(json.dumps({**row, "hold_reason": "multiple candidate folders named"}, ensure_ascii=False) + "\n")
        for row in collisions:
            f.write(json.dumps({**row, "hold_reason": "title collision with existing card"}, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(ambiguous) + len(collisions)} held-back rows to {AMBIGUOUS_OUT}")

    # structural check
    total_after = sum(1 for _ in (CATALOG / "Essays").rglob("*.md"))
    print(f"\nTotal live Essays cards after move: {total_after} (should be unchanged from before)")

    print("\nDRY RUN — nothing written." if dry else "\nDONE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

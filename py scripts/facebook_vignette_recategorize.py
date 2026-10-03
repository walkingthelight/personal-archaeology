#!/usr/bin/env python3
"""Acts on the Vignette Subcategory Classification pass's clustering
results (`facebook_vignette_cluster.py`'s output, complete-linkage
corrected). Carlos, 2026-09-21: threshold for a real promoted subfolder is
5+ converging entries (not the spec's original 3+); the 87-unit dream
family goes to the ALREADY-EXISTING `Dream Transcriptions` subfolder (not a
new one -- the spec's own claim that "Fiction has no equivalent pre-
existing sub-taxonomy for vignettes at all" turned out to be wrong in this
one specific case); everything else -- every cluster below 5, every true
singleton -- moves to a new `Assorted Fiction Material` folder, which
replaces `Character Studies & Vignettes` as the catch-all's real name
(Carlos's explicit call: "replace almost all of it," matching this pass's
original goal of shrinking the 60.3% catch-all honestly rather than
relabeling a slice of it).

Only the 839 EXISTING live cards physically move (this script's job); the
483 new Facebook drafts are still-staged data whose corrected `subfolder`
value is written to a separate resolution file, no live file involved.

Six new promoted subfolders (37 units total, all display names chosen by
Code, house-style matching e.g. "Theater & Scripted Scenes"):
  workplace-banter-scene (9)              -> Workplace & Office Banter
  therapy-session-dialogue (7)            -> Therapy Session Scenes
  piano-bar-banter-scene (6)              -> Piano Bar Scenes
  text-message-banter-scene (5)           -> Text & Chat Exchanges
  comic-dialogue-punchline (5)            -> Comic Dialogue & Punchlines
  internal-dialogue-self-interrogation (5) -> Internal Dialogue & Self-Interrogation

Follows the exact `recategorize_speculative_to_standalone.py` (2026-09-08)
/ `facebook_essays_recategorize_misfiled.py` (2026-09-20) precedent:
byte-identical file moves, `Card Modified Date` NOT bumped (a folder move
is metadata, not content), every live path-keyed registry updated,
batch/report/dedup/Phase-B-experiment files left frozen.

KNOWN GAP, left deliberately unaddressed here, same as the Fiction
precedent's own "pre-existing drift noted for Desktop, not addressed here":
`story_idea_inventory.md` already carries stale counts predating this
session (`Character Studies & Vignettes` shows 833 vs. the real 839; the
2026-09-20 Essay move was never applied to it either -- `Self & Psychology`
still shows 1,208 instead of ~795). Reassigning its per-card bullets to
newly-created sections correctly requires the same section-cut-and-append
logic as the Fiction precedent, but that logic has no notion of a *new*
section it must create from nothing -- attempting it here risked leaving
the file in a worse, partially-updated state. Flagged for a dedicated
full-inventory rebuild rather than incremental patching.

Usage:
    ./facebook_vignette_recategorize.py --dry-run
    ./facebook_vignette_recategorize.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
CATALOG = ARCHIVE / "Catalog"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
OUT_DIR = ARCHIVE / "Excavation Tools" / "facebook_vignette_subcategory"

SRC_SUB = "Character Studies & Vignettes"
DESTINATIONS_PATH = OUT_DIR / "existing_card_destinations.json"
NEW_SUBFOLDERS = {
    "Workplace & Office Banter", "Therapy Session Scenes", "Piano Bar Scenes",
    "Text & Chat Exchanges", "Comic Dialogue & Punchlines", "Internal Dialogue & Self-Interrogation",
    "Assorted Fiction Material",
}

PLAIN_REPLACE_FILES = [
    "tags_index.json", "tags_index_reconciled.json", "tags_index_reconcile_coverage.json",
    "persons_index.json", "tag_candidates_queue.json", "card_uid_index.jsonl",
    "dayone_facebook_duplicates.jsonl", "source_resolvability_report.json",
    "source_files_backfill_report.json", "bold_source_recovery_report.json",
    "nocitation_draft_match_report.json", "writings_fuller_draft_rewrite_report.json",
    "fiction_scoring_exclusion_audit.json",
]


def _expanded_pairs(path_map):
    pairs = []
    for old, new in path_map.items():
        escaped_old, escaped_new = old.replace('"', '\\"'), new.replace('"', '\\"')
        if escaped_old != old:
            pairs.append((escaped_old, escaped_new))
        pairs.append((old, new))
    return pairs


def update_phaseb_embeddings(path_map, dry):
    p = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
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
            d["subfolder"] = path_map[old_key].split("/", 1)[1]
            changed += 1
            out.append(json.dumps(d, ensure_ascii=False))
        else:
            out.append(ln)
    print(f"phaseB_embeddings.jsonl: {changed} rows updated")
    if not dry:
        p.write_text("\n".join(out) + "\n", encoding="utf-8")


def update_resonance_registry(path_map, dry):
    p = ARCHIVE_INDEX / "resonance_links_registry.jsonl"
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

    existing_pop = {r["uid"]: r for r in (json.loads(l) for l in (OUT_DIR / "vignette_population_existing.jsonl").open())}
    destinations = json.loads(DESTINATIONS_PATH.read_text(encoding="utf-8"))

    src_dir = CATALOG / "Fiction" / SRC_SUB
    by_dest = {}
    for uid, dest in destinations.items():
        by_dest.setdefault(dest, []).append(existing_pop[uid]["filename"])

    print("Move plan:")
    for dest, fns in sorted(by_dest.items(), key=lambda kv: -len(kv[1])):
        print(f"  -> {dest}: {len(fns)}")

    ok = True
    path_map = {}
    for uid, dest in destinations.items():
        fn = existing_pop[uid]["filename"]
        src = src_dir / fn
        dst = CATALOG / "Fiction" / dest / fn
        if not src.exists():
            print(f"  !! missing source: {fn}")
            ok = False
            continue
        if dst.exists():
            print(f"  !! target already exists: Fiction/{dest}/{fn}")
            ok = False
            continue
        path_map[f"Fiction/{SRC_SUB}/{fn}"] = f"Fiction/{dest}/{fn}"
    if not ok:
        print("aborting -- fix the above first.")
        return 1

    print(f"\n{len(path_map)} files to move.")

    if not dry:
        for dest in NEW_SUBFOLDERS:
            (CATALOG / "Fiction" / dest).mkdir(parents=True, exist_ok=True)

    for uid, dest in destinations.items():
        fn = existing_pop[uid]["filename"]
        old = src_dir / fn
        new = CATALOG / "Fiction" / dest / fn
        if not dry:
            old.rename(new)
    print("card files moved." if not dry else "(dry run -- no files moved)")

    update_phaseb_embeddings(path_map, dry)
    update_resonance_registry(path_map, dry)
    update_plain_replace_files(path_map, dry)

    remaining = list(src_dir.glob("*.md")) if src_dir.exists() else []
    print(f"\nRemaining files in {SRC_SUB}: {len(remaining)} (should be 0)")
    total_after = sum(1 for _ in (CATALOG / "Fiction").rglob("*.md"))
    print(f"Total live Fiction cards after move: {total_after} (should be unchanged)")

    print("\nDRY RUN — nothing written." if dry else "\nDONE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

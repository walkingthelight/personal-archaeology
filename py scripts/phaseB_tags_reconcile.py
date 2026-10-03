#!/usr/bin/env python3
"""
phaseB_tags_reconcile.py

Step 0 of "Tag/Motif Edge Merge — Additive Candidate Generation.md" (corrected
spec, 2026-09-05). `tags_index.json` (5,667 entries) mixes three key types:
683 already-live archive paths, 2,536 bare LiveJournal post_ids, and 2,448
32-char hex Day One ids -- confirmed via each entry's own `provenance` field.
Only the 683 path-keyed entries are directly usable; the rest need
reconciliation to a live archive path before any edge generation can start.

CORRECTED after an initial bug: the print files' `post_id` field is not
uniformly numeric -- `dtc_step2_print_essays.jsonl`/`dtc_step2_print_fiction
.jsonl` carry a 32-char hex STRING post_id for every Day One-sourced record
(1,864 + 584 = 2,448, exactly matching the hex-keyed tags_index population),
alongside the numeric LiveJournal ones. The first version of this script only
ever inspected each file's first record (numeric) and wrongly assumed the
whole field was int-typed, so it never even attempted to resolve the
hex-keyed population -- not a genuine data gap, a join bug. Both id types now
flow through the identical resolution path below, keyed as strings throughout.

Resolution strategy per post_id (numeric or hex, treated identically), in order:
  1. Build every candidate path directly from each source record's own
     category/target_subfolder/filename fields.
  2. Exact match against the live archive -> resolved.
  3. If no exact match: fall back to a unique-filename search across the
     live archive. This is necessary, not optional -- ALL 589 records in
     step2_print_phaseA_fiction.jsonl are stamped category="_TBD" (Phase A's
     original fiction printing dumped everything there), and _TBD is now
     EMPTY (confirmed) -- a later reclassification pass
     (phaseA_fiction_tbd_reclassify.py, applied 2026-07-30 per INVENTORY.md)
     moved all of them into real Fiction subfolders. Without this fallback,
     none of those 589 would resolve despite unambiguously still existing
     live. A unique filename match is used only when it is unique; 0 or 2+
     filename matches are reported as unresolved/ambiguous, never guessed.
  4. A post_id resolving to 2+ DISTINCT live paths across all source
     records is reported as genuinely ambiguous and excluded -- per the
     spec's explicit "do not guess or silently pick one." No attempt is
     made to disambiguate via the tags_index entry's own (inconsistently
     formatted) category field, even though that might work for some --
     left for a human decision, not a script's judgment call.
  5. A post_id resolving to 0 live paths is cross-checked (diagnostic only,
     never for resolution) against essay_draft_manifest.json /
     fiction_scoring_manifest.json to give a more useful reason than
     "unknown" where possible (e.g. "entered fiction_scoring drafting but
     never printed -- likely a dropped/duplicate draft").

The already-path-keyed 683 entries get a secondary check: confirm the path
still exists live as-is (a card could have been renamed/moved since tagging,
independent of the post_id problem).

Output: tags_index_reconciled.json, keyed uniformly by live archive path --
a standing sidecar artifact, not a throwaway intermediate (per spec).

Usage:
    python3 phaseB_tags_reconcile.py --dry-run
    python3 phaseB_tags_reconcile.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: stdlib only
"""

import argparse
import datetime as dt
import json
import re
import time
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS_BASE = BASE / "Catalog"
JTI = BASE / "Archive Index"

TAGS_INDEX_PATH = JTI / "tags_index.json"
RECONCILED_OUT_PATH = JTI / "tags_index_reconciled.json"
COVERAGE_REPORT_PATH = JTI / "tags_index_reconcile_coverage.json"

PRINT_FILES = [
    JTI / "dtc_step2_print_essays.jsonl",
    JTI / "dtc_step2_print_fiction.jsonl",
    JTI / "step2_print_phaseA_essays.jsonl",
    JTI / "step2_print_phaseA_fiction.jsonl",
]
CROSSCHECK_MANIFESTS = {
    "essay_draft_manifest.json": JTI / "essay_draft_manifest.json",
    "fiction_scoring_manifest.json": JTI / "fiction_scoring_manifest.json",
}

ID_KEY_RE = re.compile(r"^(Essays|Fiction)/([0-9A-F]{32}|\d+)$")


# --------------------------------------------------------------------------
# Live archive index
# --------------------------------------------------------------------------
def build_live_index():
    exact = set()
    by_filename = defaultdict(list)
    for sub in ("Essays", "Fiction", "_TBD"):
        d = IDEAS_BASE / sub
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            rel = str(p.relative_to(IDEAS_BASE))
            exact.add(rel)
            by_filename[p.name].append(rel)
    return exact, by_filename


# --------------------------------------------------------------------------
# Print-file loading + resolution
# --------------------------------------------------------------------------
TRACK_BY_FILENAME = {
    "dtc_step2_print_essays.jsonl": "Essays",
    "step2_print_phaseA_essays.jsonl": "Essays",
    "dtc_step2_print_fiction.jsonl": "Fiction",
    "step2_print_phaseA_fiction.jsonl": "Fiction",
}


def load_print_records():
    """Each record is tagged with its _track (Essays/Fiction) based on which
    source file it came from -- NOT its own `category` field, which for the
    589 stale _TBD fiction records doesn't say "Fiction" at all. The track
    reflects which tagging pass produced it, matching the tags_index key's
    own category prefix exactly (see the same-post_id-two-tracks note below)."""
    records = []
    for path in PRINT_FILES:
        if not path.exists():
            raise SystemExit(f"Required reconciliation source not found: {path}")
        track = TRACK_BY_FILENAME[path.name]
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                r["_source_file"] = path.name
                r["_track"] = track
                records.append(r)
    return records


def constructed_path(record):
    category = record.get("category", "")
    subfolder = record.get("target_subfolder", "")
    filename = record.get("filename", "")
    if subfolder:
        return f"{category}/{subfolder}/{filename}"
    return f"{category}/{filename}"


def resolve_record(record, live_exact, live_by_filename):
    """Returns (resolved_path_or_None, method, detail)."""
    cpath = constructed_path(record)
    if cpath in live_exact:
        return cpath, "exact", None

    filename = record.get("filename", "")
    matches = live_by_filename.get(filename, [])
    if len(matches) == 1:
        return matches[0], "filename_fallback", f"constructed path {cpath!r} not live; unique filename match"
    if len(matches) == 0:
        return None, "unresolved", f"constructed path {cpath!r} not live; no live file named {filename!r}"
    return None, "ambiguous_filename", f"constructed path {cpath!r} not live; filename {filename!r} matches {len(matches)} live files: {matches}"


def build_post_id_resolution(records, live_exact, live_by_filename):
    """Returns dict: (track, post_id) -> {resolved_paths: set, detail: [...]}

    Keyed by (track, post_id), not post_id alone: Phase A drafted essay and
    fiction candidates from the same source posts as two INDEPENDENT tracks
    (confirmed -- tags_index.json carries separate "Essays/<id>" and
    "Fiction/<id>" entries for the same post_id in every sampled case). Two
    different, both-legitimate cards from one post_id is not the same thing
    as one tagging record being ambiguous about which card it means -- the
    key's own category prefix already says which track it's from."""
    by_post = defaultdict(lambda: {"resolved_paths": set(), "detail": []})
    for r in records:
        # str(): post_id is int for LiveJournal-sourced records, a 32-char hex
        # string for Day One-sourced records within the SAME print files --
        # both need to key identically against tags_index's id string.
        track_post = (r["_track"], str(r["post_id"]))
        path, method, note = resolve_record(r, live_exact, live_by_filename)
        entry = by_post[track_post]
        if path:
            entry["resolved_paths"].add(path)
        entry["detail"].append({
            "source_file": r["_source_file"],
            "title": r.get("title"),
            "constructed_path": constructed_path(r),
            "method": method,
            "resolved_path": path,
            "note": note,
        })
    return by_post


def load_crosscheck_manifests():
    manifests = {}
    for name, path in CROSSCHECK_MANIFESTS.items():
        if path.exists():
            with path.open(encoding="utf-8") as f:
                manifests[name] = json.load(f)
    return manifests


def crosscheck_reason(post_id, manifests):
    hits = []
    for name, data in manifests.items():
        key = f"post_{post_id}"
        if key in data:
            hits.append(name)
    if hits:
        return f"post_id found in {', '.join(hits)} (entered drafting) but never resolved to a live file -- likely a dropped/duplicate/never-finalized draft"
    return "post_id not found in any print file or cross-check manifest -- unexplained gap"


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="compute and report, write no files")
    args = parser.parse_args()

    if not TAGS_INDEX_PATH.exists():
        raise SystemExit(f"Required input not found: {TAGS_INDEX_PATH}")

    t0 = time.time()

    print(f"Loading tags_index.json ...")
    with TAGS_INDEX_PATH.open(encoding="utf-8") as f:
        tags_index = json.load(f)
    print(f"  {len(tags_index):,} entries")

    path_keyed = {k: v for k, v in tags_index.items() if k.endswith(".md")}
    id_keyed = {k: v for k, v in tags_index.items() if ID_KEY_RE.match(k)}
    unclassified = {k: v for k, v in tags_index.items()
                     if k not in path_keyed and k not in id_keyed}
    numeric_id_count = sum(1 for k in id_keyed if k.split("/")[-1].isdigit())
    hex_id_count = len(id_keyed) - numeric_id_count
    print(f"  path-keyed: {len(path_keyed):,}  id-keyed: {len(id_keyed):,} "
          f"(numeric/LiveJournal: {numeric_id_count:,}, hex/Day One: {hex_id_count:,})  "
          f"unclassified: {len(unclassified):,}")
    if unclassified:
        print(f"  WARNING: {len(unclassified)} keys didn't match any known pattern: "
              f"{list(unclassified.keys())[:5]}")

    print(f"\nBuilding live archive index ...")
    live_exact, live_by_filename = build_live_index()
    print(f"  {len(live_exact):,} live cards (Essays + Fiction + _TBD)")

    # ---- secondary check on the 683 path-keyed entries ---------------------
    print(f"\n--- Secondary check: path-keyed entries still live? ---")
    path_keyed_stale = {}
    path_keyed_valid = {}
    for k, v in path_keyed.items():
        if k in live_exact:
            path_keyed_valid[k] = v
        else:
            path_keyed_stale[k] = v
    print(f"  valid (still live): {len(path_keyed_valid):,}")
    print(f"  stale (no longer live): {len(path_keyed_stale):,}")
    if path_keyed_stale:
        print(f"  sample stale: {list(path_keyed_stale.keys())[:5]}")

    # ---- reconcile id-keyed population (numeric LiveJournal + hex Day One) --
    print(f"\n--- Step 0: reconciling {len(id_keyed):,} id-keyed entries "
          f"({numeric_id_count:,} numeric + {hex_id_count:,} hex) ---")
    print("Loading print-file reconciliation sources ...")
    records = load_print_records()
    print(f"  {len(records):,} total print records across 4 source files")

    post_id_resolution = build_post_id_resolution(records, live_exact, live_by_filename)
    print(f"  {len(post_id_resolution):,} distinct post_ids across all print files")

    manifests = load_crosscheck_manifests()
    print(f"  loaded {len(manifests)} cross-check manifest(s) for diagnostic-only use")

    resolved_count = 0
    ambiguous_count = 0
    not_in_print_files_count = 0
    zero_resolved_count = 0
    reconciled_from_post_id = {}
    coverage_detail = {"resolved": [], "ambiguous": [], "unresolved": []}

    for key, entry in id_keyed.items():
        m = ID_KEY_RE.match(key)
        track, post_id = m.group(1), m.group(2)  # kept as string -- may be numeric or hex
        track_post = (track, post_id)

        if track_post not in post_id_resolution:
            not_in_print_files_count += 1
            reason = crosscheck_reason(post_id, manifests)
            coverage_detail["unresolved"].append({"tags_index_key": key, "post_id": post_id, "track": track, "reason": reason})
            continue

        paths = post_id_resolution[track_post]["resolved_paths"]
        if len(paths) == 1:
            resolved_path = next(iter(paths))
            reconciled_from_post_id[resolved_path] = entry
            resolved_count += 1
            coverage_detail["resolved"].append({"tags_index_key": key, "post_id": post_id, "track": track, "resolved_path": resolved_path})
        elif len(paths) == 0:
            zero_resolved_count += 1
            reason = crosscheck_reason(post_id, manifests)
            coverage_detail["unresolved"].append({
                "tags_index_key": key, "post_id": post_id, "track": track, "reason": reason,
                "attempted": post_id_resolution[track_post]["detail"],
            })
        else:
            ambiguous_count += 1
            coverage_detail["ambiguous"].append({
                "tags_index_key": key, "post_id": post_id, "track": track,
                "candidate_paths": sorted(paths),
                "detail": post_id_resolution[track_post]["detail"],
            })

    print(f"  resolved: {resolved_count:,}")
    print(f"  ambiguous (2+ distinct live paths): {ambiguous_count:,}")
    print(f"  post_id not found in any print file: {not_in_print_files_count:,}")
    print(f"  post_id found in print files but 0 resolved live: {zero_resolved_count:,}")

    # ---- assemble tags_index_reconciled.json --------------------------------
    reconciled = dict(path_keyed_valid)
    collisions = 0
    for path, entry in reconciled_from_post_id.items():
        if path in reconciled:
            collisions += 1
        reconciled[path] = entry

    if collisions:
        print(f"\n  NOTE: {collisions} post_id resolutions landed on a path already covered "
              f"by a path-keyed entry -- post_id version overwrote it (last-write-wins, "
              f"flagged here since it wasn't specified which should win).")

    live_card_count = len(live_exact)
    coverage_pct = len(reconciled) / live_card_count * 100 if live_card_count else 0

    runtime = time.time() - t0

    print(f"\n{'=' * 70}")
    print(f"FINAL COVERAGE: {len(reconciled):,} / {live_card_count:,} live cards "
          f"({coverage_pct:.1f}%) have resolved tag data in tags_index_reconciled.json")
    print(f"Runtime: {runtime:.1f}s")

    coverage_report = {
        "meta": {
            "script": "phaseB_tags_reconcile.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Tag-Motif Edge Merge — Additive Candidate Generation.md (Step 0)",
            "tags_index_total_entries": len(tags_index),
            "tags_index_path_keyed": len(path_keyed),
            "tags_index_id_keyed": len(id_keyed),
            "tags_index_id_keyed_numeric_livejournal": numeric_id_count,
            "tags_index_id_keyed_hex_dayone": hex_id_count,
            "tags_index_unclassified": len(unclassified),
            "live_card_count": live_card_count,
            "path_keyed_secondary_check": {
                "valid": len(path_keyed_valid),
                "stale": len(path_keyed_stale),
                "stale_keys": sorted(path_keyed_stale.keys()),
            },
            "post_id_reconciliation": {
                "total_id_keyed": len(id_keyed),
                "resolved": resolved_count,
                "ambiguous": ambiguous_count,
                "post_id_not_in_print_files": not_in_print_files_count,
                "post_id_in_print_files_zero_resolved": zero_resolved_count,
                "path_collisions_with_path_keyed": collisions,
            },
            "final_coverage": {
                "reconciled_entries": len(reconciled),
                "live_card_count": live_card_count,
                "coverage_pct": round(coverage_pct, 1),
            },
            "runtime_seconds": round(runtime, 1),
        },
        "detail": coverage_detail,
    }

    if args.dry_run:
        print(f"\n[dry-run] would write {len(reconciled):,} entries to {RECONCILED_OUT_PATH.name}")
        print(f"[dry-run] would write coverage report to {COVERAGE_REPORT_PATH.name}")
    else:
        with RECONCILED_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(reconciled, f, ensure_ascii=False, indent=2)
        print(f"\nWrote {RECONCILED_OUT_PATH}")
        with COVERAGE_REPORT_PATH.open("w", encoding="utf-8") as f:
            json.dump(coverage_report, f, ensure_ascii=False, indent=2)
        print(f"Wrote {COVERAGE_REPORT_PATH}")


if __name__ == "__main__":
    main()

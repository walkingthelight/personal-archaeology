#!/usr/bin/env python3
"""
recategorize_speculative_to_standalone.py

Carlos, 2026-09-08: 21 cards are mischaracterized as game/speculative-game
premises; they are ordinary standalone premises. Move them to
`Fiction/Standalone Premises/` and update every path-keyed piece of archive
infrastructure so nothing dangles.

  20 from  Fiction/Speculative & Game Premises/
   1 from  Fiction/Worldbuilding & Cosmology/   (Three Knights.md)
         → Fiction/Standalone Premises/

The card files themselves have no sub-category field (Category: is just
"Fiction"), so the move is the only card-level change. `Card Modified Date`
is NOT bumped — the card text is byte-identical (Carlos's call).

Updates:
  * the .md files (moved)
  * JTI_Batching/phaseB_embeddings.jsonl   — `key`, `subfolder`
  * JTI_Batching/resonance_links_registry.jsonl — `card_path` + nested
      `connections[].targets[].target_path`
  * Just_The_Ideas/story_idea_inventory.md  — move the bullets between
      sections, re-count the section headers
  * the recent path-bearing reports (source_resolvability_report.json,
      source_files_backfill_report.json, named_file_dispositions.json) —
      plain path string-replace

Historical snapshots (`2026.*.* story_idea_inventory.md`, `*.bak_*`, Phase B
experiment outputs, batch request/response files, Project Log) are left
untouched — they are point-in-time records.

Usage:
    python3 recategorize_speculative_to_standalone.py --dry-run
    python3 recategorize_speculative_to_standalone.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
INV = JTI / "story_idea_inventory.md"

DEST_SUB = "Standalone Premises"
MOVES = [  # (filename, source subfolder)
    *[(f, "Speculative & Game Premises") for f in [
        "Multiverse Megaman.md", "The Reality-Skipping Dog.md",
        "The Magi Crystal Idea.md", "Who-Whom Duel Magic.md",
        "three-day-undo.md", "The Belief-Powered Hero.md",
        "The Blank Squad.md", "Space Immortality.md",
        "Puzzle as Resistance.md", "Nano Sleep.md", "MBF Corps.md",
        "mars-colony-light-array.md", "Magic Is Real But Bullshit.md",
        "Little Mages.md", "Lightspeed Mages.md", "Initial State.md",
        "Hero Through Another's Eyes.md", "Cayde's Final Rest.md",
        "beyond-the-infinite.md", "ai-synthetic-voice-detection.md"]],
    ("Three Knights.md", "Worldbuilding & Cosmology"),
]

# Plain path-string replace. LIVE / consulted-going-forward infra + this
# session's own reports. Deliberately NOT touched: batch request/response
# files (*_requests / *_parsed / *_manifest / *_population), Phase B
# experiment outputs (*_experiment_results, *_subclustering_results,
# singleton_tier_handling_results, phaseB_edges_full, phaseB_candidates*,
# connected_components_*), all *.bak_*, *_deprecated, resonance_writeback.jsonl
# (the write-record), dedup_* — those are point-in-time records.
PLAIN_REPLACE_FILES = [
    "tags_index_reconciled.json",      # current tag index, path-keyed
    "tags_index.json",                 #   its pre-reconciliation sibling
    "source_resolvability_report.json",
    "source_files_backfill_report.json",
    "provenance_dates_report.json",
    "named_file_dispositions.json",
    "nocitation_draft_match_report.json",
    "bold_source_recovery_report.json",
]

FICTION = "Fiction"


def old_new_paths():
    pairs = []
    for fn, sub in MOVES:
        old = f"{FICTION}/{sub}/{fn}"
        new = f"{FICTION}/{DEST_SUB}/{fn}"
        pairs.append((fn, sub, old, new))
    return pairs


def h1(p):
    m = re.search(r"^#\s+(.+?)\s*$", p.read_text(encoding="utf-8"), re.M)
    return m.group(1).strip() if m else None


# ------------------------------------------------------------------ inventory
def section_span(text, header_prefix):
    m = re.search(rf"^{re.escape(header_prefix)}[^\n]*\n", text, re.M)
    if not m:
        return None
    start = m.end()
    nxt = re.search(r"^## ", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    return m.start(), start, end       # header_start, body_start, body_end


def bullets_in(body):
    return re.findall(r"^- \*\*.+?\*\*[^\n]*(?:\n(?!- |\n|## ).*)*", body, re.M)


def update_inventory(text, all_titles, dry):
    """all_titles: [card H1 title, ...] for every moved card.
    Scan EVERY '## ' section (the inventory has some pre-existing drift where
    a card's bullet sits under a different section than its file), cut any
    bullet matching a moved title, re-count that section, then append all the
    cut bullets to Standalone Premises."""
    report = []
    norm_titles = {re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
                   for t in all_titles}
    # the inventory body ends where the changelog starts (first '---' line
    # after the sections, or a line that's just italic changelog). Keep it
    # simple: only touch '## ' sections that contain '- **' bullets.
    section_hdrs = [m for m in re.finditer(r"^## .+?\((\d+)\)\s*$", text, re.M)]
    moved_bullets = []
    # process from the end so offsets stay valid
    dest_hdr = None
    for m in section_hdrs:
        name = re.match(r"^## (.+?) \(\d+\)", m.group(0)).group(1)
        if name == DEST_SUB:
            dest_hdr = m
    edits = []          # (hs, be, new_text)
    for m in section_hdrs:
        name = re.match(r"^## (.+?) \(\d+\)", m.group(0)).group(1)
        if name == DEST_SUB:
            continue
        bs = m.end()
        nxt = re.search(r"^## ", text[bs:], re.M)
        be = bs + nxt.start() if nxt else len(text)
        body = text[bs:be]
        if "- **" not in body:
            continue
        blocks = re.split(r"(?=^- \*\*)", body, flags=re.M)
        keep, cut = [], []
        for blk in blocks:
            bm = re.match(r"^- \*\*(.+?)\*\*", blk)
            if not bm:
                keep.append(blk)
                continue
            bt = re.sub(r"[^a-z0-9]+", " ", bm.group(1).lower()).strip()
            # exact, or the bullet is "<card title> (<parenthetical>)"
            if any(bt == nt or bt.startswith(nt + " ") for nt in norm_titles):
                cut.append(blk)
                report.append(f"  cut from {name}: {bm.group(1)}")
            else:
                keep.append(blk)
        if not cut:
            continue
        moved_bullets.extend(cut)
        new_body = "".join(keep)
        n = len(re.findall(r"^- \*\*", new_body, re.M))
        new_hdr = re.sub(r"\(\d+\)", f"({n})", m.group(0))
        edits.append((m.start(), be, new_hdr + "\n" + new_body))

    # apply section edits + the dest append, back-to-front
    span = section_span(text, f"## {DEST_SUB} (")
    hs, bs, be = span
    dest_hdr_line = re.match(r"^(## [^\n]*)\n", text[hs:]).group(1)
    dest_body = text[bs:be].rstrip("\n") + "\n" + "".join(
        (b if b.endswith("\n") else b + "\n") for b in moved_bullets)
    n = len(re.findall(r"^- \*\*", dest_body, re.M))
    dest_new = re.sub(r"\(\d+\)", f"({n})", dest_hdr_line) + "\n" + dest_body + "\n"
    edits.append((hs, be, dest_new))
    report.append(f"  added {len(moved_bullets)} bullets to {DEST_SUB} -> ({n})")

    for hs_, be_, new in sorted(edits, key=lambda e: -e[0]):
        text = text[:hs_] + new + text[be_:]
    return text, report


# ---------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dry = args.dry_run

    pairs = old_new_paths()
    path_map = {old: new for _, _, old, new in pairs}
    fn_set = {fn for fn, *_ in pairs}

    # ---- 1. sanity + collect titles
    titles_by_sub = {}
    ok = True
    for fn, sub, old, new in pairs:
        src = IDEAS / old
        dst = IDEAS / new
        if not src.exists():
            print(f"  !! missing: {old}")
            ok = False
            continue
        if dst.exists():
            print(f"  !! target exists: {new}")
            ok = False
            continue
        titles_by_sub.setdefault(sub, []).append(h1(src))
    if not ok:
        print("aborting — fix the above first.")
        return 1
    print(f"{len(pairs)} files to move -> Fiction/{DEST_SUB}/")
    for sub, ts in titles_by_sub.items():
        print(f"  from {sub}: {len(ts)}")

    # ---- 2. move files
    for fn, sub, old, new in pairs:
        print(f"  mv  {old}  ->  {new}")
        if not dry:
            shutil.move(str(IDEAS / old), str(IDEAS / new))

    # ---- 3. phaseB_embeddings.jsonl
    emb = JTI / "phaseB_embeddings.jsonl"
    lines = emb.read_text(encoding="utf-8").splitlines()
    changed = 0
    out = []
    for ln in lines:
        if not ln.strip():
            out.append(ln)
            continue
        d = json.loads(ln)
        if d.get("filename") in fn_set and d.get("subfolder") != DEST_SUB:
            d["key"] = f"{FICTION}/{DEST_SUB}/{d['filename']}"
            d["subfolder"] = DEST_SUB
            changed += 1
            out.append(json.dumps(d, ensure_ascii=False))
        else:
            out.append(ln)
    print(f"phaseB_embeddings.jsonl: {changed} rows updated")
    if not dry:
        emb.write_text("\n".join(out) + "\n", encoding="utf-8")

    # ---- 4. resonance_links_registry.jsonl  (plain path replace)
    reg = JTI / "resonance_links_registry.jsonl"
    raw = reg.read_text(encoding="utf-8")
    hits = 0
    for old, new in path_map.items():
        c = raw.count(old)
        hits += c
        raw = raw.replace(old, new)
    print(f"resonance_links_registry.jsonl: {hits} path strings replaced")
    if not dry:
        reg.write_text(raw, encoding="utf-8")

    # ---- 5. inventory
    inv_text = INV.read_text(encoding="utf-8")
    all_titles = [t for ts in titles_by_sub.values() for t in ts]
    new_inv, rep = update_inventory(inv_text, all_titles, dry)
    print("story_idea_inventory.md:")
    for r in rep:
        print(r)
    if not dry:
        INV.write_text(new_inv, encoding="utf-8")

    # ---- 6. live infra + this session's reports (plain path replace)
    for name in PLAIN_REPLACE_FILES:
        p = JTI / name
        if not p.exists():
            print(f"{name}: (not found, skipped)")
            continue
        raw = p.read_text(encoding="utf-8")
        h = 0
        for old, new in path_map.items():
            h += raw.count(old)
            raw = raw.replace(old, new)
        print(f"{name}: {h} path strings replaced")
        if h and not dry:
            p.write_text(raw, encoding="utf-8")

    print("\nDRY RUN — nothing written." if dry else "\nDONE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

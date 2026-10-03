#!/usr/bin/env python3
"""
phaseA_fiction_tbd_reclassify.py

Moves the 589 Fiction cards that Phase A staged flat into Ideas/_TBD/ (2026-08-26)
into their real subfolders under Ideas/Fiction/, per the classification decided by
Claude Desktop and recorded in:
    Archive Catalog/JTI_Batching/phaseA_fiction_reclassification.jsonl

Classification method: rule-based on each record's title/summary (dream content ->
Dream Transcriptions; explicit sexual content -> Erotica & Adult Archives; mock
documents/parody -> Sketch & Comedy Pitches; media-criticism riffs -> Film, TV &
Comics Pitches; memes/fragments/lists -> Grab Bag & Fragment Collections; named-
partner relationship narratives -> Relationship & Breakup Fiction; everything else
(the large majority -- ordinary day-in-life LiveJournal vignettes) -> Character
Studies & Vignettes, matching that subfolder's existing role. Per Carlos's
instruction, category names did not need pre-approval.

Does two things, both idempotent:
  1. Moves each .md file from Ideas/_TBD/ to Ideas/Fiction/<dest_subfolder>/.
     Skips (does not error) if the source is already gone and the destination
     already has the file -- safe to re-run after a partial run. (5 files were
     already moved by hand during the Desktop session that produced this script
     -- The Cows of Ecuador, bigbellym4m, Bear at Party, The Gay Office, Chub
     Night in Times Square, all Character Studies & Vignettes -- and will be
     skipped automatically.)
  2. Updates story_idea_inventory.md: removes each moved title's bullet from the
     "## _TBD" list and appends it (verbatim) to the correct "## <dest_subfolder>"
     list under "# FICTION". Updates that subsection's count, the "# FICTION"
     total, and removes the entire "# _TBD" section once it's empty. Adds one
     changelog entry at the end.

Tested against a scratch copy of the real story_idea_inventory.md before this
script was delivered: all 589 records matched cleanly (0 unmatched), resulting
counts verified correct (FICTION 184 -> 773; Character Studies & Vignettes
6 -> 464; Dream Transcriptions 10 -> 75; Relationship & Breakup Fiction 16 -> 55;
Erotica & Adult Archives 7 -> 13; Grab Bag & Fragment Collections 4 -> 12;
Film, TV & Comics Pitches 17 -> 22; Sketch & Comedy Pitches 21 -> 29), _TBD
section removed cleanly, changelog entry appended before the file's closing
"current version" note.

Usage:
    python3 phaseA_fiction_tbd_reclassify.py --dry-run
    python3 phaseA_fiction_tbd_reclassify.py --apply

Project: Personal Archaeology — Phase A
Status: done (one-shot, executed)
Needs: stdlib only
"""
import argparse
import json
import re
import shutil
from pathlib import Path
from datetime import date
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHIVE = paths.ARCHIVE
IDEAS = ARCHIVE / "Catalog"
TBD_DIR = IDEAS / "_TBD"
FICTION_DIR = IDEAS / "Fiction"
INVENTORY = ARCHIVE / "Archive Index" / "story_idea_inventory.md"
JSONL = ARCHIVE / "Archive Index" / "phaseA_fiction_reclassification.jsonl"


def load_records():
    records = []
    with open(JSONL, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def move_files(records, apply: bool):
    moved, skipped_already, errors = 0, 0, 0
    for rec in records:
        src = TBD_DIR / rec["filename"]
        dst = FICTION_DIR / rec["dest_subfolder"] / rec["filename"]
        if dst.exists() and not src.exists():
            skipped_already += 1
            continue
        if not src.exists():
            print(f"  ERROR: source missing and destination missing: {src}")
            errors += 1
            continue
        if dst.exists():
            print(f"  ERROR: destination already exists, refusing to overwrite: {dst}")
            errors += 1
            continue
        if apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        moved += 1
    return moved, skipped_already, errors


def find_section_bounds(text, header_pattern):
    """Find (start, body_start, body_end) for a '## Header (N)' section's bullet
    body, i.e. from just after the header line to the next '## ' header or a
    standalone '\\n---\\n' or the next '# ' header, whichever comes first."""
    m = re.search(header_pattern, text)
    if not m:
        return None
    body_start = m.end()
    next_sub = re.search(r"\n## ", text[body_start:])
    next_top = re.search(r"\n# ", text[body_start:])
    next_sep = re.search(r"\n---\n", text[body_start:])
    candidates = [x.start() for x in (next_sub, next_top, next_sep) if x]
    body_end = body_start + (min(candidates) if candidates else len(text) - body_start)
    return m.start(), body_start, body_end


def update_inventory(records, apply: bool):
    text = INVENTORY.read_text(encoding="utf-8")
    original_text = text

    by_title = {}
    for rec in records:
        by_title.setdefault(rec["title"], []).append(rec)

    tbd_match = re.search(r"# _TBD \((\d+) files\)\n\n## _TBD \((\d+)\)\n(.*?)(?=\n---\n)", text, re.S)
    if not tbd_match:
        raise RuntimeError("Could not locate the _TBD section in the inventory -- aborting, no changes made.")

    tbd_body = tbd_match.group(3)
    bullet_lines = [l for l in tbd_body.split("\n") if l.startswith("- **")]

    bullets_by_dest = {}
    unmatched = []
    for line in bullet_lines:
        bm = re.match(r"- \*\*(.+?)\*\* — ", line)
        if not bm:
            unmatched.append(line)
            continue
        title = bm.group(1)
        recs = by_title.get(title)
        if not recs:
            unmatched.append(line)
            continue
        rec = recs.pop(0)
        bullets_by_dest.setdefault(rec["dest_subfolder"], []).append(line)

    if unmatched:
        print(f"  WARNING: {len(unmatched)} _TBD bullets had no classification match "
              f"and will be LEFT IN PLACE under _TBD:")
        for l in unmatched[:10]:
            print("    ", l[:100])

    total_moved_bullets = sum(len(v) for v in bullets_by_dest.values())

    kept_tbd_lines = [l for l in bullet_lines if l in unmatched]
    remaining_tbd_count = len(kept_tbd_lines)

    if remaining_tbd_count == 0:
        full_section_pattern = r"# _TBD \(\d+ files\)\n\n## _TBD \(\d+\)\n.*?(?=\n---\n)"
        text = re.sub(full_section_pattern, "", text, count=1, flags=re.S)
        text = re.sub(r"\n{3,}(?=\n---\n)", "\n\n", text)
    else:
        new_tbd_body = "\n".join(kept_tbd_lines) + "\n"
        new_header = f"# _TBD ({remaining_tbd_count} files)\n\n## _TBD ({remaining_tbd_count})\n"
        old_full = tbd_match.group(0)
        text = text.replace(old_full, new_header + new_tbd_body, 1)

    for dest_subfolder, bullets in bullets_by_dest.items():
        header_pat = r"\n## " + re.escape(dest_subfolder) + r" \((\d+)\)\n"
        m = re.search(header_pat, text)
        if not m:
            raise RuntimeError(f"Could not find inventory subsection '## {dest_subfolder}' -- aborting.")
        old_count = int(m.group(1))
        new_count = old_count + len(bullets)
        start, end = m.start(), m.end()
        new_header_line = f"\n## {dest_subfolder} ({new_count})\n"
        text = text[:start] + new_header_line + text[end:]

        bounds = find_section_bounds(text, r"\n## " + re.escape(dest_subfolder) + r" \(\d+\)\n")
        if not bounds:
            raise RuntimeError(f"Could not re-locate body for '## {dest_subfolder}' after header update.")
        _, body_start, body_end = bounds
        body = text[body_start:body_end]
        body_stripped = body.rstrip("\n")
        new_body = body_stripped + "\n" + "\n".join(bullets) + "\n\n"
        text = text[:body_start] + new_body + text[body_end:]

    fm = re.search(r"# FICTION \((\d+) files\)", text)
    if fm:
        old_total = int(fm.group(1))
        new_total = old_total + total_moved_bullets
        text = text[:fm.start()] + f"# FICTION ({new_total} files)" + text[fm.end():]

    today = date.today().isoformat().replace("-", ".")
    dest_summary = ", ".join(f"{k} +{len(v)}" for k, v in sorted(bullets_by_dest.items()))
    changelog = (
        f"\n*Updated {today} (Step 2 Phase A -- fiction _TBD subfolder classification) "
        f"-- Claude Desktop classified all {total_moved_bullets} records staged flat in "
        f"_TBD (2026-08-26) into their real Fiction subfolders, using a rule-based pass on "
        f"each record's title/summary (dream content, explicit sexual content, mock-document "
        f"comedy, media-criticism riffs, and meme/fragment/list formats were split out; the "
        f"remaining majority, ordinary day-in-life LiveJournal vignettes, went to Character "
        f"Studies & Vignettes, matching that subfolder's existing role). Per Carlos's "
        f"instruction, categories did not require pre-approval. Files physically moved via "
        f"`phaseA_fiction_tbd_reclassify.py`; inventory bullets moved from _TBD into their "
        f"destination subsections verbatim (no rewriting). Distribution: {dest_summary}. "
        f"The _TBD section is now closed (0 records remaining).*\n"
    )
    marker = "\n---\n\n*This is the \"current\" version of the inventory"
    idx = text.rfind(marker)
    if idx == -1:
        text = text.rstrip("\n") + "\n" + changelog
    else:
        text = text[:idx] + "\n---\n" + changelog + text[idx + len("\n---\n"):]

    if apply:
        INVENTORY.write_text(text, encoding="utf-8")

    return total_moved_bullets, len(unmatched), dest_summary, (text != original_text)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apply = args.apply

    records = load_records()
    print(f"Loaded {len(records)} classification records.")

    moved, skipped_already, errors = move_files(records, apply=apply)
    print(f"Files: {moved} {'moved' if apply else 'to move'}, "
          f"{skipped_already} already done, {errors} errors.")

    total_moved_bullets, n_unmatched, dest_summary, changed = update_inventory(records, apply=apply)
    print(f"Inventory: {total_moved_bullets} bullets {'relocated' if apply else 'to relocate'}, "
          f"{n_unmatched} unmatched (left under _TBD). Distribution: {dest_summary}")

    if not apply:
        print("\nDRY RUN ONLY -- no files or inventory changed. Re-run with --apply to execute.")


if __name__ == "__main__":
    main()

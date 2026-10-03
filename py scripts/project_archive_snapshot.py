#!/usr/bin/env python3
"""Preventative-maintenance snapshot for Personal Archaeology, per Carlos's
2026-09-22 request -- guards against a repeat of this session's
`phaseB_candidates.jsonl` overwrite (a real mistake: a script ran without
backing up the file it was about to overwrite first).

Archives everything needed to REBUILD the catalog's structure/metadata AND
re-derive its cards from their real sources if something is ever lost --
not the live cards themselves (`Catalog/`), since archiving both would be
pure duplication (Carlos's own framing: "I imagine archiving the cards and
the JSON data would be redundant"). One tar, zstd-compressed (already
installed via Homebrew, no new software needed; also readable by 7-Zip if
ever needed off this Mac):

  - Archive Index/          -- every JSON/JSONL index, registry, and staged
                                deliverable, whole directory, no cherry-
                                picking (the point is a safety net, not a
                                curated subset).
  - Briefs and Documentation/Phase 1-4 - *.md -- the four living-reference
                                phase docs.
  - Project Log.md           -- the append-only project history.
  - Raw Source Data/<...>    -- ONLY the raw source files actually cited by
                                a live card's `source-uid:` (computed fresh
                                every run, not a fixed list -- grows as new
                                cards get printed). NOT the whole 32GB Raw
                                Source Data tree, which is ~94% already-
                                compressed media (video/photos) Carlos is
                                keeping for a separate project and has no
                                reason to duplicate here. Measured 2026-09-22:
                                1,960 cited files, 90MB raw, ~13MB compressed
                                -- small because most of Day One/LiveJournal/
                                etc. was triaged but never carded, and
                                because many cards share the same underlying
                                export file (one DayOne JSON holds many
                                entries, one Facebook export file holds
                                thousands of posts).

Together this makes the snapshot genuinely self-contained: `Archive Index/`
+ the cited raw sources is everything Card Structuring / the print step
actually read to build the current catalog, in one file.

Does NOT include Catalog/ (the live cards) or Excavation Tools/ (working
files/intermediate batch artifacts already narrated in Project Log.md, not
needed to reconstruct anything).

Output: _Project Archives/personal_archaeology_snapshot_<date>.tar.zst,
plus a README.md in that same folder (written once, not re-dated -- it
describes the snapshot series, not any one snapshot).

Usage:
    ./project_archive_snapshot.py            # today's snapshot
    ./project_archive_snapshot.py --level 19  # zstd compression level (default 19)

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

WORKING_FOLDER = paths.WORKING_FOLDER
ARCHAEOLOGY = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
CATALOG = ARCHAEOLOGY / "Catalog"
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive Index"
RSD = ARCHAEOLOGY / "Raw Source Data"
OUT_DIR = WORKING_FOLDER / "_Project Archives"

SOURCE_FILES_RE = re.compile(r"## Source Files\s*\n(.*?)(?=\n## |\Z)", re.MULTILINE | re.DOTALL)
SOURCE_UID_RE = re.compile(r"source-uid:([0-9a-fA-F-]{36})")

README_TEXT = """# Personal Archaeology — Preventative Snapshots

Each `personal_archaeology_snapshot_<date>.tar.zst` in this folder is a
point-in-time backup of the catalog's supporting data AND the raw sources
it was actually built from, taken so a repeat of 2026-09-22's mistake (a
script overwrote the live `phaseB_candidates.jsonl` without being backed up
first) costs a restore, not a permanent loss.

## What's inside each snapshot

- `Archive Index/` — every JSON/JSONL index, registry, and staged
  deliverable the catalog depends on (tags, resonance links, source UIDs,
  card UIDs, embeddings, Facebook Cataloguing's staged/structured drafts,
  everything). The whole directory, not a curated subset.
- `Briefs and Documentation/Phase 1 - Extraction.md` through
  `Phase 4 - Conservation.md` — the four living-reference phase docs.
- `Project Log.md` — the append-only project history.
- `Raw Source Data/<...>` — only the raw files actually cited by a live
  card's `source-uid:` line, recomputed fresh every run (not a fixed list).
  This is a small fraction of the full Raw Source Data tree (measured
  2026-09-22: 1,960 files, 90MB, ~13MB compressed) — most of Day One,
  LiveJournal, etc. was triaged but never carded, and one raw export file
  commonly backs many cards (a single DayOne JSON export holds many
  entries; a single Facebook export file holds thousands of posts).
  **Deliberately excludes the ~28GB of video/photo media** in Raw Source
  Data — that's not writing, it's not cited by any card, and Carlos is
  keeping it for a separate project; duplicating it here would be pure
  waste of both time and space.

Together, `Archive Index/` + the cited raw sources is everything the
catalog was actually built from — this snapshot is reproducible from
itself, without needing the live `Catalog/` or the full Raw Source Data
tree to make sense of it.

## What's deliberately NOT inside

- `Catalog/` (the live `.md` cards) — archiving both the cards and the
  index data pointing at them would be pure duplication. The cards
  themselves are the primary content; if this snapshot and the live
  Catalog both existed, the Catalog is the one that matters. This snapshot
  exists to protect the *supporting* data (indexes, registries, staged
  work, and the raw sources) that's easy to accidentally overwrite with a
  script and much more tedious to reconstruct than to just re-copy a
  folder.
- `Excavation Tools/` (per-pass working files, raw batch request/response
  payloads, clustering experiments) — historical/intermediate, already
  narrated in `Project Log.md`, not needed to reconstruct anything live.
- The ~28GB of video/photo media in `Raw Source Data/` not cited by any
  card — see above.

## Restoring from a snapshot

```bash
# see what's inside without extracting
zstd -dc personal_archaeology_snapshot_<date>.tar.zst | tar -tvf -

# extract everything to the current directory
zstd -dc personal_archaeology_snapshot_<date>.tar.zst | tar -xvf -

# extract just one file (e.g. the pre-mistake phaseB_candidates.jsonl)
zstd -dc personal_archaeology_snapshot_<date>.tar.zst | tar -xvf - "Archive Index/phaseB_candidates.jsonl"
```

Compressed with `zstd` (already on this Mac via Homebrew: `/opt/homebrew/bin/zstd`).
Also readable by 7-Zip (supports the `.zst`/`.tar` formats) if ever needed
on a machine without zstd installed.

## Known gaps (as of 2026-09-22)

- One cited source file is missing on disk: `Writings/_Posts/Titan_bedrock`
  (whatever card cites it has a dangling reference). Not fixed by this
  script — flagged in its console output every run, skipped rather than
  failing the whole snapshot.

## Cadence

Run `project_archive_snapshot.py` (in _Python Working Folder/py scripts) whenever a
significant chunk of new work lands in `Archive Index/` -- no fixed
schedule, just before/after anything that touches a lot of live data at
once (a big recategorization, a new corpus onboarding, etc.). Old
snapshots are not automatically pruned; delete by hand if this folder
grows large enough to matter.
"""


def find_cited_raw_files():
    """Every unique raw source FILE (locator, minus any #anchor) actually
    cited by a source-uid: line on a live card. Returns (relpaths, missing),
    both relative to Raw Source Data/."""
    uid_to_locators = {}
    for l in (ARCHIVE_INDEX / "source_uid_index.jsonl").open(encoding="utf-8"):
        r = json.loads(l)
        uid_to_locators[r["uid"]] = r.get("locators") or []

    cited_uids = set()
    for p in CATALOG.rglob("*.md"):
        text = p.read_text(encoding="utf-8")
        m = SOURCE_FILES_RE.search(text)
        if not m:
            continue
        cited_uids.update(SOURCE_UID_RE.findall(m.group(1)))

    unique_files = set()
    for uid in cited_uids:
        for loc in uid_to_locators.get(uid, []):
            unique_files.add(loc.split("#")[0])

    present, missing = [], []
    for f in sorted(unique_files):
        (present if (RSD / f).exists() else missing).append(f)
    return present, missing


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--level", type=int, default=19, help="zstd compression level (default 19)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    today = date.today().isoformat()
    out_path = OUT_DIR / f"personal_archaeology_snapshot_{today}.tar.zst"

    members = [
        "Archive Index",
        "Briefs and Documentation/Phase 1 - Extraction.md",
        "Briefs and Documentation/Phase 2 - Cataloguing.md",
        "Briefs and Documentation/Phase 3 - Curation.md",
        "Briefs and Documentation/Phase 4 - Conservation.md",
    ]
    for m in members:
        if not (ARCHAEOLOGY / m).exists():
            sys.exit(f"Missing expected member, aborting: {ARCHAEOLOGY / m}")
    project_log = WORKING_FOLDER / "Project Log.md"
    if not project_log.exists():
        sys.exit(f"Missing Project Log.md: {project_log}")

    print("Computing cited raw source files (fresh every run)...")
    cited_present, cited_missing = find_cited_raw_files()
    print(f"  cited raw files found on disk: {len(cited_present)}")
    if cited_missing:
        print(f"  cited raw files MISSING on disk (skipped, not fatal): {len(cited_missing)}")
        for f in cited_missing:
            print(f"    {f}")

    raw_source_members = [f"Raw Source Data/{f}" for f in cited_present]
    cited_bytes = sum((RSD / f).stat().st_size for f in cited_present)

    print(f"\nArchive root: {ARCHAEOLOGY}")
    print(f"Members: {members} + ../Project Log.md + {len(raw_source_members)} cited raw source files ({cited_bytes/1e6:.1f} MB)")
    print(f"Output: {out_path}")
    print(f"zstd level: {args.level}")

    if args.dry_run:
        print("\n--dry-run: not writing anything.")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "README.md").write_text(README_TEXT, encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'README.md'}")

    # tar from ARCHAEOLOGY (so paths inside are "Archive Index/...", "Briefs and
    # Documentation/Phase 1....md", "Raw Source Data/...") plus Project Log.md
    # from one level up, added via a second -C.
    tar_cmd = [
        "tar", "-cf", "-",
        "-C", str(ARCHAEOLOGY), *members, *raw_source_members,
        "-C", str(WORKING_FOLDER), "Project Log.md",
    ]
    zstd_cmd = ["zstd", f"-{args.level}", "-T0", "-f", "-o", str(out_path)]

    print("\nRunning tar | zstd (this can take a few minutes at level 19)...")
    tar_proc = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
    zstd_proc = subprocess.run(zstd_cmd, stdin=tar_proc.stdout)
    tar_proc.stdout.close()
    tar_proc.wait()

    if tar_proc.returncode != 0 or zstd_proc.returncode != 0:
        sys.exit(f"FAILED -- tar rc={tar_proc.returncode}, zstd rc={zstd_proc.returncode}")

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"\nWrote {out_path} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()

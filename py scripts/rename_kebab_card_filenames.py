#!/usr/bin/env python3
"""
rename_kebab_card_filenames.py

Carlos, 2026-09-08: rename every card whose filename uses dashes in place of
spaces (kebab-case slug, e.g. `three-day-undo.md`) to a proper title, so the
whole archive follows one convention (filename == the card's H1 title, the
style every other card already uses).

New filename = the card's own `# H1` line, sanitised for the filesystem
(`/` → ` - `). The H1 is already the real title, so nothing inside the card
changes — this is a pure rename. **`Card Modified Date` is NOT bumped**
(Carlos's call: a filename is not card content).

Path-keyed infrastructure updated so nothing dangles:
  * JTI_Batching/phaseB_embeddings.jsonl        (`key`, `filename`)
  * JTI_Batching/resonance_links_registry.jsonl (`card_path` + nested
      connections[].targets[].target_path)
  * JTI_Batching/tags_index_reconciled.json / tags_index.json  (path keys)
  * the recent source/citation reports

`story_idea_inventory.md` is title-keyed (bullets are `- **Title** — …`,
never the slug) and was checked to contain zero kebab `.md` path refs, so it
is left untouched. Frozen historical artifacts (batch request/response files,
Phase B experiment outputs, `.bak_*`, `_deprecated`, `resonance_writeback`)
are also left untouched.

Usage:
    python3 rename_kebab_card_filenames.py --dry-run
    python3 rename_kebab_card_filenames.py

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

KEBAB_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)+")
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)

# `dog-shaped-hole.md` (vlog-sourced, about Biscuit's kidney disease, 2026-07-09)
# and `The Dog-Shaped Hole.md` (Day One 2021-11-09, about rehoming a foster dog,
# 2026-08-29) share a title but are different cards — a resonance/merge call for
# Desktop, not something to force during a rename sweep. Left for Carlos.
SKIP = {"Essays/Family, Grief & Memory/dog-shaped-hole.md"}

PLAIN_REPLACE_FILES = [
    "phaseB_embeddings.jsonl",           # handled specially below too
    "resonance_links_registry.jsonl",
    "tags_index_reconciled.json",
    "tags_index.json",
    "source_resolvability_report.json",
    "source_files_backfill_report.json",
    "provenance_dates_report.json",
    "named_file_dispositions.json",
    "nocitation_draft_match_report.json",
    "bold_source_recovery_report.json",
]


def sanitize(title):
    t = title.replace("/", " - ").replace("\\", "-")
    t = re.sub(r"\s+", " ", t).strip().rstrip(". ")
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dry = args.dry_run

    renames = []          # (old_rel, new_rel, title)
    for p in sorted([_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        if not KEBAB_RE.fullmatch(p.stem):
            continue
        if str(p.relative_to(IDEAS)) in SKIP:
            print(f"  (skipping, flagged for Carlos: {p.relative_to(IDEAS)})")
            continue
        m = H1_RE.search(p.read_text(encoding="utf-8", errors="replace"))
        if not m:
            print(f"  !! no H1, skipping: {p.relative_to(IDEAS)}")
            continue
        new_name = sanitize(m.group(1)) + ".md"
        old_rel = str(p.relative_to(IDEAS))
        new_rel = str(p.relative_to(IDEAS).with_name(new_name))
        if old_rel == new_rel:
            continue
        renames.append((old_rel, new_rel, m.group(1)))

    # ---- collision check
    ok = True
    seen = {}
    for old_rel, new_rel, _ in renames:
        dst = IDEAS / new_rel
        if dst.exists():
            print(f"  !! target already exists: {new_rel}")
            ok = False
        if new_rel in seen:
            print(f"  !! two slugs map to {new_rel}: {seen[new_rel]} + {old_rel}")
            ok = False
        seen[new_rel] = old_rel
    if not ok:
        print("aborting — resolve collisions first.")
        return 1

    print(f"{len(renames)} kebab-case files to rename:\n")
    for old_rel, new_rel, _ in renames:
        print(f"  {Path(old_rel).name}")
        print(f"    -> {Path(new_rel).name}")

    if not dry:
        for old_rel, new_rel, _ in renames:
            shutil.move(str(IDEAS / old_rel), str(IDEAS / new_rel))

    # old -> new path, relative to Ideas/ (the form stored in the infra files)
    path_map = {old_rel: new_rel for old_rel, new_rel, _ in renames}

    # ---- phaseB_embeddings.jsonl : structured (key + filename)
    emb = JTI / "phaseB_embeddings.jsonl"
    lines = emb.read_text(encoding="utf-8").splitlines()
    old_by_key = {o: n for o, n in path_map.items()}
    changed = 0
    out = []
    for ln in lines:
        if not ln.strip():
            out.append(ln)
            continue
        d = json.loads(ln)
        if d.get("key") in old_by_key:
            new_rel = old_by_key[d["key"]]
            d["key"] = new_rel
            d["filename"] = Path(new_rel).name
            changed += 1
            out.append(json.dumps(d, ensure_ascii=False))
        else:
            out.append(ln)
    print(f"\nphaseB_embeddings.jsonl: {changed} rows updated")
    if not dry:
        emb.write_text("\n".join(out) + "\n", encoding="utf-8")

    # ---- everything else: plain path-string replace
    for name in PLAIN_REPLACE_FILES:
        if name == "phaseB_embeddings.jsonl":
            continue
        p = JTI / name
        if not p.exists():
            print(f"{name}: (not found, skipped)")
            continue
        raw = p.read_text(encoding="utf-8")
        h = 0
        is_json = name.endswith((".json", ".jsonl"))
        for old_rel, new_rel in path_map.items():
            # inside a JSON string the new path must be JSON-escaped — new
            # titles can contain `"` (e.g. `4'33" as Active Engagement`)
            new_for_json = json.dumps(new_rel)[1:-1] if is_json else new_rel
            for old_s, new_s in ((f'"{old_rel}"', f'"{new_for_json}"'),
                                 (old_rel, new_rel)):
                c = raw.count(old_s)
                if c:
                    h += c
                    raw = raw.replace(old_s, new_s)
                    break
        if is_json:
            try:
                (json.loads(raw) if name.endswith(".json")
                 else [json.loads(l) for l in raw.splitlines() if l.strip()])
            except Exception as e:
                print(f"{name}: !! would break JSON ({e}) — skipped")
                continue
        print(f"{name}: {h} path strings replaced")
        if h and not dry:
            p.write_text(raw, encoding="utf-8")

    print("\nDRY RUN — nothing written." if dry else "\nDONE.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

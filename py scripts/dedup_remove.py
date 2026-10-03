#!/usr/bin/env python3
"""
dedup_remove.py

One-off dedup cleanup: removes the 117 confirmed same-source-duplicate cards
identified via Phase B embeddings (see Project Log, 2026-08-29 dedup
investigation entries, and dedup_deletions.json in Archive Catalog/JTI_Batching/).

For each file in the deletion list:
  1. Removes its bullet from story_idea_inventory.md (matched by exact title,
     scoped to the file's own top-level category + subfolder section).
  2. Decrements that subsection's count and the top-level category total by 1.
  3. Moves the file to the OS Trash via `trash` (recoverable, not permanent rm).

Idempotent-ish: re-running after a partial run will simply find nothing to
remove for files already gone and skip them; inventory bullets already
removed are reported as not-found rather than erroring.

Usage:
    python3 dedup_remove.py --dry-run
    python3 dedup_remove.py --apply

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: programs: trash
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

ARCHIVE = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Catalog")
INVENTORY = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index/story_idea_inventory.md")
DELETIONS = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index/dedup_deletions.json")


def find_section_bounds(text, category, subfolder):
    top_header = f"# {category.upper()}"
    top_idx = text.find(top_header)
    if top_idx == -1:
        return None
    next_top = text.find("\n# ", top_idx + 1)
    section_end = next_top if next_top != -1 else len(text)
    section = text[top_idx:section_end]
    sub_pattern = re.compile(rf"^## {re.escape(subfolder)}\s*\((\d+)\)\s*$", re.MULTILINE)
    m = sub_pattern.search(section)
    if not m:
        return None
    return top_idx, m


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--deletions-file", default=str(DELETIONS))
    args = ap.parse_args()
    apply = args.apply

    deletions = json.load(open(args.deletions_file))
    print(f"Loaded {len(deletions)} files to remove.")

    text = INVENTORY.read_text(encoding="utf-8")

    removed_bullets, missing_files, missing_bullets, trashed = [], [], [], []

    for key in deletions:
        path = ARCHIVE / key
        parts = key.split("/")
        category = parts[0]
        subfolder = parts[1] if len(parts) > 2 else ""

        if not path.exists():
            missing_files.append(key)
            continue

        content = path.read_text(encoding="utf-8", errors="replace")
        title_m = re.search(r"^#\s+(.+)$", content, re.M)
        title = title_m.group(1).strip() if title_m else None
        if not title:
            missing_bullets.append(key + " (no title found)")
            continue

        bounds = find_section_bounds(text, category, subfolder)
        if not bounds:
            missing_bullets.append(f"{key}: section '{category}/{subfolder}' not found")
        else:
            top_idx, m = bounds
            bullet_marker = f"**{title}**"
            # search only within this subsection's body for the bullet line
            body_start = top_idx + m.end()
            next_sub = re.search(r"\n## ", text[body_start:])
            next_sep = re.search(r"\n---\n", text[body_start:])
            candidates = [x.start() for x in (next_sub, next_sep) if x]
            body_end = body_start + (min(candidates) if candidates else len(text) - body_start)
            body = text[body_start:body_end]

            bullet_line_pattern = re.compile(
                r"^- \*\*" + re.escape(title) + r"\*\*.*\n", re.M
            )
            bm = bullet_line_pattern.search(body)
            if not bm:
                missing_bullets.append(f"{key}: bullet '{bullet_marker}' not found in its section")
            else:
                abs_start = body_start + bm.start()
                abs_end = body_start + bm.end()
                text = text[:abs_start] + text[abs_end:]
                old_count = int(m.group(1))
                new_count = old_count - 1
                header_text = m.group(0)
                new_header = header_text[: header_text.rfind("(")] + f"({new_count})"
                # re-locate m's absolute position (text unchanged before it)
                abs_h_start = top_idx + m.start()
                abs_h_end = top_idx + m.end()
                text = text[:abs_h_start] + new_header + text[abs_h_end:]
                # bump top-level total down by 1
                top_pat = f"# {category.upper()} ("
                t_idx = text.find(top_pat)
                if t_idx != -1:
                    tm = re.search(r"\((\d+)", text[t_idx:t_idx+60])
                    if tm:
                        old_top = int(tm.group(1))
                        new_top = old_top - 1
                        abs_ts = t_idx + tm.start(1)
                        abs_te = t_idx + tm.end(1)
                        text = text[:abs_ts] + str(new_top) + text[abs_te:]
                removed_bullets.append(title)

        trashed.append(path)

    print(f"\nBullets removed: {len(removed_bullets)}")
    print(f"Missing files (already gone): {len(missing_files)}")
    for m in missing_files:
        print("  !", m)
    print(f"Missing bullets (file exists, bullet not found): {len(missing_bullets)}")
    for m in missing_bullets:
        print("  !", m)

    if args.dry_run:
        print(f"\nDRY RUN -- would trash {len(trashed)} files, would write updated inventory. No changes made.")
        return

    INVENTORY.write_text(text, encoding="utf-8")
    print(f"\nWrote updated inventory to {INVENTORY}")

    trash_errors = []
    for path in trashed:
        try:
            subprocess.run(["trash", str(path)], check=True, capture_output=True)
        except subprocess.CalledProcessError as e:
            trash_errors.append(f"{path}: {e.stderr.decode(errors='replace')}")

    print(f"\nTrashed: {len(trashed) - len(trash_errors)} files")
    if trash_errors:
        print(f"Trash errors: {len(trash_errors)}")
        for e in trash_errors:
            print("  !", e)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
step2_update_inventory.py

Final mechanical step of JTI Step 2 integration: adds one bullet per newly
printed card to story_idea_inventory.md, under the correct "## <subfolder>"
header within its "# FICTION" or "# ESSAYS" section, and appends a single
changelog entry at the bottom describing the batch -- matching the
established "find the prior session's closing line, insert new entry
immediately before the final '---' separator" pattern already used
throughout this file's changelog history.

Run this LAST, after step2_print_cards.py and step2_apply_reciprocal_edits.py
have both completed and been reviewed -- per the standing rule that the
inventory should never get a bullet before the file it points to is
confirmed written on disk.

Idempotent: checks whether each title already has a bullet anywhere in the
file before adding one, and checks whether a changelog entry for this
batch (matched by --batch-label) already exists before appending another.
Safe to re-run.

Usage:
    python3 step2_update_inventory.py \
        --input step2_inventory_bullets_batch1.jsonl \
        --batch-label "2026.08.23 Step 2 print, batch 1 (Self & Psychology)" \
        [--dry-run]

Expected JSONL record shape (one per line):
{
  "post_id": 22142,
  "title": "On Playing Keepaway With Myself (The False Sense of Self)",
  "summary": "...",
  "target_subfolder": "Self & Psychology",
  "category": "Essays"
}

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

INVENTORY_PATH = paths.ARCHIVE_INDEX / "story_idea_inventory.md"
def find_section_bounds(content: str, category: str, subfolder: str):
    """
    Find the character span of the bullet list under
    '## <subfolder> (...)' within the '# FICTION' or '# ESSAYS' top-level
    section. Returns (insert_pos, header_match) or (None, None) if not found.
    insert_pos is right before the next '## ' or '# ' header (or EOF).
    """
    top_header = f"# {category.upper()}"
    top_idx = content.find(top_header)
    if top_idx == -1:
        return None, None

    # Search only within this top-level section (up to the next '# ' header
    # at the same level, or EOF).
    next_top = content.find("\n# ", top_idx + 1)
    section_end = next_top if next_top != -1 else len(content)
    section = content[top_idx:section_end]

    sub_pattern = re.compile(
        rf"^## {re.escape(subfolder)}\s*\(\d+\)\s*$", re.MULTILINE
    )
    sub_match = sub_pattern.search(section)
    if not sub_match:
        return None, None

    # Find where this subsection's bullet list ends: the next '## ' header,
    # the next standalone '---' changelog separator, or the section end --
    # whichever comes first. Without the '---' check, the LAST '##'
    # subsection in the file (nothing following it but the changelog) would
    # report the section end as its bound, causing new bullets to be
    # inserted after the entire changelog instead of within the subsection.
    tail = section[sub_match.end():]
    next_sub = re.search(r"\n## ", tail)
    next_sep = re.search(r"\n---\n", tail)
    candidates = [m.start() for m in (next_sub, next_sep) if m]
    local_end = sub_match.end() + min(candidates) if candidates else len(section)

    insert_pos = top_idx + local_end
    return insert_pos, (top_idx, sub_match)


def bump_header_count(content: str, top_idx_and_match, by: int) -> str:
    """Increment the '(N)' count in a '## Subfolder (N)' header by `by`."""
    top_idx, sub_match = top_idx_and_match
    header_text = sub_match.group(0)
    m = re.search(r"\((\d+)\)", header_text)
    if not m:
        return content
    old_n = int(m.group(1))
    new_header = header_text[: m.start()] + f"({old_n + by})" + header_text[m.end():]
    abs_start = top_idx + sub_match.start()
    abs_end = top_idx + sub_match.end()
    return content[:abs_start] + new_header + content[abs_end:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument(
        "--batch-label",
        required=True,
        help="Short unique label for this batch, used both in the changelog "
        "heading and as the idempotency marker for --dry-run/re-run safety.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        sys.exit(f"Input file not found: {input_path}")
    if not INVENTORY_PATH.exists():
        sys.exit(f"Inventory not found: {INVENTORY_PATH}")

    records = []
    with input_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))

    content = INVENTORY_PATH.read_text(encoding="utf-8")
    original_content = content

    added_bullets, skipped_bullets, missing_sections = [], [], []

    # Group by (category, subfolder) so each subsection is touched once
    # with all its new bullets together, and the header count is bumped
    # by the right amount in one pass.
    from collections import defaultdict
    groups = defaultdict(list)
    for r in records:
        groups[(r["category"], r["target_subfolder"])].append(r)

    for (category, subfolder), recs in groups.items():
        insert_pos, match_info = find_section_bounds(content, category, subfolder)
        if insert_pos is None:
            missing_sections.append(f"{category} / {subfolder}")
            continue

        # Filter out any title that already has a bullet within THIS specific
        # subsection (scoped, not a whole-file scan) -- two genuinely
        # different pieces (e.g. an essay and an unrelated fiction fragment)
        # can share the same title text, so a global match would silently
        # drop a real new card instead of flagging it as a true re-run dupe.
        top_idx, sub_match = match_info
        existing_section_text = content[top_idx + sub_match.start() : insert_pos]
        new_recs = []
        for r in recs:
            bullet_marker = f"**{r['title']}**"
            if bullet_marker in existing_section_text:
                skipped_bullets.append(r["title"])
            else:
                new_recs.append(r)

        if not new_recs:
            continue

        new_lines = "".join(
            f"- **{r['title']}** — {r['summary']}\n" for r in new_recs
        )
        content = content[:insert_pos] + new_lines + content[insert_pos:]
        # Recompute match_info's absolute positions may have shifted if an
        # earlier group already edited the file -- re-find before bumping.
        _, match_info = find_section_bounds(content, category, subfolder)
        if match_info:
            content = bump_header_count(content, match_info, by=len(new_recs))
            # also bump the top-level "(N files)"/"(N)" count if present
            top_idx = content.find(f"# {category.upper()}")
            if top_idx != -1:
                top_line_end = content.find("\n", top_idx)
                top_line = content[top_idx:top_line_end]
                m = re.search(r"\((\d+)", top_line)
                if m:
                    old_n = int(m.group(1))
                    new_top_line = (
                        top_line[: m.start(1)] + str(old_n + len(new_recs)) + top_line[m.end(1):]
                    )
                    content = content[:top_idx] + new_top_line + content[top_line_end:]

        added_bullets.extend(r["title"] for r in new_recs)

    # Changelog entry, appended before the final '---' separator, matching
    # the established pattern.
    changelog_marker = f"batch-label: {args.batch_label}"
    if changelog_marker in content:
        changelog_added = False
    else:
        today = date.today().strftime("%Y.%m.%d")
        titles_list = "; ".join(r["title"] for r in records if r["title"] in added_bullets)
        entry = (
            f"\n*Updated {today} ({args.batch_label}, batch-label: {args.batch_label}) "
            f"— Step 2 print step, {len(added_bullets)} new files written via "
            f"step2_print_cards.py and added to this index: {titles_list}.*\n"
        )
        # Insert before the final standalone '---' (the file's closing
        # separator, per established convention), or append at EOF if none.
        last_sep = content.rfind("\n---\n")
        if last_sep != -1:
            content = content[:last_sep] + entry + content[last_sep:]
        else:
            content = content.rstrip("\n") + "\n" + entry
        changelog_added = True

    print(f"\n{'=' * 70}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE WRITE'}")
    print(f"{'=' * 70}")
    print(f"\nBullets added: {len(added_bullets)}")
    for t in added_bullets:
        print(f"  + {t}")
    print(f"\nBullets skipped (already present): {len(skipped_bullets)}")
    for t in skipped_bullets:
        print(f"  = {t}")
    if missing_sections:
        print(f"\nSECTIONS NOT FOUND (needs manual placement): {len(missing_sections)}")
        for s in missing_sections:
            print(f"  ! {s}")
    print(f"\nChangelog entry: {'added' if changelog_added else 'already present, skipped'}")

    if not args.dry_run and content != original_content:
        INVENTORY_PATH.write_text(content, encoding="utf-8")
        print(f"\nWrote changes to {INVENTORY_PATH}")
    elif args.dry_run:
        print("\nDry run -- no changes written.")
    else:
        print("\nNo changes needed.")


if __name__ == "__main__":
    main()

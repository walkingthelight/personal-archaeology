#!/usr/bin/env python3
"""
step2_print_cards.py

Mechanical "print" step for JTI Step 2 integration, as designed in the
2026-08-08 Step 2 methodology session and formalized in the Finalized
JTI_Batch_Drafting_Pipeline_Brief.md, section 6a.

Reads a JSONL file of fully-reviewed, ready-to-write catalog cards (one
JSON object per line) and writes each as a real .md file into the live
archive, in the established Category: / # Title / ## Summary /
## Detailed Description / ## Open Questions format.

Idempotent: skips any file that already exists on disk rather than
overwriting it, and prints a report of what it did/skipped/wrote so a
human can review before re-running. Never touches story_idea_inventory.md
directly -- run step2_update_inventory.py separately after confirming the
cards look right, per the standing rule that the inventory should never
get a bullet before the file it points to is confirmed written.

Usage:
    python3 step2_print_cards.py --input step2_print_batch1.jsonl [--dry-run]

Expected JSONL record shape (one per line):
{
  "post_id": 22142,
  "title": "On Playing Keepaway With Myself (The False Sense of Self)",
  "category": "Essays",
  "target_subfolder": "Self & Psychology",
  "filename": "On Playing Keepaway With Myself (The False Sense of Self).md",
  "summary": "...",
  "detailed_description": "...",
  "open_questions": ["...", "...", "...", "...", "...", "... (extra cross-ref questions, if any)"]
}

Archive root is hardcoded below to match this project's established
folder structure post-migration (Personal_Archaeology_Self_Contained_Brief.md).
Adjust ARCHIVE_ROOT if the archive ever moves again.

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHIVE_ROOT = paths.CATALOG


def render_card(record: dict) -> str:
    """Build the exact .md content for one catalog card."""
    oq_lines = "\n".join(
        f"{i + 1}. {q}" for i, q in enumerate(record["open_questions"])
    )
    return (
        f"Category: {record['category']}\n\n"
        f"# {record['title']}\n\n"
        f"## Summary\n{record['summary']}\n\n"
        f"## Detailed Description\n{record['detailed_description']}\n\n"
        f"## Open Questions\n{oq_lines}\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, help="Path to the ready-to-print JSONL file"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be written without touching disk",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        sys.exit(f"Input file not found: {input_path}")

    if not ARCHIVE_ROOT.exists():
        sys.exit(
            f"Archive root not found: {ARCHIVE_ROOT}\n"
            "Check ARCHIVE_ROOT at the top of this script if the archive has moved."
        )

    written, skipped_existing, errors = [], [], []

    with input_path.open(encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"line {line_num}: JSON parse error: {e}")
                continue

            required = {
                "post_id",
                "title",
                "category",
                "target_subfolder",
                "filename",
                "summary",
                "detailed_description",
                "open_questions",
            }
            missing = required - record.keys()
            if missing:
                errors.append(
                    f"line {line_num} (post_id={record.get('post_id', '?')}): "
                    f"missing fields {missing}"
                )
                continue

            target_dir = ARCHIVE_ROOT / record["category"] / record["target_subfolder"]
            target_path = target_dir / record["filename"]

            if target_path.exists():
                skipped_existing.append(str(target_path))
                continue

            if args.dry_run:
                written.append(str(target_path) + "  [DRY RUN - not written]")
                continue

            target_dir.mkdir(parents=True, exist_ok=True)
            content = render_card(record)
            target_path.write_text(content, encoding="utf-8")
            written.append(str(target_path))

    print(f"\n{'=' * 70}")
    print(f"Input: {input_path}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE WRITE'}")
    print(f"{'=' * 70}")
    print(f"\nWritten: {len(written)}")
    for p in written:
        print(f"  + {p}")
    print(f"\nSkipped (already exist on disk): {len(skipped_existing)}")
    for p in skipped_existing:
        print(f"  = {p}")
    if errors:
        print(f"\nERRORS: {len(errors)}")
        for e in errors:
            print(f"  ! {e}")
    print()
    print(
        "Next step: review the written files, then run "
        "step2_update_inventory.py to add bullets + a changelog entry to "
        "story_idea_inventory.md. This script never touches the inventory."
    )


if __name__ == "__main__":
    main()

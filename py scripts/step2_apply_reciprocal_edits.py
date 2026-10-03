#!/usr/bin/env python3
"""
step2_apply_reciprocal_edits.py

Applies the "note it both ways" half of JTI Step 2 integration: for every
verified cross-reference where a NEW card points at an EXISTING archive
file, this appends a matching note to the existing file's own Open
Questions list, so the relationship is visible from both sides -- not
just the new card's.

This is the direct fix for what the Step 1 batch-drafting pipeline
structurally couldn't do (it had zero visibility into the rest of the
archive by design) -- see Finalized JTI_Batch_Drafting_Pipeline_Brief.md
section 4.9. Run step2_print_cards.py first so the new cards exist before
their reciprocal notes point back at them.

Idempotent: before appending, checks whether the note's own bolded lead-in
("**Connection to X:**") already appears verbatim in the target file, and
skips if so -- safe to re-run without creating duplicate entries.

Usage:
    python3 step2_apply_reciprocal_edits.py --input step2_reciprocal_edits_batch1.jsonl [--dry-run]

Expected JSONL record shape (one per line):
{
  "target_file": "Essays/Self & Psychology/No Plans for a Second Act (A Ten-Year Retrospective).md",
  "note": "**Connection to Failure, Redefined (On Not Finishing on Schedule):** ..."
}

"target_file" is relative to the archive's Ideas/ directory (i.e. the same
root step2_print_cards.py writes new cards into).

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHIVE_ROOT = paths.CATALOG

OQ_ITEM_RE = re.compile(r"^\s*(\d+)\.\s", re.MULTILINE)


def append_open_question(content: str, note: str) -> str | None:
    """
    Insert `note` as the next-numbered item under the file's
    '## Open Questions' section. Returns the new file content, or None if
    no '## Open Questions' header was found (caller should treat as an
    error, not silently skip).
    """
    marker = "## Open Questions"
    idx = content.find(marker)
    if idx == -1:
        return None

    # Find every numbered item in the whole file, take the highest number
    # (numbered items only appear in the Open Questions list in this
    # archive's format, so this is safe).
    numbers = [int(m.group(1)) for m in OQ_ITEM_RE.finditer(content)]
    next_num = (max(numbers) + 1) if numbers else 1

    new_content = content.rstrip("\n") + f"\n{next_num}. {note}\n"
    return new_content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, help="Path to the reciprocal-edits JSONL file"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would change without touching disk",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        sys.exit(f"Input file not found: {input_path}")
    if not ARCHIVE_ROOT.exists():
        sys.exit(f"Archive root not found: {ARCHIVE_ROOT}")

    applied, skipped_dup, missing_files, missing_header = [], [], [], []

    with input_path.open(encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            target_path = ARCHIVE_ROOT / record["target_file"]
            note = record["note"]

            if not target_path.exists():
                missing_files.append(str(target_path))
                continue

            content = target_path.read_text(encoding="utf-8")

            # Idempotency check: bolded lead-in ("**Connection to X:**")
            lead_in_match = re.match(r"\*\*(Connection to [^*]+):\*\*", note)
            lead_in = lead_in_match.group(0) if lead_in_match else note[:40]
            if lead_in in content:
                skipped_dup.append(str(target_path))
                continue

            new_content = append_open_question(content, note)
            if new_content is None:
                missing_header.append(str(target_path))
                continue

            if not args.dry_run:
                target_path.write_text(new_content, encoding="utf-8")
                applied.append(str(target_path))
            else:
                applied.append(str(target_path) + "  [DRY RUN - not written]")

    print(f"\n{'=' * 70}")
    print(f"Input: {input_path}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE WRITE'}")
    print(f"{'=' * 70}")
    print(f"\nApplied: {len(applied)}")
    for p in applied:
        print(f"  + {p}")
    print(f"\nSkipped (note already present -- idempotent no-op): {len(skipped_dup)}")
    for p in skipped_dup:
        print(f"  = {p}")
    if missing_files:
        print(f"\nMISSING TARGET FILES (does the new card need printing first?): {len(missing_files)}")
        for p in missing_files:
            print(f"  ! {p}")
    if missing_header:
        print(f"\nNO '## Open Questions' HEADER FOUND (needs manual review): {len(missing_header)}")
        for p in missing_header:
            print(f"  ! {p}")
    print()


if __name__ == "__main__":
    main()

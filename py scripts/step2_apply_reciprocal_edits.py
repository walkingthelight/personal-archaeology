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

Changed 2026-10-14 (resonance close-out write-back; Carlos's rules, all backward compatible except the first):
  * DRY RUN BY DEFAULT: `--apply` is now required to write (the project convention; previously this wrote unless `--dry-run` was given).
  * The note is inserted at the end of the Open Questions LIST (before any later `## ` section, e.g. a stray `## Source`), not at the end of the file, and the next
    number comes from that list only.
  * Before a write, the new text is checked against the old: the only differences must be the one inserted item (and the modified date); otherwise the card is skipped.
  * `--backup-dir DIR`: each card is copied there (relative path kept) before it is changed.
  * `--bump-modified DATE|today`: sets `Card Modified Date:` (a pass that edits card content bumps it).
  * `--check-holds`: a record carrying `pair_id` is skipped if the pair has an open hold (pa/holds.py).
  * `--apply` requires a fresh snapshot that includes Catalog/ (pa/snapshot_gate.py) unless `--skip-snapshot-check` (tests only).

Usage:
    python3 step2_apply_reciprocal_edits.py --input step2_reciprocal_edits_batch1.jsonl [--apply] [--backup-dir DIR] [--bump-modified today] [--check-holds]

Expected JSONL record shape (one per line):
{
  "target_file": "Essays/Self & Psychology/No Plans for a Second Act (A Ten-Year Retrospective).md",
  "note": "**Connection to Failure, Redefined (On Not Finishing on Schedule):** ...",
  "pair_id": "n75_..."          (optional; used by --check-holds)
}

"target_file" is relative to the archive's Ideas/ directory (i.e. the same
root step2_print_cards.py writes new cards into).

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call)
"""

import argparse
import datetime
import difflib
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import holds, paths, snapshot_gate  # noqa: E402

ARCHIVE_ROOT = paths.CATALOG

OQ_ITEM_RE = re.compile(r"^\s*(\d+)\.\s", re.MULTILINE)


def append_open_question(content: str, note: str) -> str | None:
    """
    Insert `note` as the next-numbered item at the end of the file's
    '## Open Questions' list (before any later '## ' section). The next
    number comes from that list only. Returns the new file content, or None
    if no '## Open Questions' header was found (caller should treat as an
    error, not silently skip).
    """
    m = re.search(r"^## Open Questions[ \t]*$", content, re.MULTILINE)
    if not m:
        return None
    start = m.end()
    nxt = re.search(r"^## ", content[start:], re.MULTILINE)
    end = start + nxt.start() if nxt else len(content)
    section = content[start:end]
    numbers = [int(x.group(1)) for x in OQ_ITEM_RE.finditer(section)]
    next_num = (max(numbers) + 1) if numbers else 1
    trailing = "\n\n" if nxt else "\n"  # keep the blank line before a following section
    return content[:start] + section.rstrip("\n") + f"\n{next_num}. {note}" + trailing + content[end:]


MODIFIED_RE = re.compile(r"^(Card Modified Date:)[ \t]*.*$", re.MULTILINE)


def set_modified(content: str, date: str) -> str:
    return MODIFIED_RE.sub(rf"\g<1> {date}", content, count=1)


def only_one_item_added(old: str, new: str) -> bool:
    """True when the only differences between old and new are one inserted Open Questions item and (optionally) the Card Modified Date line."""
    sm = difflib.SequenceMatcher(None, old.split("\n"), new.split("\n"), autojunk=False)
    inserts, replaces = 0, 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert" and (j2 - j1) == 1 and OQ_ITEM_RE.match(new.split("\n")[j1] + " "):
            inserts += 1
        elif tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1 and old.split("\n")[i1].startswith("Card Modified Date:") and new.split("\n")[j1].startswith("Card Modified Date:"):
            replaces += 1
        else:
            return False
    return inserts == 1 and replaces <= 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, help="Path to the reciprocal-edits JSONL file"
    )
    parser.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    parser.add_argument("--dry-run", action="store_true", help="accepted for compatibility; dry run is now the default")
    parser.add_argument("--backup-dir", help="copy each card here (relative path kept) before changing it")
    parser.add_argument("--bump-modified", metavar="DATE|today", help="set Card Modified Date on every card changed")
    parser.add_argument("--check-holds", action="store_true", help="skip records whose pair_id has an open hold in not_ready_holds.jsonl")
    parser.add_argument("--skip-snapshot-check", action="store_true", help="tests only: do not require a fresh snapshot that includes Catalog/")
    args = parser.parse_args()
    live = args.apply and not args.dry_run
    if live and not args.skip_snapshot_check:
        try:
            m = snapshot_gate.require_snapshot()
            print(f"snapshot gate ok: {m['snapshot']} ({m['catalog_cards']} cards, taken {m['created_at']})")
        except snapshot_gate.SnapshotRequired as e:
            sys.exit(f"REFUSED: {e}")
    bump = datetime.date.today().isoformat() if args.bump_modified == "today" else args.bump_modified
    held = holds.held_keys("pair") if args.check_holds else set()
    held_skipped, unsafe = [], []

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
            if record.get("pair_id") and record["pair_id"] in held:
                held_skipped.append(f"{record['pair_id']} -> {record['target_file']}")
                continue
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

            if bump:
                new_content = set_modified(new_content, bump)
            if not only_one_item_added(content, new_content):
                unsafe.append(str(target_path))
                continue
            if live:
                if args.backup_dir:
                    dst = Path(args.backup_dir) / record["target_file"]
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        shutil.copy2(target_path, dst)
                target_path.write_text(new_content, encoding="utf-8")
                applied.append(str(target_path))
            else:
                applied.append(str(target_path) + "  [DRY RUN - not written]")

    print(f"\n{'=' * 70}")
    print(f"Input: {input_path}")
    print(f"Mode: {'LIVE WRITE' if live else 'DRY RUN (use --apply to write)'}")
    print(f"{'=' * 70}")
    print(f"\nApplied: {len(applied)}")
    for p in applied:
        print(f"  + {p}")
    print(f"\nSkipped (note already present -- idempotent no-op): {len(skipped_dup)}")
    for p in skipped_dup:
        print(f"  = {p}")
    if held_skipped:
        print(f"\nSkipped (the pair has an open hold in not_ready_holds.jsonl): {len(held_skipped)}")
        for p in held_skipped:
            print(f"  # {p}")
    if unsafe:
        print(f"\nSKIPPED, the change would be more than one inserted item (needs manual review): {len(unsafe)}")
        for p in unsafe:
            print(f"  ! {p}")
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

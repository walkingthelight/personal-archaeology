#!/usr/bin/env python3
"""Item R (Part 9 / Addendum 3): reconcile the count of `## Source Files` lines that carry no `source-uid`. Report only; no card is changed.

The 2026-09-11 UID stamping left about 254 such lines; later counts found 347. This splits the lines now by (a) whether the card
existed on 2026-09-11 (Card Created Date on or before it) or came later, and (b) category and provenance. If more than about 254 of the gap
lines sit on cards that existed on 2026-09-11, the script says so and lists a sample as a real discrepancy.

Output: Archive Index/source_uid_gap_reconciliation_2026-10.md (refuses to overwrite unless --force).

Usage:
    ./source_uid_gap_report.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 3, item R)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import paths  # noqa: E402
from pa import same_source_merge as ssm  # noqa: E402

OUT = paths.ARCHIVE_INDEX / "source_uid_gap_reconciliation_2026-10.md"
CUTOFF = "2026-09-11"
EXPECTED_AT_CUTOFF = 254


def gap_lines(cards):
    """cards: {path: text} -> [(path, created, provenance, line)] for Source Files lines with no source-uid, plus the line total."""
    rows, total = [], 0
    for path, text in cards.items():
        created = cardtext.header_field(text, "Card Created Date") or "unknown"
        for line in cardtext.source_lines(text):
            total += 1
            p = ssm.parse_source_line(line)
            if not p["uid"]:
                rows.append((path, created, p["provenance"] or "unknown", line))
    return rows, total


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if OUT.exists() and not args.force:
        print("output exists; use --force")
        return 1
    cards = {str(f.relative_to(paths.CATALOG)): f.read_text(encoding="utf-8") for f in [_p for _p in paths.CATALOG.rglob("*.md") if _p.relative_to(paths.CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]}
    rows, total = gap_lines(cards)
    old = [r for r in rows if r[1] != "unknown" and r[1] <= CUTOFF]
    new = [r for r in rows if r[1] == "unknown" or r[1] > CUTOFF]
    by = collections.Counter((r[0].split("/")[0], r[2], "existed on 2026-09-11" if r in old else "later") for r in rows)
    discrepancy = len(old) > EXPECTED_AT_CUTOFF
    L = ["# `source-uid` gap reconciliation (2026-10)", "", "Read only; no card changed.", "",
         f"- Live cards: {len(cards):,}; `## Source Files` lines: {total:,}; lines without a `source-uid`: **{len(rows)}** on {len({r[0] for r in rows})} cards",
         f"- On cards that existed on {CUTOFF} (Card Created Date on or before it): **{len(old)}** (the main spec expected about {EXPECTED_AT_CUTOFF})",
         f"- On later cards: **{len(new)}**", "",
         "**Real discrepancy:** more gap lines sit on cards that already existed on 2026-09-11 than the ~254 expected; see the sample below." if discrepancy else
         "**No discrepancy:** the gap lines on cards that existed on 2026-09-11 do not exceed the ~254 expected; the rest sit on later cards, consistent with the archive having grown.", "",
         "## By category and provenance", "", "| Category | Provenance | Existed 2026-09-11? | Lines |", "|---|---|---|---:|"]
    L += [f"| {k[0]} | {k[1]} | {k[2]} | {v} |" for k, v in sorted(by.items())]
    L += ["", "## Sample on cards that existed on 2026-09-11 (first 15)", ""]
    L += [f"- `{r[0]}` (created {r[1]}): {r[3][:200]}" for r in old[:15]] or ["None."]
    L += ["", "## Sample on later cards (first 15)", ""] + [f"- `{r[0]}` (created {r[1]}): {r[3][:200]}" for r in new[:15]]
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"gap lines {len(rows)} of {total}; at cutoff {len(old)}; later {len(new)}; discrepancy {discrepancy}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

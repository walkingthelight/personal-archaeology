#!/usr/bin/env python3
"""Report on the 'not ready for print' registry (Carlos, 2026-10-14): what is held, by group, who owns clearing it, what would clear it, and where the detail lives.
Writes `Archive Index/not_ready_report.md` (overwritten each run: it is a view of the registry, which is the record) and prints it. Reads only.

Usage:
    python3 holds_report.py

Project: Personal Archaeology — resonance close-out
Status: active
Needs: stdlib only
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import holds, paths  # noqa: E402

ORDER = ["HELD5", "WB-NEEDS-DECISION", "WB-BLOCKED-HANDLE", "REJECTS24", "THREAD-RERUN-DECISION", "HANDLE-RERUN", "MISREADS", "CUBTOP-CARDS", "LIKELY-DUPLICATE",
         "VLOG-DEDUP-18", "FB-REPLIES", "SAME-SOURCE-203", "SAME-POST-OLDER", "LJ-REPOST-SCREEN"]


def main():
    s = holds.summary()
    L = ["# Not ready for print: open holds", "",
         "Source of truth: `not_ready_holds.jsonl` (additive; a hold is released by appending a release row). A held item must not be written to a card or treated as final. "
         "Tools skip held items through `pa/holds.py`.", "",
         "| Group | Kind | Open | Released | Owner | What clears it | Detail |", "|---|---|---|---|---|---|---|"]
    for g in sorted(s, key=lambda g: ORDER.index(g) if g in ORDER else 99):
        d = s[g]
        L.append(f"| {g} | {d['kind']} | {d['items']:,} | {d['released']} | {d['owner']} | {d['blocker']} | `{d['source']}` |")
    L += ["", f"Total open items: {sum(d['items'] for d in s.values()):,} across {len(s)} groups."]
    out = paths.ARCHIVE_INDEX / "not_ready_report.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()

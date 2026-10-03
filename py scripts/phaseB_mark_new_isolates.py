#!/usr/bin/env python3
"""
phaseB_mark_new_isolates.py

Mechanically marks the 5 new isolate cards surfaced by the 2026-09-24
post-cleanup review-unit re-cluster (`phaseB_review_units_recluster_check.py`)
as reviewed with zero confirmed links -- no API call needed, matching the
Findings doc's disposition for the original 2,797 new-card isolates
("mechanical mark-as-reviewed, zero links, no API call, not part of any
batch").

No registry file existed yet for this action (the original 2,797 are
still an explicitly deferred backlog item, unaffected by this script) --
creates a minimal one, proportionate to just the 5 cards this task
covers, not a general isolate-tracking system.

Usage:
    ./phaseB_mark_new_isolates.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: stdlib only
"""

import json
import re
from datetime import date
from pathlib import Path

ARCHIVE_INDEX = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
CATALOG = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Catalog")
POSTCLEANUP_UNITS = ARCHIVE_INDEX / "phaseB_new_review_units_2026-09-24_postcleanup.json"
OUT_PATH = ARCHIVE_INDEX / "phaseB_isolates_reviewed.jsonl"


def card_uid(rel_path):
    text = (CATALOG / rel_path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Card UID:\s*(\S+)", text)
    return m.group(1) if m else None


def main():
    data = json.loads(POSTCLEANUP_UNITS.read_text(encoding="utf-8"))
    isolates = [u[0] for u in data["review_units"] if len(u) == 1]
    print(f"{len(isolates)} isolate cards found in the post-cleanup review units")

    rows = []
    for path in isolates:
        rows.append({
            "card_path": path,
            "card_uid": card_uid(path),
            "status": "reviewed_zero_links",
            "reason": "post-duplicate-cleanup isolate -- its only >=0.50-similarity connection "
                      "was to a card removed as a confirmed duplicate; no remaining candidate "
                      "edge to any other card in its unit",
            "reviewed_date": date.today().isoformat(),
        })
        print(f"  {path}")

    OUT_PATH.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""List motif candidates (D7) with `live_cards` and `distinct_sources`, and flag those with 3 or more
distinct source-uids (promotable; Addendum 5 E5).

Cards that share a source-uid count once (two cards from one post are one source); a card with several
source-uids counts each; a card with no resolved source-uid counts as its own source and is flagged
"unresolved source". Run whenever the tag index changes. Promotion stays Carlos's call: this only
reports. Reads `motif_candidates.json`, `tags_index_reconciled.json` and the cards (read only); prints a
table, writes nothing.

Usage:
    ./motif_candidates_report.py

Project: Personal Archaeology — tagging prep (Addendum 4/5)
Status: active
Needs: stdlib only
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402


def candidate_rows(index, candidates, read_card):
    """-> [(term, live_cards, distinct_sources, unresolved_cards, promotable)]. `read_card(path)` -> text."""
    rows = []
    for c in candidates:
        cards = [(v["card_uid"], cardtext.source_uids(read_card(p))) for p, v in index.items()
                 if c["term"] in v["motifs"]]
        n, unresolved = mv.distinct_sources(cards)
        rows.append((c["term"], len(cards), n, unresolved, n >= mv.PROMOTION_THRESHOLD))
    return rows


def main():
    cands = json.loads((paths.ARCHIVE_INDEX / "motif_candidates.json").read_text(encoding="utf-8"))
    index = json.loads((paths.ARCHIVE_INDEX / "tags_index_reconciled.json").read_text(encoding="utf-8"))
    live_uids = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()}
    index = mv.live_only(index, live_uids)  # ignore UIDs that are no longer live (same-source merges)
    rows = candidate_rows(index, cands, lambda p: (paths.CATALOG / p).read_text(encoding="utf-8"))
    print("cards sources  term")
    for term, cards, n, unresolved, promotable in rows:
        flag = "  [unresolved source]" if unresolved else ""
        print(f"{cards:5d} {n:7d}  {term}{flag}{'  <- promotable (Carlos decides)' if promotable else ''}")
    print(f"{sum(r[4] for r in rows)} of {len(rows)} candidates have {mv.PROMOTION_THRESHOLD}+ distinct sources")
    return 0


if __name__ == "__main__":
    sys.exit(main())

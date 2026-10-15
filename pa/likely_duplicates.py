"""Pairs of cards marked as likely duplicates (Carlos, 2026-10-12): not resonance, not merged yet. The resonance request builder, the final
write-back list and the write-back skip any pair listed in `Archive Index/likely_duplicate_pairs.json`.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import json

from pa import paths

FILE = paths.ARCHIVE_INDEX / "likely_duplicate_pairs.json"


def load_pairs(path=None):
    """-> set of frozenset({card_uid_a, card_uid_b}) for every listed pair (empty when the file does not exist)."""
    path = path or FILE
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {frozenset(c["card_uid"] for c in p["cards"]) for p in data.get("pairs", []) if p.get("status") == "likely-duplicate"}


def is_listed(uid_a, uid_b, pairs=None):
    return frozenset((uid_a, uid_b)) in (load_pairs() if pairs is None else pairs)

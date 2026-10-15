"""Resonance write-back (close-out brief, Steps 4-5): pure functions for assembling the final list and building the reciprocal note records. The tool that writes the
notes is `py scripts/step2_apply_reciprocal_edits.py` (the Phase B tool, reused); this module decides WHAT may be written and what each note says.

Final list = (eligible full-run confirms) minus (every pair with an open hold) minus (any likely-duplicate pair) plus (Desktop-approved extras from the re-run or the
stronger-model pass). A confirm is eligible only if it is verified, single-verdict and not already linked. A hold on a CARD does not block a pair by itself: the pair-level
holds and tiers already say which pairs lean on a card that is not ready.

Note format (the existing convention, so the registry builder and the merge scripts keep parsing it): `**Connection to <other card's title>:** <mechanism sentence>`.
No quotation from the cards (the quotes stay in the results files).

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import re

TITLE_RE = re.compile(r"^# (.+)$", re.MULTILINE)
NOTE_CAP_REPORT = 8  # cards that would gain more than this many notes are listed for Desktop; NO cap is applied (Carlos)


def assemble(requests, open_pair_holds, likely_dup_uid_pairs, extras=(), written=frozenset()):
    """requests: {custom_id: {write_back_eligible, members, similarity, similarity_band, record{shared_mechanism,...}, ...}}; open_pair_holds: set of custom_ids;
    likely_dup_uid_pairs: set of frozenset(card_uid, card_uid) with the pair's uids passed as request['card_uids'] when present.
    extras: iterable of dicts (custom_id, members, card_uids, shared_mechanism, source) already approved by Desktop.
    written: custom_ids already written to the cards (the applied ledger); never listed again.
    -> (pairs, derivation) where pairs is a list of dicts and derivation counts how the list was reached."""
    eligible = {c: r for c, r in requests.items() if r.get("write_back_eligible") and c not in written}
    already = sum(1 for c, r in requests.items() if r.get("write_back_eligible") and c in written)
    held = {c for c in eligible if c in open_pair_holds}
    dups = {c for c in eligible if c not in held and frozenset(eligible[c].get("card_uids") or ()) in likely_dup_uid_pairs}
    pairs = []
    for c, r in sorted(eligible.items(), key=lambda kv: -kv[1]["similarity"]):
        if c in held or c in dups:
            continue
        pairs.append({"custom_id": c, "members": r["members"], "card_uids": r.get("card_uids"), "similarity": r["similarity"], "band": r["similarity_band"],
                      "shared_mechanism": r["record"]["shared_mechanism"], "confidence": r["record"].get("confidence"), "source": "full run (eligible, no open hold)"})
    n_full = len(pairs)
    have = {p["custom_id"] for p in pairs}
    added = 0
    for e in extras:
        if e["custom_id"] in have or e["custom_id"] in open_pair_holds or e["custom_id"] in written:
            continue
        pairs.append({**e, "source": e.get("source", "Desktop-approved extra")})
        have.add(e["custom_id"])
        added += 1
    derivation = {"eligible_full_run_confirms": len(eligible) + already, "minus_already_written": already, "minus_open_pair_holds": len(held), "minus_likely_duplicates": len(dups),
                  "from_the_full_run": n_full, "plus_desktop_approved_extras": added, "final": len(pairs)}
    return pairs, derivation


def load_written(path):
    """custom_ids in the applied ledger (one JSON line per written pair); empty when there is no ledger yet."""
    import json
    from pathlib import Path
    p = Path(path)
    return {json.loads(l)["pair_id"] for l in p.read_text(encoding="utf-8").splitlines() if l.strip()} if p.exists() else set()


def extract_title(text):
    m = TITLE_RE.search(text)
    return m.group(1).strip() if m else None


def build_records(pairs, titles):
    """Two reciprocal records per pair. titles: {path: title}. -> (records, problems) where problems lists pairs that could not be built (missing title)."""
    records, problems = [], []
    for p in pairs:
        a, b = p["members"]
        ta, tb = titles.get(a), titles.get(b)
        if not ta or not tb:
            problems.append(f"{p['custom_id']}: no title for {a if not ta else b}")
            continue
        mech = " ".join(p["shared_mechanism"].split())
        records.append({"target_file": a, "note": f"**Connection to {tb}:** {mech}", "pair_id": p["custom_id"]})
        records.append({"target_file": b, "note": f"**Connection to {ta}:** {mech}", "pair_id": p["custom_id"]})
    return records, problems


def oq_structure_problem(content):
    """None when the card has a '## Open Questions' header; otherwise a short reason (the old `## Questions` format needs a manual fix first)."""
    if not re.search(r"^## Open Questions[ \t]*$", content, re.MULTILINE):
        return "no '## Open Questions' header"
    return None


def notes_per_card(records):
    out = {}
    for r in records:
        out[r["target_file"]] = out.get(r["target_file"], 0) + 1
    return out


def cards_over(records, cap=NOTE_CAP_REPORT, existing_items=None):
    """Cards that would hold more than `cap` Open Questions notes after the write (reported only; nothing is capped). existing_items: {path: current note count}."""
    existing_items = existing_items or {}
    return {c: n + existing_items.get(c, 0) for c, n in notes_per_card(records).items() if n + existing_items.get(c, 0) > cap}

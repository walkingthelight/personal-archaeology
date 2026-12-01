#!/usr/bin/env python3
"""
vlog_idea_write_cards.py

Write the vlog Idea cards (Pass 2 results) into the Catalog: `Essays/<subfolder>/`, `Fiction/<subfolder>/` and
`Odds and Ends/<subfolder>/`, one file per card, named by its title. Reads `Archive Index/vlog_idea/vlog_idea_parsed.json`
and the pilot's `vlog_idea_pilot_parsed.json`.

Card layout (as the existing idea cards): header (Category, Card Created Date, Card Modified Date, Idea Date, Source Word
Count(s)), `# Title`, `## Summary`, `## Detailed Description`, `## Source Files`, `## Open Questions` (the five), and a short
`## Cataloguing Notes`. The Source Files line is `partial` (or `whole` when the passage is nearly the whole entry) and names the
passage by its first and last words; its `source-uid:` is the vlog entry's. Source Word Count(s) is the passage's word count.
`Card UID:` is NOT written here: run `py scripts/mint_card_uids.py` afterwards (new-card checklist), then embeddings and tags,
and `vlog_resonance_write_cards.py --apply` to list each new card in its vlog Summary card's "Ideas From This Entry".

A card proposing `NEW: <name>` goes to a new subfolder of that name (approved by Carlos, 2026-11-30). Cards held for a
decision (an unconfirmed song or poem, a talking monologue, an entry with an unresolved problem, an entry with no Summary
card) are written to `Catalog/_TBD/<reason>/` with a `Hold Reason:` header line and no Card UID, for Carlos to review
before anything is decided; `mint_card_uids.py` skips `_TBD`. A title that would collide with an existing card file in the
same folder gets the entry date added to its file name.
Dry run (counts, samples) unless --apply. Re-running skips cards already written (matched by source uid and title).

Usage:
    python3 "py scripts/vlog_idea_write_cards.py"
    python3 "py scripts/vlog_idea_write_cards.py" --apply

Project: Personal Archaeology — Cataloguing (Journaling, vlog pass 2)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only (imports pa.passes.vlog_idea, which uses ANTHROPIC_API_KEY only to submit and fetch; no API call here)
"""
import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import paths  # noqa: E402
from pa.passes import vlog_idea as vi  # noqa: E402
from pa.passes import vlog_resonance as vr  # noqa: E402
import vlog_summary_pilot as pilot  # noqa: E402  (CONVERSATIONS: entries that are conversations, not vlogs)

TODAY = dt.date.today().isoformat()
PROMPT_VERSION = "vlog-idea-2026-11-30"
UNSAFE = re.compile(r'[\\/:*?"<>|]')


def file_name(title):
    return re.sub(r"\s+", " ", UNSAFE.sub("", title)).strip().rstrip(".")[:150] + ".md"


def source_ref(source_uid):
    return f"source-uid:{source_uid}"


def render(card, entry, passage_words, whole, today=TODAY, hold=None, problems=(), category=None):
    start, end = card["source_start"], card["source_end"]
    kind = "whole" if whole else "partial"
    note = "Vlog transcript (validated), summarized in full" if whole else \
        f'Vlog transcript (validated); the idea runs from "{start}" to "{end}"'
    L = [f"Category: {category or card['category']}", f"Card Created Date: {today}", f"Card Modified Date: {today}",
         f"Idea Date: {entry['idea_date']}", f"Source Word Count(s): {passage_words}"]
    if hold:
        L += [f"Hold Reason: {hold}", f"Proposed Subfolder: {card['category']}/{subfolder_of(card)}"]
    L += [""]
    L += [
         f"# {card['title']}", "", "## Summary", card["summary"], "", "## Detailed Description", card["detailed_description"], "",
         "## Source Files", f"- `{entry['idea_date']}` | vlog_transcript | {kind} | {note} | {source_ref(entry['source_uid'])}", "",
         "## Open Questions"]
    L += [f"{i}. {card[f'open_question_{i}']}" for i in range(1, 6)]
    L += ["", "## Cataloguing Notes",
          f"- Written by claude-sonnet-5-5 with prompt {PROMPT_VERSION} (`Briefs and Documentation/Vlog Idea Card Prompt - DRAFT for sign-off.md`) "
          f"from the vlog entry's transcript; quotes checked against the transcript by code; idea type {card['idea_type']}; "
          f"model confidence {card['confidence']}."]
    if card.get("snapped_pieces") or card.get("unquoted_spans"):
        L.append(f"- Quote repairs by code: {card.get('snapped_pieces', 0)} piece(s) matched to the transcript's wording, "
                 f"{card.get('unquoted_spans', 0)} invented quotation(s) un-quoted.")
    if card.get("subfolder_was"):
        L.append(f"- Subfolder corrected from '{card['subfolder_was']}'.")
    if str(card.get("subfolder", "")).startswith("NEW:"):
        L.append("- Subfolder proposed by the model and approved by Carlos, 2026-11-30.")
    for pr in problems:
        L.append(f"- Unresolved check problem: {pr}")
    return "\n".join(L) + "\n"


DECISIONS = vi.DATA_DIR / "vlog_idea_decisions.json"


def authorship_call(card):
    """Carlos's call on a card held for authorship: 'mine', 'not mine', or None (still undecided)."""
    if not DECISIONS.exists():
        return None
    call = json.loads(DECISIONS.read_text(encoding="utf-8")).get("authorship", {}).get(card["title"])
    return call if call in ("mine", "not mine") else None


def skip_reason(card):
    if card.get("held"):
        call = authorship_call(card)
        if call == "mine":
            return None
        if call == "not mine":
            return "dropped: not his (Carlos's call)"
        return "held: " + card["held"]
    return None


def tbd_folder(why):
    slug = {"authorship": "Song or poem that may not be his", "talking monologue": "Talking monologue",
            "unresolved": "Unresolved quote or anchor problem", "no Summary": "Entry has no Summary card"}
    return next((v for k, v in slug.items() if k in why), "Other")


def subfolder_of(card):
    return re.sub(r"^NEW:\s*", "", card["subfolder"]).strip()


def load_entries():
    """{custom_id: entry dict} from the Summary-card registry and header lines; transcript text for passage lengths."""
    reg = {}
    for line in paths.ARCHIVE_INDEX.joinpath("vlog_summary_cards.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        reg[r["source_uid"]] = r
    return reg


def idea_date(summary_path):
    text = (paths.CATALOG / "Journaling" / summary_path).read_text(encoding="utf-8")
    m = re.search(r"^Idea Date: (.+)$", text, re.M)
    return m.group(1).strip() if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    reg = load_entries()
    man = json.loads((vi.DATA_DIR / "vlog_idea_manifest.json").read_text(encoding="utf-8"))
    parsed, flagged = {}, {}
    for name in ("vlog_idea_parsed.json", "vlog_idea_pilot_parsed.json"):
        data = json.loads((vi.DATA_DIR / name).read_text(encoding="utf-8"))
        parsed.update(data["parsed"])
        flagged.update(data["flagged"])
    corpus = vr.Corpus()
    sman = corpus.manifest
    released = set(json.loads(DECISIONS.read_text(encoding="utf-8")).get("released", [])) if DECISIONS.exists() else set()
    held, existing, plan, names_used = Counter(), 0, [], set()
    for cid, rec in sorted(parsed.items()):
        m = man[cid]
        s = reg.get(m["source_uid"])
        entry = {"source_uid": m["source_uid"],
                 "idea_date": (idea_date(s["path"]) if s else None) or (sman[m["summary_custom_id"]]["date"] or "undated")[:10]}
        text = corpus.transcript(m["summary_custom_id"])
        for card in rec["cards"]:
            why = None
            conv = pilot.CONVERSATIONS.get(Path(m["file"]).name)          # a conversation, not a vlog: Catalog/Conversation/<name>/
            if conv:
                why = None
            elif s is None:
                why = "held: entry has no Summary card"
            elif cid in flagged and card["title"] not in released:
                why = "held: unresolved check problem"
            else:
                why = skip_reason(card)
            span = vr.locate_span(text, card["source_start"], card["source_end"])
            pw = len(span.split()) if span else m["words"]
            whole = pw >= 0.9 * m["words"]
            if why and why.startswith("dropped"):
                held[why] += 1
                continue
            if why:
                held[why] += 1
                folder = paths.CATALOG / "_TBD" / tbd_folder(why)
                f = folder / file_name(card["title"])
                body = render(card, entry, pw, whole, hold=why[6:], problems=flagged.get(cid, ()) if cid in flagged else ())
            elif conv:
                folder = paths.CATALOG / "Conversation" / conv
                f = folder / file_name(card["title"])
                body = render(card, entry, pw, whole, category="Conversation")
            else:
                folder = paths.CATALOG / card["category"] / subfolder_of(card)
                f = folder / file_name(card["title"])
                body = render(card, entry, pw, whole)
            mine = lambda g: g.exists() and f"source-uid:{m['source_uid']}" in g.read_text(encoding="utf-8") \
                and f"\n# {card['title']}\n" in g.read_text(encoding="utf-8")        # noqa: E731  already written for this card
            dated = folder / file_name(f"{card['title']} ({entry['idea_date']})")
            if mine(f) or mine(dated):
                existing += 1                      # never rewrite: a written card may carry its Card UID by now
                continue
            if f.exists() or f in names_used:
                f = dated
            names_used.add(f)
            plan.append((f, body))
    tbd = [p for p in plan if "_TBD" in p[0].parts]
    new_sub = Counter(p[0].parent.name for p in plan if "_TBD" not in p[0].parts and not (paths.CATALOG / p[0].parent.parent.name / p[0].parent.name).exists())
    print(f"cards to write {len(plan)} ({len(tbd)} to _TBD); already written {existing}; held reasons {dict(held)}")
    print("by destination:", dict(Counter(p[0].parent.parent.name if "_TBD" not in p[0].parts else "_TBD" for p in plan)))
    print("new subfolders to create:", dict(new_sub))
    for f, _ in plan:
        print("  ->", "/".join(f.relative_to(paths.CATALOG).parts[:-1]), "|", f.stem[:70])
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    for f, text in plan:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    print(f"\nWrote {len(plan)} cards. Next: mint_card_uids.py (skips _TBD), embeddings, vlog_resonance_write_cards.py --apply.")


if __name__ == "__main__":
    main()

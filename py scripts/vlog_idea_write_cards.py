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

Not written (listed in the report): cards still flagged with a problem; cards held for an unconfirmed song or poem
(`held`); cards proposing a NEW subfolder (nothing is created until approved); cards of type `monologue: talking`;
a title that would collide with an existing card file in the same folder gets the entry date added to its file name.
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
from pa import paths  # noqa: E402
from pa.passes import vlog_idea as vi  # noqa: E402
from pa.passes import vlog_resonance as vr  # noqa: E402

TODAY = dt.date.today().isoformat()
PROMPT_VERSION = "vlog-idea-2026-11-30"
UNSAFE = re.compile(r'[\\/:*?"<>|]')


def file_name(title):
    return re.sub(r"\s+", " ", UNSAFE.sub("", title)).strip().rstrip(".")[:150] + ".md"


def source_ref(source_uid):
    return f"source-uid:{source_uid}"


def render(card, entry, passage_words, whole, today=TODAY):
    start, end = card["source_start"], card["source_end"]
    kind = "whole" if whole else "partial"
    note = "Vlog transcript (validated), summarized in full" if whole else \
        f'Vlog transcript (validated); the idea runs from "{start}" to "{end}"'
    L = [f"Category: {card['category']}", f"Card Created Date: {today}", f"Card Modified Date: {today}",
         f"Idea Date: {entry['idea_date']}", f"Source Word Count(s): {passage_words}", "",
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
    return "\n".join(L) + "\n"


def skip_reason(card):
    if card.get("held"):
        return "held: " + card["held"]
    if card.get("idea_type") == "monologue: talking":
        return "held: a talking monologue is not an idea"
    if str(card.get("subfolder", "")).startswith("NEW:"):
        return "held: new subfolder awaiting approval"
    return None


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
    parsed = {}
    for name in ("vlog_idea_parsed.json", "vlog_idea_pilot_parsed.json"):
        parsed.update(json.loads((vi.DATA_DIR / name).read_text(encoding="utf-8"))["parsed"])
    flagged = set(json.loads((vi.DATA_DIR / "vlog_idea_parsed.json").read_text(encoding="utf-8"))["flagged"]) | \
        set(json.loads((vi.DATA_DIR / "vlog_idea_pilot_parsed.json").read_text(encoding="utf-8"))["flagged"])
    corpus = vr.Corpus()
    written, held, existing = [], Counter(), 0
    plan, names_used = [], set()
    for cid, rec in sorted(parsed.items()):
        m = man[cid]
        s = reg.get(m["source_uid"])
        if s is None:
            held["entry has no Summary card"] += len(rec["cards"])
            continue
        entry = {"source_uid": m["source_uid"], "idea_date": idea_date(s["path"]) or "undated"}
        text = corpus.transcript(m["summary_custom_id"])
        for card in rec["cards"]:
            why = "held: flagged with an unresolved problem" if cid in flagged else skip_reason(card)
            if why:
                held[why] += 1
                continue
            span = vr.locate_span(text, card["source_start"], card["source_end"])
            pw = len(span.split()) if span else m["words"]
            whole = pw >= 0.9 * m["words"]
            folder = paths.CATALOG / card["category"] / card["subfolder"]
            f = folder / file_name(card["title"])
            if f.exists() and f"source-uid:{m['source_uid']}" in f.read_text(encoding="utf-8"):
                existing += 1
                continue
            if f.exists() or f in names_used:
                f = folder / file_name(f"{card['title']} ({entry['idea_date']})")
            names_used.add(f)
            plan.append((f, render(card, entry, pw, whole)))
    print(f"cards to write {len(plan)}; already written {existing}; held {dict(held)}")
    print("by category:", dict(Counter(p[0].parent.parent.name for p in plan)))
    print("longest file name (bytes):", max((len(p[0].name.encode()) for p in plan), default=0))
    if plan:
        print("\n--- sample ---\n" + plan[0][1][:1800])
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    for f, text in plan:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    print(f"\nWrote {len(plan)} cards. Next: mint_card_uids.py, embeddings and tags, vlog_resonance_write_cards.py --apply.")


if __name__ == "__main__":
    main()

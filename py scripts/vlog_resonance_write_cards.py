#!/usr/bin/env python3
"""
vlog_resonance_write_cards.py

Write the "## Resonance" section of each vlog Summary card in Catalog/Journaling from the vlog resonance registry
(`Archive Index/vlog_resonance_registry.jsonl`, kept links only). The registry stays the record; the section is a
view of it and is replaced wholesale on every run, so re-running is safe. Idea cards and other cards are not touched.

A card's section lists, best first (high before medium, then similarity):
  Resonates with idea cards  -- the existing Essays / Fiction card, the shared claim, one quote from the Part here and
                                one from the card (a card quote is a sentence of its Detailed Description);
  Recurs in other vlogs      -- the other vlog card (date and title), its Part number, the shared claim, one quote
                                from each side. "Recurs" = the same claim returning across vlogs, usually one long
                                processing arc, not an independent arrival at the same claim.
A card with no kept link gets "Run <date>. No resonance found at the agreed standard." The header's
`Card Modified Date` is set to today when a card's text changes. Dry run (counts, three samples) unless --apply.

NOTE: vlog_summary_write_cards.py re-renders the whole card with "Not yet run."; run this script again after any
re-write of the summary cards.

Usage:
    python3 "py scripts/vlog_resonance_write_cards.py"
    python3 "py scripts/vlog_resonance_write_cards.py" --apply

Project: Personal Archaeology — resonance (Journaling)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only
"""
import argparse
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

REGISTRY = paths.ARCHIVE_INDEX / "vlog_resonance_registry.jsonl"
CARDS = paths.ARCHIVE_INDEX / "vlog_summary_cards.jsonl"
JOURNALING = paths.CATALOG / "Journaling"
RUN_DATE = "2026-11-30"
RANK = {"high": 0, "medium": 1}
SECTION_RE = re.compile(r"^## Resonance\n.*?(?=^## )", re.S | re.M)


def card_name(path):
    return path.rsplit("/", 1)[-1][:-3] if path.endswith(".md") else path


def links_by_card(rows, card_path_of):
    """{vlog card uid: [link dict]} from kept registry rows; each link seen from the card's own side."""
    out = defaultdict(list)
    for r in rows:
        if r["status"] != "kept":
            continue
        for i, member in enumerate(r["members"]):
            if "#p" not in member:
                continue
            uid, part = member.split("#p")
            other = r["members"][1 - i]
            mine, theirs = (r["quote_a"], r["quote_b"]) if i == 0 else (r["quote_b"], r["quote_a"])
            link = {"relation": r["relation"], "part": int(part), "confidence": r["confidence"], "sim": r["similarity"],
                    "mechanism": r["shared_mechanism"], "mine": mine, "theirs": theirs}
            if "#p" in other:
                ouid, opart = other.split("#p")
                link.update(other_name=card_name(card_path_of[ouid]), other_part=int(opart))
            else:
                link.update(other_name=card_name(other), other_path=other)
            out[uid].append(link)
    return out


def render(links):
    if not links:
        return f"## Resonance\nRun {RUN_DATE}. No resonance found at the agreed standard.\n\n"
    L = ["## Resonance", f"Run {RUN_DATE}; links kept at high or medium confidence, each backed by a verbatim quote "
         "from both sides (checked by code).", ""]
    groups = (("resonates", "### Resonates with idea cards"), ("recurs", "### Recurs in other vlogs"))
    for rel, head in groups:
        sel = sorted((x for x in links if x["relation"] == rel),
                     key=lambda x: (RANK[x["confidence"]], -x["sim"], x["other_name"], x["part"]))
        if not sel:
            continue
        L += [head, ""]
        for x in sel:
            where = (f"`{x['other_path']}`" if rel == "resonates" else f"{x['other_name']} (Part {x['other_part']})")
            L += [f"- **{x['other_name'] if rel == 'resonates' else where}**"
                  + (f" ({where})" if rel == "resonates" else "")
                  + f"; this card's Part {x['part']}; {x['confidence']} confidence.",
                  f"  - Shared claim: {x['mechanism']}",
                  f"  - Here: \"{x['mine']}\"",
                  f"  - There: \"{x['theirs']}\""]
        L.append("")
    return "\n".join(L).rstrip("\n") + "\n\n"


def apply_section(text, section, today):
    """Replace the Resonance section; update `Card Modified Date` when the text changes."""
    if not SECTION_RE.search(text):
        raise ValueError("card has no '## Resonance' section")
    new = SECTION_RE.sub(lambda m: section, text, count=1)
    if new != text:
        new = re.sub(r"^Card Modified Date: .*$", f"Card Modified Date: {today}", new, count=1, flags=re.M)
    strip = lambda t: re.sub(r"^Card Modified Date: .*$", "", SECTION_RE.sub("", t, count=1), flags=re.M)  # noqa: E731
    assert strip(new) == strip(text), "only the Resonance section and the modified date may change"
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    rows = [json.loads(l) for l in REGISTRY.open(encoding="utf-8")]
    card_path_of, paths_by_uid = {}, {}
    for line in CARDS.open(encoding="utf-8"):
        r = json.loads(line)
        card_path_of[r["card_uid"]] = r["path"]
    links = links_by_card(rows, card_path_of)
    changed = linked = 0
    samples = []
    for uid, rel in sorted(card_path_of.items()):
        f = JOURNALING / rel
        if not f.exists():          # the conversation summary lives elsewhere and is not part of this
            continue
        section = render(links.get(uid, []))
        text = f.read_text(encoding="utf-8")
        new = apply_section(text, section, dt.date.today().isoformat())
        linked += bool(links.get(uid))
        if new != text:
            changed += 1
            if len(samples) < 2 and links.get(uid):
                samples.append((rel, section))
            if args.apply:
                f.write_text(new, encoding="utf-8")
    print(f"cards with links {linked}; cards whose text changes {changed}")
    for rel, s in samples:
        print(f"\n--- {rel}\n{s[:1800]}")
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")


if __name__ == "__main__":
    main()

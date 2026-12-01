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
Source ideas: a card that is cited as a source by an idea card (the idea card's Source Files line carries this
vlog's `source-uid:`) also gets an "## Ideas From This Entry" section, just above Resonance, naming each such idea
card and, where the resonance review compared them, which Parts of this entry match it. Built from the idea cards'
own citations, so it is complete (not only the pairs the review saw). Cards with none get no such section.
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

MANUAL_IDEAS = paths.ARCHIVE_INDEX / "vlog_resonance" / "vlog_source_ideas_manual.json"
REGISTRY = paths.ARCHIVE_INDEX / "vlog_resonance_registry.jsonl"
CARDS = paths.ARCHIVE_INDEX / "vlog_summary_cards.jsonl"
JOURNALING = paths.CATALOG / "Journaling"
RUN_DATE = "2026-11-30"
RANK = {"high": 0, "medium": 1}
SECTION_RE = re.compile(r"^## Resonance\n.*?(?=^## )", re.S | re.M)
IDEAS_RE = re.compile(r"^## Ideas From This Entry\n.*?(?=^## )", re.S | re.M)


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


def q(text):
    """A quote in quotation marks; the not-found marker stands alone."""
    return text if text == "[Quote Not Found]" else f'"{text}"'


def render(links):
    if not links:
        return f"## Resonance\nRun {RUN_DATE}. No resonance found at the agreed standard.\n\n"
    L = ["## Resonance", f"Run {RUN_DATE}; links kept at high or medium confidence, each backed by a verbatim quote "
         "from both sides (checked by code).", ""]
    groups = (("resonates", True, "### Resonates with idea cards"), ("recurs", False, "### Recurs in other vlogs"),
              ("recurs", True, "### Language recurs in idea cards"))
    for rel, is_card, head in groups:
        sel = sorted((x for x in links if x["relation"] == rel and ("other_path" in x) == is_card),
                     key=lambda x: (RANK[x["confidence"]], -x["sim"], x["other_name"], x["part"]))
        if not sel:
            continue
        L += [head, ""]
        for x in sel:
            where = (f"`{x['other_path']}`" if is_card else f"{x['other_name']} (Part {x['other_part']})")
            L += [f"- **{x['other_name'] if is_card else where}**"
                  + (f" ({where})" if is_card else "")
                  + f"; this card's Part {x['part']}; {x['confidence']} confidence.",
                  f"  - Shared claim: {x['mechanism']}",
                  f"  - Here: {q(x['mine'])}",
                  f"  - There: {q(x['theirs'])}"]
        L.append("")
    return "\n".join(L).rstrip("\n") + "\n\n"


def render_ideas(ideas):
    """ideas: [(idea card path, [Part numbers][, note])] -> the section text ('' when there are none)."""
    if not ideas:
        return ""
    L = ["## Ideas From This Entry", "This entry is cited as a source by:", ""]
    for path, parts, *note in sorted(ideas):
        L.append(f"- **{card_name(path)}** (`{path}`)" + (f"; matches this entry's Part{'s' if len(parts) > 1 else ''} "
                                                         + ", ".join(str(n) for n in sorted(parts)) if parts else "")
                 + (f" ({note[0]})" if note and note[0] else ""))
    return "\n".join(L) + "\n\n"


def source_ideas(registry_rows, src_of):
    """{vlog source uid: [(idea card path, [Parts])]} from the idea cards' own source-uid citations (scan of the
    Catalog outside Journaling), with Parts from registry rows held as same-source. `src_of`: vlog card uid ->
    its source uid."""
    vlog_sources = set(src_of.values())
    out = defaultdict(dict)
    for p in [_p for _p in paths.CATALOG.rglob("*.md") if _p.relative_to(paths.CATALOG).parts[0] != "Journaling"
              and _p.relative_to(paths.CATALOG).parts[0] != "_TBD"]:            # _TBD cards are not live ideas yet
        rel = p.relative_to(paths.CATALOG).as_posix()
        body = p.read_text(encoding="utf-8", errors="ignore")
        if "Card Type: Summary" in body[:600]:                                  # a Summary card is not an idea card
            continue
        for u in set(re.findall(r"source-uid:([0-9a-f-]{36})", body)):
            if u in vlog_sources:
                out[u][rel] = set()
    for r in registry_rows:
        if r["hold_reason"] != "same-source":
            continue
        part = next(m for m in r["members"] if "#p" in m)
        card = next(m for m in r["members"] if "#p" not in m)
        uid, n = part.split("#p")
        src = src_of.get(uid)
        if src and card in out.get(src, {}):
            out[src][card].add(int(n))
    result = {u: [(c, sorted(ps)) for c, ps in d.items()] for u, d in out.items()}
    if MANUAL_IDEAS.exists():           # hand additions: the idea came from this entry though no source-uid says so
        for m in json.loads(MANUAL_IDEAS.read_text(encoding="utf-8")):
            src = src_of.get(m["card_uid"])
            if src is None:
                continue
            if not any(c == m["idea"] for c, *_ in result.get(src, [])):
                result.setdefault(src, []).append((m["idea"], sorted(m["parts"]), m.get("note")))
    return result


def apply_section(text, section, today, ideas_section=""):
    """Replace the Resonance section (and the Ideas From This Entry section just above it); update
    `Card Modified Date` when the text changes."""
    if not SECTION_RE.search(text):
        raise ValueError("card has no '## Resonance' section")
    new = IDEAS_RE.sub("", text, count=1)
    new = SECTION_RE.sub(lambda m: ideas_section + section, new, count=1)
    if new != text:
        new = re.sub(r"^Card Modified Date: .*$", f"Card Modified Date: {today}", new, count=1, flags=re.M)
    strip = lambda t: re.sub(r"^Card Modified Date: .*$", "", IDEAS_RE.sub("", SECTION_RE.sub("", t, count=1), count=1),  # noqa: E731
                             flags=re.M)
    assert strip(new) == strip(text), "only the Ideas / Resonance sections and the modified date may change"
    return new


def conversation_ideas(apply):
    """The Summary cards under Catalog/Conversation/<name>/ (conversations, and the entries sorted there) get their
    "Ideas From This Entry" section too, from the idea cards that cite their source (one scan of the Catalog for all)."""
    cards = []
    for f in sorted((paths.CATALOG / "Conversation").rglob("*.md")):
        text = f.read_text(encoding="utf-8")
        uid = re.search(r"source-uid:(\S+)", text)
        card_uid = re.search(r"^Card UID: (\S+)", text, re.M)
        if "Card Type: Summary" in text[:600] and uid and card_uid and SECTION_RE.search(text):
            cards.append((f, text, uid.group(1), card_uid.group(1)))
    ideas = source_ideas([], {c[3]: c[2] for c in cards})
    for f, text, src, _ in cards:
        new = apply_section(text, SECTION_RE.search(text).group(0), dt.date.today().isoformat(), render_ideas(ideas.get(src, [])))
        if apply and new != text:
            f.write_text(new, encoding="utf-8")
    return len(cards)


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
    src_of = {r["card_uid"]: r["source_uid"] for r in map(json.loads, CARDS.open(encoding="utf-8"))}
    ideas = source_ideas(rows, src_of)
    changed = linked = 0
    samples = []
    for uid, rel in sorted(card_path_of.items()):
        f = JOURNALING / rel
        if not f.exists():          # the conversation summary lives elsewhere and is not part of this
            continue
        section = render(links.get(uid, []))
        text = f.read_text(encoding="utf-8")
        new = apply_section(text, section, dt.date.today().isoformat(), render_ideas(ideas.get(src_of[uid], [])))
        linked += bool(links.get(uid))
        if new != text:
            changed += 1
            if len(samples) < 2 and links.get(uid):
                samples.append((rel, section))
            if args.apply:
                f.write_text(new, encoding="utf-8")
    conv = conversation_ideas(args.apply)
    print(f"conversation Summary cards given an Ideas section: {conv}")
    print(f"cards with links {linked}; cards whose text changes {changed}; cards cited as an idea's source "
          f"{sum(1 for u in card_path_of if ideas.get(src_of[u]))}")
    for rel, s in samples:
        print(f"\n--- {rel}\n{s[:1800]}")
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")


if __name__ == "__main__":
    main()

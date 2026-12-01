#!/usr/bin/env python3
"""Handle-attribution report (Addendum 6, Step 11). Read only: no card is changed.

Lists every live card whose Summary, Detailed Description or Open Questions text contains a journal-owner handle:
`paladincub` followed by anything (digits or other suffix), case-insensitive (Carlos, 2026-10-12: any version of
`paladincub` is him). For each card: title, path, Card UID, category, Card Created Date, whether its Source Files
lists author comments, and the sentence(s) containing the handle (first 300 characters each). Cards are grouped by
whether any such sentence frames the handle as a separate or uncertain person (`seemingly`, `another handle`,
`different handle`, `presumably`, `a close collaborator`, `distinct`, `separate persona`) or just names it.

Output: Archive Index/author_handle_attribution_2026-10.md (chunked at 240 KB; refuses to overwrite unless --force).

Usage:
    ./author_handle_attribution_report.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 6)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import paths  # noqa: E402

OUT = paths.ARCHIVE_INDEX / "author_handle_attribution_2026-10.md"
CHUNK_BYTES = 240_000
HANDLE_RE = re.compile(r"paladincub\w*", re.I)
FRAMING_RE = re.compile(r"seemingly|another handle|different handle|presumably|a close collaborator|distinct|separate persona", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(*\[])|\n+")


def handle_sentences(text):
    """Sentences of `text` containing a handle -> [(sentence, framed_as_separate_or_uncertain)]."""
    out = []
    for sent in SENT_SPLIT.split(text or ""):
        if HANDLE_RE.search(sent):
            s = sent.strip()
            out.append((s, bool(FRAMING_RE.search(s))))
    return out


def excerpt(sent, width=300):
    """First `width` characters, or a window of that width around the handle when the sentence is longer."""
    if len(sent) <= width:
        return sent
    m = HANDLE_RE.search(sent)
    start = max(0, min(m.start() - 120, len(sent) - width))
    return ("..." if start else "") + sent[start:start + width] + ("..." if start + width < len(sent) else "")


def scan_card(text):
    """-> dict or None for a card text. Looks only in Summary, Detailed Description and Open Questions."""
    parsed = cardtext.parse_card(text)
    secs = {"Summary": parsed["summary"], "Detailed Description": parsed["detail"],
            "Open Questions": "\n".join(l for _n, l in parsed["open_questions"])}
    hits = []
    for name, body in secs.items():
        for sent, framed in handle_sentences(body):
            hits.append({"section": name, "sentence": excerpt(sent), "framed": framed})
    if not hits:
        return None
    lines = cardtext.source_lines(text)
    return {"title": parsed["title"], "card_uid": cardtext.header_field(text, "Card UID"),
            "created": cardtext.header_field(text, "Card Created Date"), "hits": hits,
            "source_lists_author_comments": any("author comments" in l or "LiveJournal comment" in l for l in lines),
            "framed": any(h["framed"] for h in hits)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if OUT.exists() and not args.force:
        print("output exists; use --force")
        return 1
    cards, scanned = [], 0
    for f in sorted([_p for _p in paths.CATALOG.rglob("*.md") if _p.relative_to(paths.CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        scanned += 1
        r = scan_card(f.read_text(encoding="utf-8"))
        if r:
            r["path"] = str(f.relative_to(paths.CATALOG))
            r["category"] = r["path"].split("/")[0]
            cards.append(r)
    framed = [c for c in cards if c["framed"]]
    plain = [c for c in cards if not c["framed"]]
    merged = {"The Bear Beauty Myth and the Coming of Post-Bear", "On Nobody Owning \"At Last\" (Songs, Singers, and the Myth of Ownership)",
              "The Advocate's Naked Truth, and the Bodies It Left Out", "On \"Doesn't Mind\": Fat Attraction and the Limits of a Borrowed Vocabulary",
              "On Leno at 10: Profitability as a Different Kind of Success", "Just The Right Size: On Desire, Advertising, and the Shame of Wanting Fat Men",
              "On \"So You Think You Can Dance\" and the Pink Elephants No One Names", "On Running Into Every Ex-Boyfriend You've Ever Had In One Weekend",
              "On Being Broken By a Comic Panel"}
    L = ["# Journal-owner handle attribution (2026-10)", "",
         "Read only; no card changed. Handle pattern: `paladincub` + anything, case-insensitive (Carlos, 2026-10-12: any version is him). "
         "Looked at each live card's Summary, Detailed Description and Open Questions. A card is **framed** when a sentence naming the handle also "
         "contains one of: seemingly, another handle, different handle, presumably, a close collaborator, distinct, separate persona. "
         "This is a phrase match, a size check for Carlos and Desktop, not a reading of each card.", "",
         f"- Live cards scanned: **{scanned:,}**",
         f"- Cards naming the handle: **{len(cards)}** (by category: " + ", ".join(f"{k} {sum(c['category'] == k for c in cards)}" for k in sorted({c['category'] for c in cards})) + ")",
         f"- **Framed as a separate or uncertain person: {len(framed)}**; just names it: {len(plain)}",
         f"- Of the nine merged survivors: {sum(c['title'] in merged for c in cards)} name the handle; {sum(c['title'] in merged for c in framed)} are framed", "",
         f"- Cards naming the handle whose Source Files lists author comments: {sum(c['source_lists_author_comments'] for c in cards)}", ""]

    sections = []

    def block(group, heading):
        sections.append(f"\n## {heading} ({len(group)})\n")
        for c in sorted(group, key=lambda c: c["path"]):
            B = [f"### {c['title']}" + ("  (merged survivor)" if c["title"] in merged else ""),
                 f"- `{c['path']}` | Card UID `{c['card_uid']}` | {c['category']} | created {c['created']} | Source Files lists author comments: {'yes' if c['source_lists_author_comments'] else 'no'}"]
            B += [f"  - ({h['section']}{', framed' if h['framed'] else ''}) {h['sentence']}" for h in c["hits"]]
            sections.append("\n".join(B) + "\n")

    block(framed, "Framed as a separate or uncertain person")
    block(plain, "Names the handle without that framing")
    parts, cur = [], "\n".join(L) + "\n"
    for piece in sections:
        if len((cur + piece).encode()) > CHUNK_BYTES:
            parts.append(cur)
            cur = ""
        cur += piece + "\n"
    parts.append(cur)
    names = [OUT.name] + [f"author_handle_attribution_2026-10_part{i}.md" for i in range(2, len(parts) + 1)]
    for n, t in zip(names, parts):
        (paths.ARCHIVE_INDEX / n).write_text(t, encoding="utf-8")
    print(f"cards naming the handle: {len(cards)} (framed {len(framed)}, plain {len(plain)}); scanned {scanned}")
    for n in names:
        print(f"{n}: {(paths.ARCHIVE_INDEX / n).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

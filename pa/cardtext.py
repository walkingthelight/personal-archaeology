"""Read the parts of a catalog card that downstream passes need: Title (H1), Summary,
Detailed Description, the numbered Open Questions, and the Card UID.

Open Questions numbered above 5 are prior manual write-back annotations (resonance
connection notes), never organic content, so anything that shows card text to a model or
writes it to a file Desktop reads strips them (Fix 5, `Resonance by API - Production
Cluster Review Pass.md`). `strip_open_questions_beyond` is the same rule as
`model_selection_test.strip_extra_open_questions`, reimplemented here because `pa/` must not
import from `py scripts/`; `tests/test_cardtext.py` proves the two agree on every live card.

Project: Personal Archaeology shared layer (pa/)
Status: active
Needs: stdlib only
"""
import re

OQ_HEADER_RE = re.compile(r"^##\s*Open Questions\b")
OQ_ITEM_RE = re.compile(r"^\s*(\d+)\.")
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
UID_RE = re.compile(r"^Card UID:\s*(\S+)", re.M)


def strip_open_questions_beyond(text, max_n=5):
    """Drop every Open Questions line whose item number is greater than max_n."""
    out = []
    in_oq = False
    for line in text.split("\n"):
        if line.strip().startswith("## Open Questions"):
            in_oq = True
            out.append(line)
            continue
        if in_oq:
            m = OQ_ITEM_RE.match(line)
            if m and int(m.group(1)) > max_n:
                continue
        out.append(line)
    return "\n".join(out)


def _sections(text):
    """{section name: body text} for the card's `## ` sections."""
    sections = {}
    name = None
    buf = []
    for line in text.split("\n"):
        m = SECTION_RE.match(line)
        if m:
            if name is not None:
                sections[name] = "\n".join(buf).strip()
            name, buf = m.group(1), []
        elif name is not None:
            buf.append(line)
    if name is not None:
        sections[name] = "\n".join(buf).strip()
    return sections


def parse_card(text):
    """-> dict(title, uid, summary, detail, open_questions=[(n, line)], has_structure).
    Missing parts are None / []. `has_structure` is False for cards with neither Summary
    nor Detailed Description (nonstandard cards)."""
    title_m = re.search(r"^#\s+(.+?)\s*$", text, re.M)
    uid_m = UID_RE.search(text)
    sections = _sections(text)
    oq = []
    # Older cards use "## Description" / "## Questions" (documented format drift).
    oq_body = sections.get("Open Questions", sections.get("Questions", ""))
    for line in oq_body.split("\n"):
        m = OQ_ITEM_RE.match(line)
        if m:
            oq.append((int(m.group(1)), line.strip()))
    return {
        "title": title_m.group(1) if title_m else None,
        "uid": uid_m.group(1) if uid_m else None,
        "summary": sections.get("Summary"),
        "detail": sections.get("Detailed Description", sections.get("Description")),
        "open_questions": oq,
        "has_structure": any(k in sections for k in ("Summary", "Detailed Description", "Description")),
    }


def compose_card_text(parsed, max_oq=5, max_detail_chars=None):
    """Title, Summary, Detailed Description, Open Questions numbered 1..max_oq, as markdown.
    max_detail_chars cuts the Detailed Description at a sentence boundary."""
    parts = [f"# {parsed['title']}"] if parsed["title"] else []
    if parsed["summary"]:
        parts.append("## Summary\n" + parsed["summary"])
    if parsed["detail"]:
        detail = parsed["detail"]
        if max_detail_chars:
            detail = cut_at_sentence(detail, max_detail_chars)
        parts.append("## Detailed Description\n" + detail)
    oq = [line for n, line in parsed["open_questions"] if n <= max_oq]
    if oq:
        parts.append("## Open Questions\n" + "\n".join(oq))
    return "\n\n".join(parts)


def cut_at_sentence(text, limit):
    """Cut text to at most `limit` characters, at the last sentence end before the limit
    (falls back to the last space, then a hard cut). Text already short enough is returned
    unchanged; a cut text ends with an ellipsis marker."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?][\"')\]*]*(?=\s)", head)]
    if ends and ends[-1] >= limit * 0.5:
        return head[: ends[-1]].rstrip() + " [...]"
    sp = head.rfind(" ")
    return (head[:sp] if sp > 0 else head).rstrip() + " [...]"


SOURCE_SECTION_RE = re.compile(r"^## Source Files[ \t]*\n(.*?)(?=^## |\Z)", re.S | re.M)
SOURCE_UID_RE = re.compile(r"\|\s*source-uid:\s*([0-9a-fA-F-]{36})\s*$")


def source_lines(text):
    """The `- ` lines of the card's `## Source Files` section ([] when there is none)."""
    m = SOURCE_SECTION_RE.search(text)
    return [l.rstrip() for l in m.group(1).splitlines() if l.strip().startswith("-")] if m else []


def source_uids(text):
    """source-uids on the card's Source Files lines, in order, duplicates kept. A line with no uid
    (the 347 unresolved lines) contributes nothing; use `source_lines` to see those."""
    out = []
    for line in source_lines(text):
        m = SOURCE_UID_RE.search(line)
        if m:
            out.append(m.group(1).lower())
    return out


def header_field(text, name):
    """Value of a `Name: value` header line in the card's header block (before the H1), or None."""
    head = text.split("\n# ", 1)[0]
    m = re.search(rf"^{re.escape(name)}:[ \t]*(.*?)\s*$", head, re.M)
    return m.group(1) if m else None


def detailed_description(text):
    """The card's Detailed Description (`## Description` on older cards), or None. The single extraction used both when a
    resonance request is built and when a quote is verified, so the verifier checks exactly the text that was sent."""
    return parse_card(text)["detail"]


def quotable_text(text):
    """Text a model may quote from: the Detailed Description, or, for a card with no Summary / Detailed Description
    structure (sent as its whole body with Open Questions above 5 stripped), that body."""
    parsed = parse_card(text)
    if parsed["has_structure"] and parsed["title"]:
        return parsed["detail"] or ""
    return strip_open_questions_beyond(text, 5).strip()

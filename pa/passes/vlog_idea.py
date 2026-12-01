"""Vlog Idea-card pass (Pass 2): one call per vlog entry the Summary-card pass marked `Idea?` TRUE returns zero or more
card blocks (title, summary, detailed description, five open questions, category and subfolder, boundary quotes) or
`===NO CARD===` with a reason. Prompt: `Briefs and Documentation/Vlog Idea Card Prompt - DRAFT for sign-off.md`.

parse() turns the reply into {"cards": [...], "no_card_reason": str|None}; postcheck() runs the mechanical checks against
the transcript the model was shown: every quoted span in a description verbatim (pa/batch/quotes.py, after repairing a span
the model altered by a word or two to the transcript's own text, at 90% or better and without flipping a negation), the two
boundary quotes verbatim and at least six words, category / subfolder / idea type valid, exactly five open questions.
Request-building stays in py scripts/vlog_idea_build_requests.py.

Status: active (new 2026-11-30)

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import difflib
import json
import re

from pa import paths
from pa.batch.parsing import scan_fields
from pa.batch.quotes import verify_quotes
from pa.batch.spec import PassSpec
from pa.passes import vlog_summary as vs

DATA_DIR = paths.ARCHIVE_INDEX / "vlog_idea"
CATEGORIES = ("Essays", "Fiction", "Odds and Ends")
IDEA_TYPES = ("essay-worthy", "proto-essay", "vignette", "premise", "story-idea", "character-concept", "poetry-lyrics", "other",
              "monologue: theatrical", "monologue: talking", "monologue")   # "monologue: talking" accepted from 2026-11-30 (Carlos); "monologue" is a model-chosen type outside the list
SUBFOLDERS = {
    "Essays": ("Family, Grief & Memory", "Media & Pop Culture Criticism", "Philosophy & Frameworks", "Politics, Law & Society",
               "Queer Identity & Bear Culture", "Race, Language & Latino Identity", "Relationships & Love", "Self & Psychology",
               "Sports", "Work, Money & Ambition", "Writing, Voice & Craft"),
    "Fiction": ("Assorted Fiction Material", "Comic Dialogue & Punchlines", "Dream Transcriptions", "Erotica & Adult Archives",
                "Film, TV & Comics Pitches", "Grab Bag & Fragment Collections", "Internal Dialogue & Self-Interrogation",
                "Personal Archives", "Piano Bar Scenes", "Relationship & Breakup Fiction", "Sketch & Comedy Pitches",
                "Speculative & Game Premises", "Standalone Premises", "Text & Chat Exchanges", "Theater & Scripted Scenes",
                "Theatrical Monologue", "Therapy Session Scenes", "Workplace & Office Banter", "Worldbuilding & Cosmology"),
    "Odds and Ends": ("Poetry & Lyrics", "Proto-Essays"),
}
QUESTIONS = [f"open_question_{i}" for i in range(1, 6)]
FIELDS = ["idea_type", "category", "subfolder", "title", "summary", "detailed_description", *QUESTIONS,
          "source_start", "source_end", "confidence"]
BLOCK_RE = re.compile(r"^===(CARD:\s*\d+|NO CARD)===\s*$", re.M)
QUOTED_RE = re.compile(r'"([^"]+)"')


def parse(text):
    """-> (record | None, problems). None (no blocks at all) becomes a parse_failed error the runner can retry."""
    marks = list(BLOCK_RE.finditer(text))
    if not marks:
        return None, ["no ===CARD:n=== or ===NO CARD=== block found"]
    cards, reason, problems = [], None, []
    for i, m in enumerate(marks):
        body = text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        if m.group(1) == "NO CARD":
            r = scan_fields(body, ["reason"])
            reason = r.get("reason") or "(no reason given)"
            continue
        card = scan_fields(body, FIELDS)
        conf = re.match(r"\s*(high|medium|low)\b[^\n]*(.*)", card.get("confidence", ""), re.S | re.I)
        if conf:                       # the model sometimes adds a note after the confidence word: keep it aside
            card["confidence"] = conf.group(0).split()[0].lower().strip(".,;:")
            tail = card.get("confidence_tail") or conf.group(0)[len(conf.group(0).split()[0]):].strip(" \n-—.,;:")
            if tail:
                card["trailing_note"] = tail
        miss = [f for f in FIELDS if not card.get(f, "").strip()]
        if miss:
            problems.append(f"card {len(cards) + 1} missing or empty: {miss}")
        cards.append(card)
    if reason and cards:             # cards plus a NO CARD note: the note explains what was left out, the cards stand
        reason_note, reason = reason, None
    else:
        reason_note = None
    for card in cards:
        cat, sub = card.get("category"), card.get("subfolder", "")
        if cat in SUBFOLDERS and sub and sub not in SUBFOLDERS[cat] and not sub.startswith("NEW:"):
            near = difflib.get_close_matches(sub, SUBFOLDERS[cat], n=1, cutoff=0.75)    # a typo of a listed subfolder
            if near:
                card["subfolder"], card["subfolder_was"] = near[0], sub
    return {"cards": cards, "no_card_reason": reason, "left_out_note": reason_note}, problems


def _repair_spans(description, transcript):
    """A double-quoted span (no ellipsis) that is not in the transcript is replaced by the transcript's own nearest passage
    (90% similar, then 80% for spans of eight words or more, never across a change in negation words). If nothing is close
    the quotation marks come off, so the model's own wording is not presented as a quotation. -> (text, repaired, unquoted)."""
    norm = re.sub(r"\s+", " ", transcript)
    n = u = 0

    def fix(m):
        nonlocal n, u
        span = m.group(1)
        if vs.found(span, transcript, norm) or len(span.split()) < 2:
            return m.group(0)

        def repair(seg):
            if len(seg.split()) < 2 or vs.found(seg, transcript, norm):
                return seg, 0
            for ratio in (0.9, 0.8 if len(seg.split()) >= 8 else None):
                w = vs.nearest_window(seg, transcript, ratio) if ratio else None
                if w and vs._neg(w) == vs._neg(seg):
                    return w, 1
            return None, 0
        parts = re.split(r"(\.\.\.|\u2026)", span)          # an excerpted quote: repair each piece between the ellipses
        out, changed = [], 0
        for part in parts:
            if part in ("...", "\u2026"):
                out.append(part)
                continue
            lead, core, tail = re.match(r"(\s*)(.*?)(\s*)$", part, re.S).groups()
            fixed, c = repair(core)
            if fixed is None:
                u += 1
                return span
            out.append(lead + fixed + tail)
            changed += c
        n += changed
        return '"' + "".join(out) + '"' if changed else m.group(0)
    return QUOTED_RE.sub(fix, description), n, u


def _extend(q, transcript, at_end):
    """An anchor of fewer than six words that is in the transcript grows to six words using the transcript's own words."""
    words = q.split()
    if len(words) >= 6 or not q:
        return q
    m = re.search(r"\s+".join(re.escape(w) for w in words), transcript, re.I)
    if not m:
        return q
    tw = transcript.split()
    flat = " ".join(tw)
    m2 = re.search(r"\s+".join(re.escape(w) for w in words), flat, re.I) or m
    i = len(flat[:m2.start()].split())
    lo, hi = (max(0, i + len(words) - 6), i + len(words)) if at_end else (i, min(len(tw), i + 6))
    return " ".join(tw[lo:hi])


def snap_card(card, transcript):
    """Repair near-miss boundary quotes and description quotes in place; returns how many pieces changed."""
    n = 0
    norm = re.sub(r"\s+", " ", transcript)
    for k in ("source_start", "source_end"):
        q = card.get(k, "")
        new = vs.snap_piece(q, transcript)
        if new == q and q and not vs.found(q, transcript, norm):
            w = vs.nearest_window(q, transcript) or (vs.nearest_window(q, transcript, 0.8) if len(q.split()) >= 8 else None)
            new = w or q
        if vs.found(new, transcript, norm):
            new = _extend(new, transcript, k == "source_end")
        if new != q:
            card[k], n = new, n + 1
    if card.get("detailed_description"):
        card["detailed_description"], d, u = _repair_spans(card["detailed_description"], transcript)
        n += d + u
        if u:
            card["unquoted_spans"] = u
    return n


_RANK = {"high": 0, "medium": 1, "low": 2}


def check_card(card, transcript, index=1):
    """Problems for one card: values valid, anchors and quotes verbatim."""
    out, norm = [], re.sub(r"\s+", " ", transcript)
    tag = f"card {index}"
    if card.get("idea_type") not in IDEA_TYPES:
        out.append(f"{tag}: unknown idea_type {card.get('idea_type')!r}")
    cat = card.get("category")
    if cat not in CATEGORIES:
        out.append(f"{tag}: unknown category {cat!r}")
    else:
        sub = card.get("subfolder", "")
        if sub not in SUBFOLDERS[cat] and not sub.startswith("NEW:"):
            out.append(f"{tag}: subfolder {sub!r} is neither listed for {cat} nor NEW:")
    if card.get("confidence") not in ("high", "medium", "low"):
        out.append(f"{tag}: confidence {card.get('confidence')!r}")
    for k in ("source_start", "source_end"):
        q = card.get(k, "")
        if len(q.split()) < 6:
            out.append(f"{tag}: {k} under six words")
        elif not vs.found(q, transcript, norm):
            out.append(f"{tag}: {k} not found verbatim in the transcript")
    for p in verify_quotes(card.get("detailed_description", ""), transcript):
        out.append(f"{tag}: {p}")
    for f in ("title", "summary", "detailed_description", *QUESTIONS):
        if "\n" in card.get(f, "") or not card.get(f, "").strip():
            out.append(f"{tag}: {f} empty or multi-line")
    return out


def entry_of(content):
    """The transcript back out of the user message the model was shown."""
    return content.split("TRANSCRIPT:\n", 1)[1].split("\n\nIDEA TYPES AND POINTERS:", 1)[0]


def load_context():
    requests = json.loads((DATA_DIR / "vlog_idea_requests.json").read_text(encoding="utf-8"))
    pilot = DATA_DIR / "vlog_idea_pilot_requests.json"
    if pilot.exists():
        requests += json.loads(pilot.read_text(encoding="utf-8"))
    return {r["custom_id"]: entry_of(r["params"]["messages"][0]["content"]) for r in requests}


AUTHORSHIP_RE = re.compile(r"authorship|not clear whether|unclear whether|may be an existing|existing song|not (his|carlos's) own|"
                           r"whether (these|the) lyrics|someone else's (song|lyrics|poem)|song he did not write", re.I)


def authorship_doubtful(card):
    """Lyrics or a poem whose own description says the transcript does not show Carlos wrote them: not carded (Carlos, 2026-11-30)."""
    text = card.get("detailed_description", "") + " " + card.get("trailing_note", "")
    return card.get("idea_type") == "poetry-lyrics" and bool(AUTHORSHIP_RE.search(text))


def postcheck(custom_id, record, context):
    transcript, problems = context[custom_id], []
    for i, card in enumerate(record["cards"], 1):
        if authorship_doubtful(card):
            card["held"] = "authorship unconfirmed (song or poem that may not be his)"
        n = snap_card(card, transcript)
        if n:
            card["snapped_pieces"] = n
        problems += check_card(card, transcript, i)
    return problems


SPEC = PassSpec(
    name="vlog_idea",
    data_dir=DATA_DIR,
    parse=parse,
    load_context=load_context,
    postcheck=postcheck,
    flagged_style="lines",
    poll_interval=120,
    retry_max_tokens=20000,
)

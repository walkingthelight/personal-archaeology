"""Handle correction (Resonance close-out brief, Step 1): any version of `paladincub` is Carlos's own LiveJournal handle, so a card that treats it as
another person, an unknown, or an open question is corrected by whole-sentence replacement. The model proposes the edits (one request per card);
this module scans the archive for candidate cards, parses the model's fixed output structure, and VERIFIES every edit mechanically before anything can be
applied. Pure functions; nothing here calls the API or writes a card.

Mechanical checks per edit (any failure puts the card in `needs_desktop_review`; nothing is applied for it):
  * structure: one `result:` line (`no-change` or `change`), edits numbered 1..N in order with section / original / corrected each exactly once,
    no other lines, at most 6 edits, no edit lines on `no-change`, at least one on `change`;
  * `edit_N_original` appears EXACTLY ONCE, verbatim, in the named section (summary, description, or the named question line);
  * quoted spans (text inside double quotation marks) are kept identical in a Summary/Description sentence edit; a replaced Open Question may only
    quote text that is verbatim in the card;
  * the corrected text introduces no number or capitalized name beyond `Carlos` and the handle itself: for a Summary/Description edit, compared with the
    original sentence; for an Open Question edit, compared with the whole card (a replacement question about the card's content must be able to name things
    the card names; decided with Carlos's "use your defaults", 2026-10-12);
  * the corrected text differs from the original, and two edits in one card do not overlap.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import re

from pa import cardtext, paths
from pa.batch.spec import PassSpec

SPEC = PassSpec(name="handle_correction", data_dir=paths.ARCHIVE_INDEX, poll_interval=60, parse=None,
                requests_file="handle_correction_requests_2026-10.json", state_file="handle_correction_batch_state_2026-10.json",
                manifest_file="handle_correction_manifest_2026-10.json", parsed_file="handle_correction_parsed_2026-10.json")

HANDLE_RE = re.compile(r"paladincub\w*", re.I)
SECTIONS = ("summary", "description", "question_1", "question_2", "question_3", "question_4", "question_5")
MAX_EDITS = 6
RESULT_RE = re.compile(r"^result:\s*(.*?)\s*$", re.M)
EDIT_RE = re.compile(r"^edit_(\d+)_(section|original|corrected):[ \t]*(.*?)\s*$", re.M)
QUOTE_RE = re.compile(r"[\"“]([^\"“”]+)[\"”]")
TOKEN_RE = re.compile(r"\b(?:[A-Z][\w'’-]*|\d[\d,.]*)\b")


def scan_card(text):
    """True when the card's Summary, Detailed Description or any Open Question names the handle (the brief's scope)."""
    p = cardtext.parse_card(text)
    body = "\n".join([p["summary"] or "", p["detail"] or ""] + [l for _n, l in p["open_questions"]])
    return bool(HANDLE_RE.search(body))


def sections_of(text):
    """{section key: text} the model may edit: summary, description, question_1..5 (the line, number included)."""
    p = cardtext.parse_card(text)
    out = {"summary": p["summary"] or "", "description": p["detail"] or ""}
    for n, line in p["open_questions"]:
        if n <= 5:
            out[f"question_{n}"] = line
    return out


def parse_response(text, max_edits=MAX_EDITS):
    """-> dict(result, edits=[{n, section, original, corrected}], problems=[...]). Strict: anything off is a problem."""
    problems = []
    results = RESULT_RE.findall(text)
    result = results[0].lower() if len(results) == 1 else None
    if len(results) != 1:
        problems.append(f"expected exactly one `result:` line, found {len(results)}")
    elif result not in ("no-change", "change"):
        problems.append(f"result is {results[0]!r}, expected no-change or change")
    fields = {}
    for n, key, val in EDIT_RE.findall(text):
        k = (int(n), key)
        if k in fields:
            problems.append(f"edit_{n}_{key} appears more than once")
        fields[k] = val
    nums = sorted({n for n, _k in fields})
    if nums != list(range(1, len(nums) + 1)):
        problems.append(f"edits are not numbered 1..N in order: {nums}")
    edits = []
    for n in nums:
        missing = [k for k in ("section", "original", "corrected") if (n, k) not in fields]
        if missing:
            problems.append(f"edit {n} is missing {missing}")
            continue
        edits.append({"n": n, "section": fields[(n, "section")].strip().lower(), "original": fields[(n, "original")], "corrected": fields[(n, "corrected")]})
    known = re.compile(r"^(result|edit_\d+_(section|original|corrected)):")
    extra = [l for l in text.splitlines() if l.strip() and not known.match(l.strip())]
    if extra:
        problems.append(f"{len(extra)} line(s) outside the structure, e.g. {extra[0][:60]!r}")
    if result == "no-change" and edits:
        problems.append("result is no-change but edit lines are present")
    if result == "change" and not edits:
        problems.append("result is change but there are no edits")
    if len(edits) > max_edits:
        problems.append(f"{len(edits)} edits, at most {max_edits} allowed")
    return {"result": result, "edits": edits, "problems": problems}


def quoted_spans(s):
    return [m.strip() for m in QUOTE_RE.findall(s)]


def _sentence_start(text, pos):
    """True when position `pos` begins a sentence in `text` (start, after . ! ? : or a list number such as `3.`, ignoring opening quotes and Markdown)."""
    before = re.sub(r"[\s\"“'‘*_(\[]+$", "", text[:pos])
    return before == "" or before[-1] in ".!?:" or bool(re.fullmatch(r"(?:.*\n)?\s*\d+\.", before))


FUNCTION_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "how", "in", "is", "it", "its", "of", "on", "or", "so", "the", "then", "this", "that",
                  "to", "was", "were", "what", "when", "where", "which", "who", "why", "with", "he", "she", "they", "his", "her", "their", "does", "did", "do", "would",
                  "could", "should", "while", "after", "before", "later", "here", "there"}


def new_tokens(corrected, reference, lexicon=None):
    """Capitalized words and numbers in `corrected` that are neither in `reference` nor `Carlos` nor the handle. A capitalized word that only starts a
    sentence is ignored when its lowercase form is an ordinary word (a function word, or a word the card itself uses); a new name at the start of a sentence
    is still caught. A number is always checked."""
    lexicon = set(FUNCTION_WORDS) | {w.lower() for w in re.findall(r"[A-Za-z']+", lexicon if lexicon is not None else reference)}
    ref = {t.lower().strip("'’-.,") for t in TOKEN_RE.findall(reference)} | {w.lower() for w in re.findall(r"\w+", reference)}
    out = []
    for m in TOKEN_RE.finditer(corrected):
        t = m.group(0)
        base = re.sub(r"['’]s$", "", t.lower().strip("'’-.,"))  # a possessive (Carlos's) is the same name
        if base == "carlos" or HANDLE_RE.search(t) or base in ref:
            continue
        if t[0].isalpha() and _sentence_start(corrected, m.start()) and base in lexicon:
            continue
        out.append(t)
    return out


def verify(card_text, parsed):
    """Check every edit of a parsed response against the card text. -> list of failure strings (empty = all checks pass)."""
    fails = list(parsed["problems"])
    secs = sections_of(card_text)
    whole = "\n".join(secs.values()) + "\n" + (cardtext.parse_card(card_text)["title"] or "")
    spans = []
    for e in parsed["edits"]:
        tag = f"edit {e['n']} ({e['section']})"
        sec = e["section"]
        if sec not in SECTIONS:
            fails.append(f"{tag}: unknown section")
            continue
        body = secs.get(sec)
        if body is None:
            fails.append(f"{tag}: the card has no such section")
            continue
        count = body.count(e["original"]) if e["original"] else 0
        if count != 1:
            fails.append(f"{tag}: the original appears {count} times in the section (must be exactly once, verbatim)")
            continue
        if e["corrected"] == e["original"]:
            fails.append(f"{tag}: corrected text equals the original")
        is_q = sec.startswith("question_")
        oq, cq = quoted_spans(e["original"]), quoted_spans(e["corrected"])
        if is_q:
            bad = [q for q in cq if q not in whole]
            if bad:
                fails.append(f"{tag}: quoted span not verbatim in the card: {bad[0][:50]!r}")
        elif oq != cq:
            fails.append(f"{tag}: a quoted span changed")
        nt = new_tokens(e["corrected"], whole if is_q else e["original"], lexicon=whole)
        if nt:
            fails.append(f"{tag}: introduces {nt[:4]} (not in the {'card' if is_q else 'original sentence'})")
        start = body.index(e["original"])
        spans.append((sec, start, start + len(e["original"]), e["n"]))
    for i, (s1, a1, b1, n1) in enumerate(spans):
        for s2, a2, b2, n2 in spans[i + 1:]:
            if s1 == s2 and a1 < b2 and a2 < b1:
                fails.append(f"edits {n1} and {n2} overlap")
    return fails


def apply_edits(card_text, edits):
    """Exact, section-scoped replacement. -> new card text. Raises ValueError unless every original appears exactly once in its section
    (the section text itself must appear exactly once in the card)."""
    out = card_text
    for e in edits:
        p = cardtext.parse_card(out)  # re-parse: an earlier edit in the same section changes its text
        sec = e["section"]
        body = {"summary": p["summary"], "description": p["detail"]}.get(sec)
        if sec.startswith("question_"):
            n = int(sec.split("_")[1])
            body = next((line for k, line in p["open_questions"] if k == n), None)
        if not body or body.count(e["original"]) != 1 or out.count(body) != 1:
            raise ValueError(f"cannot apply edit {e['n']} ({sec}): original or its section is not unique")
        out = out.replace(body, body.replace(e["original"], e["corrected"]), 1)
    return out


def guard_edit(original, corrected):
    """Apply-time guard (close-out brief, Step 1 decisions): the apply cannot judge whether a rewrite makes Carlos talk to himself, so it refuses the two patterns
    Desktop found. -> list of reasons (empty = allowed). Class restriction and Desktop's read are the real protection."""
    out = []
    if re.search(r"Carlos['’]s phone number", corrected, re.I):
        out.append("the corrected text contains \"Carlos's phone number\"")
    if corrected.count("Carlos") >= original.count("Carlos") + 2:
        out.append("the corrected sentence names Carlos two or more times more often than the original (Carlos may be made to address himself)")
    return out

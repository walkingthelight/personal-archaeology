"""Anti-fabrication quote check: every quoted span in a model-written field must appear
verbatim in the source text the model was shown.

The project's core rule is that a claim needs a literal, checkable quote, and that
"checking a quote exists" means mechanically matching it against the real source (see
Personal Archaeology Guidelines: "Every claim traces to something real"). This is that
checker, shared by every drafting pass. A mismatch is *flagged*, not dropped — the rest of
the entry may still be sound, and a person should look.

Method: take every double-quoted span (pairing rule: see verify_quotes) in the field, split each on internal ellipses (the
model legitimately excerpts non-adjacent parts of a longer quote), and require each segment
to be a normalized substring of the source.

Normalization strips quote marks EVERYWHERE, not just at boundaries (boundary-only produced
~960 false flags in 1,562 on the first essay batch). Two real reasons quote marks appear
off-boundary: (1) the model puts a comma/period inside a closing quote by convention even
when the source's next character differs; (2) nested/scare quotes — inside its own outer
double-quoted excerpt the model renders a nested quoted term with single quotes. Stripping is
safe because it is applied identically to candidate and source: it discards formatting,
never content — the words still have to match. A " / " with spaces on both sides is how the
model writes a real line break when quoting a poem or lyric inside a single-line field; a
bare "/" (he/she, and/or) is left alone.

Spans shorter than MIN_CHECKABLE_LEN after normalization are skipped: a lone reused name
isn't the kind of factual claim this check exists to catch, and short phrases occasionally
collide with unrelated source text by coincidence.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import re

ALL_QUOTES_RE = re.compile(r'\\?["\'‘’“”]')  # an escaped \" (the model's inch-mark spelling) counts as one quote mark
TRAILING_PUNCT_RE = re.compile(r"[\s,.;:!?]+$")
LEADING_PUNCT_RE = re.compile(r"^[\s,.;:!?]+")
WHITESPACE_RE = re.compile(r"\s+")
QUOTED_SPAN_RE = re.compile(r'"([^"]*)"')
ELLIPSIS_RE = re.compile(r"\.\.\.|…")
SLASH_LINEBREAK_RE = re.compile(r"\s+/\s+")

MIN_CHECKABLE_LEN = 8


def normalize_for_match(text):
    text = SLASH_LINEBREAK_RE.sub(" ", text)
    text = ALL_QUOTES_RE.sub("", text)
    text = LEADING_PUNCT_RE.sub("", text)
    text = TRAILING_PUNCT_RE.sub("", text)
    return WHITESPACE_RE.sub(" ", text).strip()


def quoted_segments(text):
    """Every double-quoted span in `text`, each further split on internal ellipses,
    trimmed, and filtered to segments actually worth checking."""
    spans = QUOTED_SPAN_RE.findall(text)
    segments = []
    for span in spans:
        segments.extend(s.strip() for s in ELLIPSIS_RE.split(span) if s.strip())
    return [s for s in segments if len(normalize_for_match(s)) >= MIN_CHECKABLE_LEN]


MAX_SPAN_QUOTES = 4  # a span may stretch over up to this many `"` marks to absorb inch marks inside it


def _segments(span):
    """The checkable segments of one quoted span (split on ellipses, trimmed, short ones dropped)."""
    segs = [s.strip() for s in ELLIPSIS_RE.split(span) if s.strip()]
    return [s for s in segs if len(normalize_for_match(s)) >= MIN_CHECKABLE_LEN]


def verify_quotes(text, source_text, field="detailed_description"):
    """Problems for any quoted segment in `text` that isn't a verbatim (whitespace/quote-mark
    normalized, case-insensitive) substring of `source_text`.

    Spans are paired left to right from the double quotes in `text`. The one known way that goes
    wrong: quoted source material containing an inch mark (`32" waist`, or the model's escaped
    `32\\" waist`) puts a bare `"` inside a span, which flips every later pairing, and the checker
    then tests the model's own prose as if it were a quote. So when (and only when) the plain
    pairing finds problems, a span may also stretch across inner `"` marks that directly follow a
    digit or a backslash; among those pairings the fewest unmatched segments win, then the most
    verified text, then the plain one. Stretching is deliberately NOT allowed across ordinary
    quote marks: a longer span that matches the source by coincidence (the model's prose often
    repeats source phrasing) would hide a real misquote."""
    norm_source = normalize_for_match(source_text).lower()
    marks = [m.start() for m in re.finditer('"', text)]
    n = len(marks)

    def segs(i, j):
        return _segments(text[marks[i] + 1:marks[j]])

    def failing(i, j):
        return [s for s in segs(i, j) if normalize_for_match(s).lower() not in norm_source]

    def message(seg):
        return f"{field} quote not found verbatim in source: {seg!r}"

    plain = []
    for i in range(0, n - 1, 2):
        plain.extend(message(s) for s in failing(i, i + 1))
    if not plain:
        return plain

    def bare(k):  # an inch mark / escaped quote, not a real opening or closing mark
        return marks[k] > 0 and (text[marks[k] - 1].isdigit() or text[marks[k] - 1] == "\\")

    # cost[i] = (unmatched segments, -verified characters) for the best pairing of marks i..end
    cost = [(0, 0)] * (n + 2)
    choice = [None] * (n + 2)
    for i in range(n - 2, -1, -1):
        options = []
        for j in range(i + 1, min(i + 1 + MAX_SPAN_QUOTES, n)):
            if j > i + 1 and not bare(j - 1):
                break
            bad = len(failing(i, j))
            verified = 0 if bad else sum(len(normalize_for_match(s)) for s in segs(i, j))
            options.append(((bad + cost[j + 1][0], cost[j + 1][1] - verified), j))
        cost[i], choice[i] = min(options)   # ties go to the smaller j, i.e. the plain pairing
    problems = []
    i = 0
    while i + 1 < n:
        j = choice[i]
        problems.extend(message(s) for s in failing(i, j))
        i = j + 1
    return problems if len(problems) <= len(plain) else plain


def quote_postcheck(field="detailed_description"):
    """Build a PassSpec.postcheck that verifies `field` against the pass's source texts
    (`sources` maps custom_id -> the text the model saw). A missing source is itself a
    problem, never a silent pass."""
    def check(custom_id, record, sources):
        source_text = sources.get(custom_id, "")
        if source_text:
            return verify_quotes(record[field], source_text, field)
        return [f"source text not found for {field} quote verification"]
    return check

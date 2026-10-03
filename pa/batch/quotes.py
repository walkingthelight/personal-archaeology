"""Anti-fabrication quote check: every quoted span in a model-written field must appear
verbatim in the source text the model was shown.

The project's core rule is that a claim needs a literal, checkable quote, and that
"checking a quote exists" means mechanically matching it against the real source (see
Personal Archaeology Guidelines: "Every claim traces to something real"). This is that
checker, shared by every drafting pass. A mismatch is *flagged*, not dropped — the rest of
the entry may still be sound, and a person should look.

Method: take every double-quoted span in the field, split each on internal ellipses (the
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

ALL_QUOTES_RE = re.compile(r'["\'‘’“”]')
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


def verify_quotes(text, source_text, field="detailed_description"):
    """Problems for any quoted segment in `text` that isn't a verbatim (whitespace/quote-mark
    normalized, case-insensitive) substring of `source_text`."""
    problems = []
    norm_source = normalize_for_match(source_text).lower()
    for seg in quoted_segments(text):
        norm_seg = normalize_for_match(seg).lower()
        if norm_seg not in norm_source:
            problems.append(f"{field} quote not found verbatim in source: {seg!r}")
    return problems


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

"""Helpers for the motif review reports (Addendum 5): keywords from a motif name, ordering of carrying
cards by Idea Date with the earliest marked, and the text screens for the merged diagnosis motif.
Keyword matching on card text is a screen for Desktop to read, not a judgment about any card.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import re

STOPWORDS = {"the", "and", "of", "not", "vs", "with"}
EXTRA_KEYWORDS = {"four-33-as-active-engagement": ["4'33", "4′33", "4’33", "4:33", "433"]}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
SUMMARY_CHARS = 400

SCREENS = {
    "ADHD": re.compile(r"ADHD", re.I),
    "diagnos": re.compile(r"diagnos", re.I),
    "medication": re.compile(r"medication|adderall|vyvanse|ritalin|stimulant", re.I),
}


def keywords(motif):
    """Words of 4+ letters from the motif name (stopwords dropped), plus the extra spellings some
    names need (`four-33` also tries 4'33, 4:33 and 433). Numerals are dropped otherwise."""
    words = [w for w in motif.split("-") if len(w) >= 4 and w.isalpha() and w not in STOPWORDS]
    out = []
    for w in words + EXTRA_KEYWORDS.get(motif, []):
        if w not in out:
            out.append(w)
    return out


def title_matches(title, kws):
    t = title.lower()
    return [k for k in kws if k.lower() in t]


def idea_date_key(value):
    """Sort key: real dates ascending, unknown/missing last."""
    if value and DATE_RE.match(value):
        return (0, value[:10])
    return (1, "")


def order_cards(cards):
    """cards: dicts with `idea_date`, `title`, `path`. -> (ordered list, earliest paths, tie flag).
    The earliest is by Idea Date; several cards sharing the earliest date are all marked and `tie` is True."""
    ordered = sorted(cards, key=lambda c: (idea_date_key(c.get("idea_date")), c["path"]))
    if not ordered or idea_date_key(ordered[0].get("idea_date"))[0] == 1:
        return ordered, [], False
    first = idea_date_key(ordered[0]["idea_date"])
    earliest = [c["path"] for c in ordered if idea_date_key(c.get("idea_date")) == first]
    return ordered, earliest, len(earliest) > 1


def screen_flags(text):
    """{screen name: bool} for Title + Summary + Detailed Description text."""
    return {name: bool(rx.search(text)) for name, rx in SCREENS.items()}


def screen_group(flags):
    """0 = fails both the ADHD and diagnos checks (likely non-ADHD), 1 = fails one, 2 = passes both."""
    return 2 - (not flags["ADHD"]) - (not flags["diagnos"])


# ---- eponymous-card matching (Addendum 7 section 4) ---------------------------------------------------

TITLE_STOPWORDS = {"the", "a", "an", "of", "on", "in", "and", "or", "to", "for", "is", "not", "vs", "with"}
_PAREN_TAIL = re.compile(r"\s*\([^()]*\)\s*$")
DRIFT_STOP = {"writer", "their", "which", "where", "other", "about", "while", "these", "there", "would", "could", "being",
              "between", "through", "something", "things", "often", "ather", "rather", "whether", "itself", "themselves"}


def title_tokens(title, drop_parenthetical=True):
    """Lowercase, drop a trailing `(On ...)`, drop punctuation, split on spaces and hyphens, drop stopwords."""
    t = _PAREN_TAIL.sub("", title) if drop_parenthetical else title
    t = re.sub(r"[^\w\s-]", " ", t.lower().replace("’", "'").replace("'", ""))
    return [w for w in re.split(r"[\s_-]+", t) if w and w not in TITLE_STOPWORDS]


def match_type(motif_tokens, title_toks):
    """'exact' (equal sequences), 'contained' (motif tokens a contiguous run of the title's), 'close' (Jaccard of
    the token sets >= 0.8), or None."""
    if not motif_tokens or not title_toks:
        return None
    if motif_tokens == title_toks:
        return "exact"
    n = len(motif_tokens)
    if any(title_toks[i:i + n] == motif_tokens for i in range(len(title_toks) - n + 1)):
        return "contained"
    a, b = set(motif_tokens), set(title_toks)
    return "close" if len(a & b) / len(a | b) >= 0.8 else None


def content_words(text):
    """Word stems (first 5 letters) of the words of 5+ letters that are not generic."""
    return {w[:5] for w in re.findall(r"[a-z]{5,}", (text or "").lower()) if w not in DRIFT_STOP}


def shares_content_word(definition, summary):
    return bool(content_words(definition) & content_words(summary))

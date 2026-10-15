"""Quote-required Shape B resonance (Part 9, Addendum 3): parsing of the v3 prompt's output and mechanical verification of
the two quotations against the Detailed Descriptions that were sent. Pure functions; nothing here calls the API.

A confirm carries `quote_a` (from the first card shown) and `quote_b` (from the second), each a verbatim passage of 8 to 50
words from that card's Detailed Description. Only `verified` confirms count; every other classification is kept in a
separate list so the failure rate and reasons stay visible. `verified` shows the quotes are real and in the right cards, not
that they support the stated mechanism (Desktop reads each pair before any write-back).

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import difflib
import re
import unicodedata

QUOTE_MIN_WORDS, QUOTE_MAX_WORDS = 8, 50
REJECT_REASONS = ("no-shared-mechanism", "no-quotable-passage")
CLASSES = ("verified", "quote-unverified", "quotes-swapped", "invalid-length", "identical-quotes")

VERDICT_RE = re.compile(r"^\s*verdict:\s*(confirm|reject)\b", re.I | re.M)
MECHANISM_RE = re.compile(r"^\s*shared_mechanism:\s*(.+)$", re.M)
QUOTE_A_RE = re.compile(r"^\s*quote_a:\s*(.+)$", re.M)
QUOTE_B_RE = re.compile(r"^\s*quote_b:\s*(.+)$", re.M)
REASON_RE = re.compile(r"^\s*reject_reason:\s*(.+)$", re.M)
CONFIDENCE_RE = re.compile(r"^\s*confidence:\s*(high|medium|low)\b", re.I | re.M)

_QUOTES = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'", "\u201c": '"', "\u201d": '"',
           "\u201e": '"', "\u201f": '"', "\u2033": '"'}
_DASHES = {"\u2013": "-", "\u2014": "-", "\u2012": "-", "\u2015": "-", "\u2212": "-"}
_SURROUND = "\"'`"


def strip_markdown(s):
    """Remove emphasis markers, link brackets/URLs (keeping the link text) and leading list / blockquote markers."""
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"^[ \t]*(?:>+|[-*+]|\d+\.)[ \t]+", "", s, flags=re.M)
    s = re.sub(r"[*_]+", "", s)
    return s


def normalize(s, markdown=True):
    """NFKC; straight and curly quotes unified; en/em dashes to a hyphen; whitespace runs collapsed; case-folded."""
    s = unicodedata.normalize("NFKC", s)
    s = "".join(_QUOTES.get(c, _DASHES.get(c, c)) for c in s)
    if markdown:
        s = strip_markdown(s)
    return re.sub(r"\s+", " ", s).strip().casefold()


def normalize_quote(q, markdown=True):
    n = normalize(q, markdown)
    return n.strip(_SURROUND + " ")


def word_count(q):
    return len(q.split())


def contains(text, quote, markdown=True):
    return normalize_quote(quote, markdown) in normalize(text, markdown) if quote else False


def closest_passage(text, quote, markdown=True):
    """Best-matching passage of `text` for `quote` by character-level similarity (diagnosis only). -> (passage, ratio)."""
    t, q = normalize(text, markdown), normalize_quote(quote, markdown)
    if not t or not q:
        return "", 0.0
    best, best_i = 0.0, 0
    step = max(1, len(q) // 4)
    for i in range(0, max(1, len(t) - len(q) + 1), step):
        r = difflib.SequenceMatcher(None, q, t[i:i + len(q)]).quick_ratio()
        if r > best:
            best, best_i = r, i
    lo = max(0, best_i - len(q) // 4)
    window = t[lo:best_i + len(q) + len(q) // 4]
    return window, round(difflib.SequenceMatcher(None, q, window[: len(q) + len(q) // 2]).ratio(), 3)


def parse_v3_first_block(text):
    """DIAGNOSTIC (the reading used until Addendum 11): fields of one v3 response read from the FIRST `verdict:` line.
    -> dict(verdict, shared_mechanism, quote_a, quote_b, reject_reason, confidence, problems).
    A reject with a missing or unrecognized reason is still a valid reject (`unspecified`); a confirm missing its mechanism
    or either quote is a problem (goes to the retry list); nothing defaults to reject."""
    v = VERDICT_RE.search(text)
    out = {"verdict": None, "shared_mechanism": None, "quote_a": None, "quote_b": None, "reject_reason": None,
           "confidence": None, "problems": []}
    if not v:
        out["problems"].append("no parseable verdict found -- likely truncated or malformed")
        return out
    out["verdict"] = v.group(1).lower()
    for key, rx in (("shared_mechanism", MECHANISM_RE), ("quote_a", QUOTE_A_RE), ("quote_b", QUOTE_B_RE)):
        m = rx.search(text)
        out[key] = m.group(1).strip() if m else None
    c = CONFIDENCE_RE.search(text)
    out["confidence"] = c.group(1).lower() if c else None
    if out["verdict"] == "confirm":
        for key in ("shared_mechanism", "quote_a", "quote_b"):
            if not out[key]:
                out["problems"].append(f"verdict=confirm but {key} missing")
    else:
        m = REASON_RE.search(text)
        reason = m.group(1).strip().lower() if m else None
        out["reject_reason"] = reason if reason in REJECT_REASONS else "unspecified"
        out["quote_a"] = out["quote_b"] = out["shared_mechanism"] = None
    return out


def split_verdict_blocks(text):
    """Each block starts at a line beginning with `verdict:` and runs to the next such line or the end. -> list of str
    (empty when the response has no `verdict:` line, e.g. a bare `reject` first line)."""
    starts = [m.start() for m in VERDICT_RE.finditer(text)]
    return [text[a:b] for a, b in zip(starts, starts[1:] + [len(text)])]


def parse_v3(text):
    """Production reading (Addendum 11, K1): the LAST complete verdict block counts. If the last block is incomplete the
    response goes to retry (problems set); an earlier block is never used as a fallback. A response with more than one
    verdict block is flagged: `multi_verdict` True, `first_verdict` and `last_verdict`, `block_count`, and `earlier_text`
    (everything before the last block) for Desktop's review. Free text between blocks is ignored. A response with no
    `verdict:` line (including a bare `reject` first line) is a problem, as before; nothing defaults to reject.
    -> same dict as parse_v3_first_block plus those fields."""
    blocks = split_verdict_blocks(text)
    if not blocks:
        out = parse_v3_first_block(text)
        out.update(multi_verdict=False, first_verdict=None, last_verdict=None, block_count=0, earlier_text=None)
        return out
    # one block: read the whole response, so a field written before the `verdict:` line still counts (as it always did);
    # several blocks: the last block alone, and an earlier block is never used as a fallback
    out = parse_v3_first_block(text if len(blocks) == 1 else blocks[-1])
    firsts = [VERDICT_RE.search(b).group(1).lower() for b in blocks]
    out.update(multi_verdict=len(blocks) > 1, first_verdict=firsts[0], last_verdict=firsts[-1], block_count=len(blocks),
               earlier_text=text[:text.rindex(blocks[-1])].strip() if len(blocks) > 1 else None)
    return out


def parse_v3_multi_fields(text):
    """The multi-verdict fields alone (used so the first-block diagnostic reading can still report them)."""
    out = parse_v3(text)
    return {k: out[k] for k in ("multi_verdict", "first_verdict", "last_verdict", "block_count", "earlier_text")}


def classify(quote_a, quote_b, text_a, text_b):
    """Classify one confirm against the Detailed Descriptions sent for card A and card B. -> dict with `classification`
    (one of CLASSES) and diagnostics. Quote checks use markdown stripping; for `quote-unverified` the result also records,
    per quote, whether it would have verified without the stripping and the closest-matching passage."""
    na, nb = normalize_quote(quote_a), normalize_quote(quote_b)
    wa, wb = word_count(na), word_count(nb)
    res = {"words": [wa, wb]}
    if na == nb:
        return {**res, "classification": "identical-quotes"}
    in_aa, in_bb = contains(text_a, quote_a), contains(text_b, quote_b)
    if not (in_aa and in_bb):
        in_ab, in_ba = contains(text_b, quote_a), contains(text_a, quote_b)
        if (not in_aa and in_ab) or (not in_bb and in_ba):
            return {**res, "classification": "quotes-swapped", "swapped": {"quote_a_in_card_b": in_ab, "quote_b_in_card_a": in_ba}}
        detail = {}
        for side, q, t, ok in (("a", quote_a, text_a, in_aa), ("b", quote_b, text_b, in_bb)):
            if not ok:
                passage, ratio = closest_passage(t, q)
                detail[side] = {"found_without_stripping": contains(t, q, markdown=False), "closest_passage": passage[:300],
                                "similarity": ratio}
        return {**res, "classification": "quote-unverified", "failed": detail}
    if not (QUOTE_MIN_WORDS <= wa <= QUOTE_MAX_WORDS and QUOTE_MIN_WORDS <= wb <= QUOTE_MAX_WORDS):
        return {**res, "classification": "invalid-length"}
    return {**res, "classification": "verified"}


def length_bucket(n_chars):
    return "under 400" if n_chars < 400 else "400-800" if n_chars < 800 else "800+"


def audit(parsed, shorter_detail_len):
    """Reject audit (Addendum 3, 6b). `parsed`: {custom_id: record with verdict, reject_reason, similarity_band, classification}.
    `shorter_detail_len`: {custom_id: character length of the shorter card's Detailed Description}.
    -> dict: classification counts, reject reasons overall / per band / per length bucket."""
    out = {"classifications": {}, "reject_reasons": {}, "by_band": {}, "by_length": {}}
    for cid, r in parsed.items():
        if r.get("problems"):
            continue
        if r["verdict"] == "confirm":
            out["classifications"][r["classification"]] = out["classifications"].get(r["classification"], 0) + 1
        else:
            reason = r.get("reject_reason") or "unspecified"
            out["reject_reasons"][reason] = out["reject_reasons"].get(reason, 0) + 1
            b = out["by_band"].setdefault(r.get("similarity_band"), {})
            b[reason] = b.get(reason, 0) + 1
            lb = out["by_length"].setdefault(length_bucket(shorter_detail_len.get(cid, 0)), {})
            lb[reason] = lb.get(reason, 0) + 1
    return out

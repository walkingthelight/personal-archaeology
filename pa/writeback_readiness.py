"""Write-back readiness (Carlos, 2026-10-14: write back what is ready; do not wait for everything). Tiers each write-back-eligible resonance confirm by how far the
pending LiveJournal handle correction can affect it. A resonance note is appended as an Open Question item 6+ and carries the mechanism sentence; the handle
correction rewrites sentences in the Summary, Description and items 1-5. They are separate text, so a pair is only at risk when its mechanism or quotes lean on a
sentence the correction will rewrite. Pure functions; the caller supplies the handle-sentence lookup.

  held                  Desktop's hold list (hold_from_write_back), a likely-duplicate pair, or any pair with an open `pair` hold
  ready                 neither card names a handle: nothing pending can touch it
  handle-card-clean     a card names a handle, but neither quote nor the mechanism contains handle words (paladincub*, cubtop, narrator, commenter, poster, the handle)
                        and neither quote sits inside a sentence that names a handle: the note does not depend on text the correction will change (needs a decision)
  blocked               the mechanism or a quote contains handle words, or a quote sits inside a handle sentence: wait for the corrected cards

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import re

FLAG_RE = re.compile(r"paladincub|cubtop|narrator|commenter|poster|the handle", re.I)
TIERS = ("ready", "handle-card-clean", "blocked", "held")


def _norm(s):
    return " ".join(re.sub(r"[^\w\s]", " ", (s or "").lower()).split())


def classify(rec, members, handle_paths, handle_sentences_of, held_reason=None):
    """rec: the parsed confirm (quote_a, quote_b, shared_mechanism); members: [path_a, path_b]; handle_paths: set of card paths naming a handle;
    handle_sentences_of(path) -> list of the card's sentences that name a handle. -> (tier, reason)."""
    if held_reason:
        return "held", held_reason
    a, b = members
    if a not in handle_paths and b not in handle_paths:
        return "ready", "neither card names a handle"
    for field in ("shared_mechanism", "quote_a", "quote_b"):
        m = FLAG_RE.search(rec.get(field) or "")
        if m:
            return "blocked", f"{field} contains '{m.group(0)}'"
    for quote, path in ((rec.get("quote_a"), a), (rec.get("quote_b"), b)):
        if path in handle_paths and _norm(quote):
            for s in handle_sentences_of(path):
                if _norm(quote) in _norm(s) or _norm(s) in _norm(quote):
                    return "blocked", "a quote sits inside a sentence that names a handle"
    return "handle-card-clean", "a card names a handle, but the mechanism and both quotes do not depend on handle text"

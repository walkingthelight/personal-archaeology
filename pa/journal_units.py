"""Journaling Extraction Requirement 3: clean text, sentence units, paragraph units and a content hash, all with offsets back to the raw text.

Pure functions, no I/O and no API calls. `extract(raw_text, id_prefix=..., filename=...)` returns the cleaned text, its offset map, sentence units, paragraph units and
the per-entry totals for one entry; callers add the source-uid and write the JSONL sidecars (see `py scripts/vlog_extraction_pilot.py`).

  * Cleaning applies a list of edits, each a raw span replaced by a (possibly empty) string, and keeps a per-character offset map `cspan[i] = (raw_start, raw_end)`
    so any cleaned span maps back to an exact raw span. Edits today: delete `[lyrics abridged ...]` and `[inaudible: ...]` markers; replace Whisper's `<unk>` with `&`
    (Carlos 2026-10-14). For most files cleaned text equals raw text.
  * Paragraphs come from blank-line breaks. A single newline inside a paragraph is a unit boundary (sung-lyric blocks are written one line per line).
  * Sentences are split with a stdlib regex (no NLTK/spaCy/pysbd installed): a terminator run (. ! ? ...) followed by whitespace and a capital, digit or opening
    quote/bracket, except after known abbreviations (Mr., Dr., vs., single-letter initials, dotted acronyms). Fragments count as units.
  * A source paragraph break that falls mid-sentence (the unit before it ends with Mr./Mrs./Dr./St. etc., or ends with `?` and the next starts lowercase) is moved, in the
    sidecar only, to the end of that sentence: the two pieces become one unit (its text contains the break) and the earlier paragraph absorbs it, so paragraph units always
    align with sentence units. Each moved boundary is recorded (`moved_boundaries` on the entry, `boundary_moved` on the paragraph).
  * `paragraph_basis`: `source` uses the (aligned) source breaks; `derived_4s` (at least half of >= 2 source paragraphs are a single sentence) groups consecutive
    sentence units in fours. Grouping is written to the sidecar only.
  * Ids are offset-based with a kind marker, `<id_prefix>:<kind>:<raw_start>-<raw_end>` (kind `u` unit, `p` paragraph; id_prefix is the entry's source-uid; the segment-id
    convention), so a one-unit paragraph cannot collide with its unit. Every record carries `segmenter_version`; a changed boundary is a new id.
  * Each unit has `text` (exact cleaned substring) and `display_text` (whitespace collapsed; differs only for units that span a moved paragraph break).
  * Eligibility is a flag, never a deletion: a unit is eligible when it passes the exact-substring check, has at least `MIN_WORDS` words and is not a later repeat of
    the same normalized text in the entry. Length above `MAX_WORDS` is recorded (`too_long`) but does not affect eligibility.
  * Entry flag `lyrics_possible`, with `lyrics_possible_basis` listing every signal that fired: `marker` (a `[lyrics abridged` marker), `all_caps_block` (3 consecutive all-caps
    units of >= 6 letters), `filename` (sing/song/musical-style word; the weakest signal). Entry flag `thin`: fewer than 3 eligible units. Units stay ordinary.
  * Moved boundaries record their trigger (`abbreviation` or `lowercase_after_question`) on the entry, the merged unit (`moved_boundary_triggers`) and the paragraph
    (`boundary_moved:<trigger>` flags).

Status: active

Project: Personal Archaeology — Extraction (Journaling, Requirement 3)
Needs: stdlib only
"""
import hashlib
import re
from collections import Counter

SEGMENTER_VERSION = "regex-3"
GROUP_SIZE = 4                 # sentences per derived paragraph (starting rule, Carlos 2026-10-14)
DERIVE_THRESHOLD = 0.5         # share of source paragraphs that are one sentence
MIN_WORDS, MAX_WORDS = 3, 120  # floor makes a unit ineligible; the cap is informational
THIN_BELOW = 3                 # entries with fewer eligible units than this are flagged `thin`
CAPS_RUN = 3                   # consecutive all-caps units that count as a lyric block
CAPS_MIN_LETTERS = 6           # letters a unit needs to count as all-caps text (not "OK" or "COVID")

# (kind, pattern, replacement)
EDIT_PATTERNS = (
    ("lyrics_abridged_marker", re.compile(r"\[lyrics abridged[^\]\n]*\]"), ""),
    ("inaudible_marker", re.compile(r"\[inaudible[^\]\n]*\]"), ""),
    ("unk_to_ampersand", re.compile(re.escape("<unk>")), "&"),
)
UNK = "<unk>"
BRACKET_RE = re.compile(r"\[[^\]\n]{1,80}\]")
LYRICS_NAME_RE = re.compile(r"\b(sing|singing|song|songs|musical|music|lyrics?|karaoke)\b", re.I)

_ABBREV = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "mt", "capt", "sgt"}
_STARTERS = {"and", "but", "so", "then", "i", "the", "it", "that", "um", "uh", "oh", "yeah", "well", "now", "we", "you", "they", "he", "she", "there", "this",
             "what", "why", "how", "because", "if", "or", "yes", "no", "okay", "tell", "maybe", "like", "just", "anyway"}   # a capital letter before these ends a sentence ("an A. And ...")
_TERM_RE = re.compile(r"(?:\.{2,}|…|[.!?]+)[\"'”’)\]]*")
_NEXT_OK_RE = re.compile(r"[\"'“‘(\[]*[A-Z0-9]")
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
_PARA_SEP_RE = re.compile(r"\n(?:[ \t]*\n)+")
_ENDS_ABBREV_RE = re.compile(r"\b(%s)\.$" % "|".join(sorted(_ABBREV)), re.I)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ cleaning
def clean(raw):
    """-> (cleaned, cspan, edits). cspan[i] = (raw_start, raw_end) of the raw span that produced cleaned[i] (a replacement's characters all map to its whole raw span).
    edits = [{kind, raw_start, raw_end, text, replacement}] in raw order."""
    spans = []
    for kind, rx, repl in EDIT_PATTERNS:
        for m in rx.finditer(raw):
            s, e = m.start(), m.end()
            if not repl:
                if (s == 0 or raw[s - 1] == "\n") and (e == len(raw) or raw[e] == "\n"):
                    while e < len(raw) and raw[e] in " \t\n":
                        e += 1                      # the marker was a paragraph of its own: take its separator too
                elif s > 0 and raw[s - 1] in " \t":
                    while e < len(raw) and raw[e] in " \t":
                        e += 1                      # inline: close the gap on one side only
                else:
                    while s > 0 and raw[s - 1] in " \t":
                        s -= 1
            spans.append((s, e, kind, m.group(0), repl))
    spans.sort()
    edits, last = [], 0
    for s, e, kind, text, repl in spans:
        if s < last:
            continue
        edits.append((s, e, kind, text, repl))
        last = e
    out, cspan, pos = [], [], 0
    for s, e, _k, _t, repl in edits:
        out.append(raw[pos:s])
        cspan.extend((i, i + 1) for i in range(pos, s))
        out.append(repl)
        cspan.extend((s, e) for _ in repl)
        pos = e
    out.append(raw[pos:])
    cspan.extend((i, i + 1) for i in range(pos, len(raw)))
    return "".join(out), cspan, [{"kind": k, "raw_start": s, "raw_end": e, "text": t, "replacement": r} for s, e, k, t, r in edits]


def raw_span(cspan, start, end):
    """Cleaned [start, end) -> raw (start, end): from the first character's raw start to the last character's raw end."""
    return cspan[start][0], cspan[end - 1][1]


# ------------------------------------------------------------------ paragraphs and sentences
def split_paragraphs(text):
    """Blank-line-separated paragraphs -> [(start, end)] with surrounding whitespace excluded; empty ones dropped."""
    bounds, pos = [], 0
    for m in _PARA_SEP_RE.finditer(text):
        bounds.append((pos, m.start()))
        pos = m.end()
    bounds.append((pos, len(text)))
    return [b for b in (_trim(text, s, e) for s, e in bounds) if b]


def _trim(text, s, e):
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return (s, e) if e > s else None


def _is_boundary(line, term_start, term_end):
    """True when the terminator run line[term_start:term_end] ends a sentence."""
    rest = line[term_end:]
    if rest and not rest[0].isspace():
        return False                       # "3.5", "U.S.A", `."` handled by the closer group in _TERM_RE
    if not rest.strip():
        return False                       # end of line: the line itself ends the unit
    if not _NEXT_OK_RE.match(rest.lstrip()):
        return False                       # lowercase continuation: "Why? because ..."
    term = line[term_start:term_end]
    if term.startswith(".") and not term.startswith(".."):
        m = re.search(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z.]*)$", line[:term_start])
        nxt = re.match(r"\W*(\w+)", rest.lstrip())
        nxt_word = nxt.group(1).casefold() if nxt else ""
        word = m.group(1) if m else ""
        low = word.lower()
        if low in _ABBREV:
            return False
        if len(word) == 1 and word.isupper() and word != "I" and nxt_word not in _STARTERS:
            return False                   # initial: "J. Smith" (but "an A. And then" ends a sentence)
        if low in ("a.m", "p.m") and nxt_word.isdigit():
            return False                   # "10 a.m. 2022"
        if "." in word and low not in ("a.m", "p.m"):
            return False                   # dotted acronym: U.S. , e.g. , i.e.
        if low in ("e.g", "i.e", "cf", "etc") and rest.lstrip()[:1].islower():
            return False
    return True


def split_sentences(text, start, end):
    """Sentence-like units inside text[start:end] (one paragraph) -> [(start, end)] in text coordinates, trimmed. A newline is always a boundary."""
    units, line_start = [], start
    while line_start <= end:
        nl = text.find("\n", line_start, end)
        line_end = end if nl == -1 else nl
        line = text[line_start:line_end]
        cut = 0
        for m in _TERM_RE.finditer(line):
            if _is_boundary(line, m.start(), m.end()):
                t = _trim(text, line_start + cut, line_start + m.end())
                if t:
                    units.append(t)
                cut = m.end()
        t = _trim(text, line_start + cut, line_end)
        if t:
            units.append(t)
        if nl == -1:
            break
        line_start = nl + 1
    return units


# ------------------------------------------------------------------ the entry
def _norm(s):
    return " ".join(re.sub(r"[^\w\s]", "", s.casefold()).split())


def _is_caps(text):
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= CAPS_MIN_LETTERS and text == text.upper()


def _has_caps_block(unit_texts, run=CAPS_RUN):
    n = 0
    for t in unit_texts:
        n = n + 1 if _is_caps(t) else 0
        if n >= run:
            return True
    return False


def _breaks_midsentence(prev_text, cur_text):
    """Does a paragraph break between these two units fall inside one sentence? -> reason or None."""
    if _ENDS_ABBREV_RE.search(prev_text) and not prev_text.endswith(".."):
        return "abbreviation"
    if prev_text.endswith("?") and cur_text[0].islower():
        return "lowercase_after_question"
    return None


def extract(raw, id_prefix=None, filename="", min_words=MIN_WORDS, max_words=MAX_WORDS, group_size=GROUP_SIZE, derive_threshold=DERIVE_THRESHOLD):
    """Full Requirement 3 pass over one entry's raw text.

    -> dict(cleaned, cspan, edits, content_hash, id_prefix, units, paragraphs, totals). Records carry no source_uid field (the caller adds it); ids are built from
    `id_prefix` (default `h<first 12 hex of the cleaned hash>`; pass the source-uid).
    """
    cleaned, cspan, edits = clean(raw)
    chash = sha256_text(cleaned)
    prefix = id_prefix or f"h{chash[:12]}"

    raw_paras = split_paragraphs(cleaned)
    flat = []                                       # (start, end, source paragraph index)
    for pi, (ps, pe) in enumerate(raw_paras):
        for s, e in split_sentences(cleaned, ps, pe):
            flat.append((s, e, pi))

    # move mid-sentence paragraph breaks to the end of the sentence: merge the pieces into one unit homed in the earlier paragraph
    items, moved = [], []                           # item = [start, end, home paragraph, last paragraph]
    for s, e, pi in flat:
        if items and items[-1][3] != pi:
            reason = _breaks_midsentence(cleaned[items[-1][0]:items[-1][1]], cleaned[s:e])
            if reason:
                prev_end = items[-1][1]
                items[-1][1], items[-1][3], items[-1][4] = e, pi, items[-1][4] + [reason]
                moved.append({"reason": reason, "original_boundary_raw_end": cspan[prev_end - 1][1], "moved_to_raw_end": cspan[e - 1][1]})
                continue
        items.append([s, e, pi, pi, []])
    homes = sorted({it[2] for it in items})
    compact = {h: i for i, h in enumerate(homes)}   # paragraph numbering after the moves
    per_para = Counter(compact[it[2]] for it in items)
    n_paras = len(homes)

    singles = sum(1 for n in per_para.values() if n == 1)
    single_frac = singles / n_paras if n_paras else 0.0
    flags = []
    if len(raw_paras) == 1:
        flags.append("no_paragraph_breaks")
    derived = n_paras >= 2 and single_frac >= derive_threshold
    if derived:
        flags.append("derived_4s")
        if single_frac == 1.0:
            flags.append("sentence_per_line")
    if moved:
        flags.append("paragraph_boundary_moved")
    if any(e["kind"] == "unk_to_ampersand" for e in edits):
        flags.append("unk_replaced")
    if any(e["kind"] in ("lyrics_abridged_marker", "inaudible_marker") for e in edits):
        flags.append("artifact_removed")
    if BRACKET_RE.search(cleaned):
        flags.append("bracketed_annotation")
    if any("\n" in cleaned[s:e] for s, e in raw_paras):
        flags.append("line_breaks_in_paragraph")

    # unit records with eligibility flags
    seen, unit_recs = {}, []
    for i, (s, e, home, _last, triggers) in enumerate(items):
        text = cleaned[s:e]
        words = len(_WORD_RE.findall(text))
        rs, re_ = raw_span(cspan, s, e)
        uid_ = f"{prefix}:u:{rs}-{re_}"
        key = _norm(text)
        dup_of = seen.get(key) if key else None
        if key and dup_of is None:
            seen[key] = uid_
        too_short = words < min_words
        rec = {
            "id": uid_, "index": i, "source_paragraph_index": compact[home], "text": text, "display_text": " ".join(text.split()),
            "start": s, "end": e, "raw_start": rs, "raw_end": re_, "words": words, "segmenter_version": SEGMENTER_VERSION,
            "filters": {"exact_substring": cleaned[s:e] == text, "raw_exact": raw[rs:re_] == text,
                        "too_short": too_short, "too_long": words > max_words, "duplicate_of": dup_of},
        }
        if triggers:
            rec["moved_boundary_triggers"] = triggers
        rec["eligible"] = bool(rec["filters"]["exact_substring"] and not too_short and dup_of is None)
        unit_recs.append(rec)

    # entry-level lyric signals and thinness (flags only; units stay ordinary)
    basis = []
    if any(e["kind"] == "lyrics_abridged_marker" for e in edits):
        basis.append("marker")
    if _has_caps_block([u["text"] for u in unit_recs]):
        basis.append("all_caps_block")
    if LYRICS_NAME_RE.search(filename or ""):
        basis.append("filename")
    if basis:
        flags.append("lyrics_possible")
    if sum(u["eligible"] for u in unit_recs) < THIN_BELOW:
        flags.append("thin")

    # paragraph records
    para_recs = []
    moved_homes = {it[2]: it[4] for it in items if it[4]}
    if derived:
        for pi, a in enumerate(range(0, len(unit_recs), group_size)):
            grp = unit_recs[a:a + group_size]
            s, e = grp[0]["start"], grp[-1]["end"]
            rs, re_ = raw_span(cspan, s, e)
            for u in grp:
                u["paragraph_index"] = pi
            para_recs.append({"id": f"{prefix}:p:{rs}-{re_}", "index": pi, "basis": "derived_4s", "start": s, "end": e, "raw_start": rs, "raw_end": re_,
                              "unit_range": [grp[0]["index"], grp[-1]["index"]], "unit_count": len(grp),
                              "source_paragraph_range": [grp[0]["source_paragraph_index"], grp[-1]["source_paragraph_index"]],
                              "flags": [], "segmenter_version": SEGMENTER_VERSION})
    else:
        first = 0
        for pi, h in enumerate(homes):
            n = per_para[pi]
            grp = unit_recs[first:first + n]
            s, e = grp[0]["start"], grp[-1]["end"]
            rs, re_ = raw_span(cspan, s, e)
            for u in grp:
                u["paragraph_index"] = pi
            para_recs.append({"id": f"{prefix}:p:{rs}-{re_}", "index": pi, "basis": "source", "start": s, "end": e, "raw_start": rs, "raw_end": re_,
                              "unit_range": [first, first + n - 1], "unit_count": n, "source_paragraph_range": [pi, pi],
                              "flags": ["boundary_moved"] + [f"boundary_moved:{t}" for t in sorted(set(moved_homes[h]))] if h in moved_homes else [], "segmenter_version": SEGMENTER_VERSION})
            first += n

    totals = {
        "content_hash": chash, "raw_char_count": len(raw), "cleaned_char_count": len(cleaned), "cleaned_equals_raw": cleaned == raw,
        "word_count": len(_WORD_RE.findall(cleaned)),
        "unit_count": len(unit_recs), "eligible_unit_count": sum(u["eligible"] for u in unit_recs),
        "paragraph_count": len(para_recs), "source_paragraph_count": n_paras, "raw_paragraph_count": len(raw_paras),
        "paragraph_basis": "derived_4s" if derived else "source",
        "single_sentence_paragraph_fraction": round(single_frac, 4),
        "flags": flags, "lyrics_possible_basis": basis, "artifacts_removed": dict(Counter(e["kind"] for e in edits if not e["replacement"])),
        "replacements": dict(Counter(e["kind"] for e in edits if e["replacement"])),
        "moved_boundaries": moved, "moved_boundary_count": len(moved),
        "segmenter_version": SEGMENTER_VERSION,
        "params": {"min_words": min_words, "max_words": max_words, "group_size": group_size, "derive_threshold": derive_threshold},
    }
    return {"cleaned": cleaned, "cspan": cspan, "edits": edits, "content_hash": chash, "id_prefix": prefix,
            "units": unit_recs, "paragraphs": para_recs, "totals": totals}


def verify(raw, result):
    """Independent re-check of a result against the raw text -> list of problems (empty = fine). The offset map must round-trip every cleaned character to its raw
    span, units must resolve and be in order, and ids must be the offset ids."""
    bad, cleaned, cspan, prefix = [], result["cleaned"], result["cspan"], result["id_prefix"]
    if sha256_text(cleaned) != result["content_hash"]:
        bad.append("content_hash does not match cleaned text")
    if len(cspan) != len(cleaned):
        bad.append("offset map length differs from cleaned text")
    else:
        repl = {(e["raw_start"], e["raw_end"]): e["replacement"] for e in result["edits"] if e["replacement"]}
        for i, (a, b) in enumerate(cspan):
            if not (0 <= a < b <= len(raw)) or (raw[a:b] != cleaned[i] and not (cleaned[i] in repl.get((a, b), "") and cleaned[i])):
                bad.append(f"offset map wrong at cleaned index {i}")
                break
    prev = 0
    for u in result["units"]:
        if cleaned[u["start"]:u["end"]] != u["text"]:
            bad.append(f"{u['id']}: text is not the cleaned substring at its offsets")
        if u["start"] < prev:
            bad.append(f"{u['id']}: overlaps or out of order")
        prev = u["end"]
        if (u["raw_start"], u["raw_end"]) != raw_span(cspan, u["start"], u["end"]):
            bad.append(f"{u['id']}: raw offsets do not match the offset map")
        if u["id"] != f"{prefix}:u:{u['raw_start']}-{u['raw_end']}":
            bad.append(f"{u['id']}: id is not the offset id")
    for p in result["paragraphs"]:
        if not (0 <= p["start"] < p["end"] <= len(cleaned)):
            bad.append(f"{p['id']}: offsets out of range")
        if p["id"] != f"{prefix}:p:{p['raw_start']}-{p['raw_end']}":
            bad.append(f"{p['id']}: id is not the offset id")
    # paragraphs tile the units exactly: each unit is inside exactly its paragraph, no unit straddles a paragraph edge
    for u in result["units"]:
        p = result["paragraphs"][u["paragraph_index"]]
        if not (p["start"] <= u["start"] and u["end"] <= p["end"]):
            bad.append(f"{u['id']}: not inside its paragraph")
    return bad

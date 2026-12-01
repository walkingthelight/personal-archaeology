"""Vlog summary-card pass (Pass 1): one call per validated vlog transcript returns title, one line,
topic blocks with exact quotes and span anchors, names, metadata, voice, and the Idea? fields.

Output is JSON. parse() turns the reply into a record (None if no JSON object, which becomes a
parse_failed error the runner can retry with a bigger token budget). postcheck() runs the signed-off
mechanical checks against the transcript text the model was shown: every quote and span anchor an
exact substring (whitespace-tolerant across line breaks), summary length inside its word-count
band, quote minimums, voice value, and `idea` derived from `idea_types` (the model's own flag is
kept as `idea_model_flag`). Checks mirror py scripts/vlog_summary_pilot.py.

Request-building (the prompt) stays in py scripts/vlog_summary_build_requests.py, which reads
`Briefs and Documentation/Vlog Summary Prompt - DRAFT for sign-off.md`.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import difflib
import json
import re

from pa import paths
from pa.batch.spec import PassSpec

DATA_DIR = paths.ARCHIVE_INDEX / "vlog_summary_full"
NOT_AN_IDEA = {"monologue: talking", "proto-essay"}
BANDS = [(300, 45, 150), (1500, 110, 500), (4000, 225, 750), (10 ** 9, 450, 1125)]
NEED = {"title", "one_line", "blocks", "names", "location_and_metadata", "voice", "idea",
        "idea_types", "idea_quotes", "idea_confidence", "idea_note"}


def band(words):
    for top, lo, hi in BANDS:
        if words < top:
            return lo, hi


def found(piece, transcript, norm):
    """Exact substring, or the same text with line breaks and runs of spaces collapsed."""
    return bool(piece) and (piece in transcript or re.sub(r"\s+", " ", piece).strip() in norm)


def parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None, ["no JSON object in reply"]
    try:
        obj = json.loads(m.group(0))
    except ValueError as e:
        return None, [f"JSON did not parse: {e}"]
    if not isinstance(obj, dict) or NEED - set(obj):
        return None, [f"missing fields: {sorted(NEED - set(obj)) if isinstance(obj, dict) else 'not an object'}"]
    types = obj["idea_types"] if isinstance(obj["idea_types"], list) else []
    obj["idea_model_flag"] = obj.get("idea")
    obj["idea"] = any(t not in NOT_AN_IDEA for t in types)
    return obj, []


def split_request(content):
    """(transcript, words) back out of the user message the model was shown."""
    head, transcript = content.split("Transcript:\n", 1)
    words = int(re.search(r"Word count: (\d+)", head).group(1))
    return transcript, words


def check(obj, transcript, words):
    """Mechanical checks (no model). Returns a list of problem strings."""
    p = []
    norm = re.sub(r"\s+", " ", transcript)
    if len((obj["title"] or "").split()) < 5:                  # long titles are left as-is (Carlos, 2026-11-29)
        p.append(f"title has {len((obj['title'] or '').split())} words")
    blocks = obj["blocks"] if isinstance(obj["blocks"], list) else []
    if not blocks:
        p.append("no blocks")
    total_q = total_w = 0
    for i, b in enumerate(blocks):
        qs = b.get("quotes") or []
        total_q += len(qs)
        total_w += len((b.get("summary") or "").split())
        if not qs:
            p.append(f"block {i}: no quote")
        for q in qs:
            if not found(q, transcript, norm):
                p.append(f"block {i}: quote not an exact substring: {q[:60]!r}")
        for k in ("span_start", "span_end"):
            if not found(b.get(k) or "", transcript, norm):
                p.append(f"block {i}: {k} not an exact substring")
    lo, hi = band(words)
    if not lo <= total_w <= hi:
        p.append(f"summary is {total_w} words, band {lo}-{hi}")
    if total_q < max(1, words // 400):
        p.append(f"{total_q} quotes, need {max(1, words // 400)}")
    if obj["voice"] not in ("single_voice", "multi_voice", "uncertain"):
        p.append(f"bad voice {obj['voice']!r}")
    quotes = obj.get("idea_quotes") or {}
    for t in obj["idea_types"] if isinstance(obj["idea_types"], list) else []:
        if not found(quotes.get(t) or "", transcript, norm):
            p.append(f"idea quote for {t!r} missing or not an exact substring")
    if obj.get("idea_confidence") not in ("clear", "uncertain"):
        p.append("bad idea_confidence")
    return p


def _alnum(text):
    """(letters-and-digits lowercased, index of each in text) for matching that ignores case and punctuation."""
    idx = [i for i, c in enumerate(text) if c.isalnum()]
    return "".join(text[i].lower() for i in idx), idx


def snap_piece(piece, transcript):
    """Return the transcript's own text for a quote or anchor the model changed only in case or edge
    punctuation ("We can't ... time." for "we can't ... time"), else the piece unchanged. Pieces that
    already match, and pieces with real word changes, are returned as they are."""
    norm = re.sub(r"\s+", " ", transcript)
    if not piece or piece in transcript or re.sub(r"\s+", " ", piece).strip() in norm:
        return piece
    want, _ = _alnum(piece)
    have, idx = _alnum(norm)
    pos = have.find(want) if want else -1
    if pos < 0:
        return piece
    st, en = idx[pos], idx[pos + len(want) - 1] + 1
    tail = re.search(r"[^\w]*$", piece.strip()).group(0)           # trailing punctuation the model kept
    if tail and norm[en:en + len(tail)] == tail:
        en += len(tail)
    head = re.match(r"[^\w]*", piece.strip()).group(0)             # leading punctuation (opening quote marks)
    if head and st >= len(head) and norm[st - len(head):st] == head:
        st -= len(head)
    return norm[st:en]


NEG = {"not", "no", "never", "dont", "cant", "wont", "didnt", "isnt", "wasnt", "nothing", "without", "cannot", "nobody", "none"}


def _neg(text):
    return {w for w in re.findall(r"[a-z]+", text.lower().replace("'", "")) if w in NEG}


def nearest_window(piece, transcript, min_ratio=0.9):
    """The transcript passage (a run of its own words) closest to a piece the model altered by a word or
    two, or None if nothing is at least min_ratio similar. Word-level, so edge punctuation and case come
    from the transcript."""
    words = re.sub(r"\s+", " ", transcript).split()
    n, pl = len(piece.split()), piece.lower()
    if n < 3:
        return None
    best, best_w = 0.0, None
    for length in (n - 1, n, n + 1, n + 2):
        if length < 1:
            continue
        for i in range(0, max(1, len(words) - length + 1)):
            w = " ".join(words[i:i + length])
            if abs(len(w) - len(piece)) > 0.25 * len(piece) + 6:
                continue
            m = difflib.SequenceMatcher(None, pl, w.lower(), autojunk=False)
            if m.real_quick_ratio() < min_ratio or m.quick_ratio() < min_ratio:
                continue
            r = m.ratio()
            if r > best:
                best, best_w = r, w
    return best_w if best >= min_ratio else None


def snap(record, transcript, fuzzy=True):
    """Replace quotes, span anchors and idea quotes the model altered with the transcript's exact text:
    first when only case or edge punctuation differs, then (fuzzy) when a word or two differ (a dropped or
    added filler, a Whisper mishearing the model "corrected"), at 90% similarity or better. A quote or
    idea quote is never snapped across a change in negation words. Returns how many pieces changed; kept on
    the record as `snapped_pieces` (and `snapped_fuzzy` for the word-level ones)."""
    n = fz = 0

    def one(piece, anchor):
        nonlocal n, fz
        new = snap_piece(piece, transcript)
        if new == piece and fuzzy and piece and not found(piece, transcript, re.sub(r"\s+", " ", transcript)):
            w = nearest_window(piece, transcript)
            if w and (anchor or _neg(w) == _neg(piece)):
                new, fz = w, fz + 1
        n += new != piece
        return new

    for b in record["blocks"] if isinstance(record.get("blocks"), list) else []:
        for k in ("span_start", "span_end"):
            b[k] = one(b.get(k) or "", True)
        b["quotes"] = [one(q, False) for q in b.get("quotes") or []]
    iq = record.get("idea_quotes")
    if isinstance(iq, dict):
        for t, q in list(iq.items()):
            iq[t] = one(q or "", False)
    if n:
        record["snapped_pieces"] = record.get("snapped_pieces", 0) + n
    if fz:
        record["snapped_fuzzy"] = record.get("snapped_fuzzy", 0) + fz
    return n


def load_context():
    requests = json.loads((DATA_DIR / "vlog_summary_requests.json").read_text(encoding="utf-8"))
    return {r["custom_id"]: r["params"]["messages"][0]["content"] for r in requests}


def postcheck(custom_id, record, context):
    transcript, words = split_request(context[custom_id])
    snap(record, transcript)               # case / edge-punctuation drift is repaired to the transcript's own text
    return check(record, transcript, words)


SPEC = PassSpec(
    name="vlog_summary",
    data_dir=DATA_DIR,
    parse=parse,
    load_context=load_context,
    postcheck=postcheck,
    flagged_style="lines",
    poll_interval=120,
    retry_max_tokens=20000,
)

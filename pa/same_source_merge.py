"""Same-source essay merges (Addendum 6): the pure logic. Survivor choice, the `## Source Files` union,
connection-note carrying and retargeting, completeness of LiveJournal author comments, and the
archive-count check. No file or API access here; `same_source_merge_plan.py` and
`same_source_merge_apply.py` do the I/O.

A card's text is a string; Open Questions items are `N. text` lines. Connection notes are the lines whose
text starts `**Connection to <title>:**` (the pattern `build_resonance_registry.py` uses), at any item number.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import hashlib
import re

CONN_RE = re.compile(r"^(\s*)(\d+)\.\s+(\*\*Connections? to [^\n]*)$")
HEADER_RE = re.compile(r"^(\*\*Connections? to )(.*?)(:\*\*)(.*)$", re.S)
COMMENT_IDS_RE = re.compile(r"`(\d+)`")
BOILERPLATE_NOTE = re.compile(r"^(resolved|post_id present in (the )?export)$", re.I)
AUTHOR_HANDLES = {"paladincub21"}
AUTHOR_POSTERIDS = {397963}


class MergeStop(Exception):
    """A pair cannot be resolved mechanically; report instead of choosing."""


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def choose_survivor(a, b):
    """a, b: dicts with `created` (ISO date) and `path`. -> (survivor, older). A tie or a missing date stops."""
    ca, cb = a.get("created"), b.get("created")
    if not ca or not cb or ca == "unknown" or cb == "unknown":
        raise MergeStop(f"missing Card Created Date: {a['path']} ({ca}) / {b['path']} ({cb})")
    if ca == cb:
        raise MergeStop(f"equal Card Created Date {ca}: {a['path']} / {b['path']}")
    return (a, b) if ca > cb else (b, a)


# ---- Source Files ---------------------------------------------------------------------------------

def parse_source_line(line):
    """`- <identifier> | <provenance> | <scope> | <note> | source-uid:<uid>` -> dict. Fields missing -> None."""
    body = line.strip()
    if body.startswith("-"):
        body = body[1:].strip()
    parts = [p.strip() for p in body.split(" | ")]
    uid = None
    if parts and parts[-1].lower().startswith("source-uid:"):
        uid = parts.pop()[len("source-uid:"):].strip().lower() or None
    ident = parts[0] if parts else ""
    return {"line": line.rstrip(), "identifier": ident, "provenance": parts[1] if len(parts) > 1 else None,
            "scope": parts[2] if len(parts) > 2 else None, "note": " | ".join(parts[3:]) if len(parts) > 3 else "",
            "uid": uid, "comment_ids": COMMENT_IDS_RE.findall(ident)}


def line_key(p):
    return p["uid"] or "id:" + re.sub(r"\s+", " ", p["identifier"].lower())


def completeness(p):
    """Higher = more complete: names more comment ids, then a longer identifier, then a longer note."""
    return (len(p["comment_ids"]), len(p["identifier"]), len(p["note"]))


def _note_segments(note):
    return [s.strip() for s in re.split(r"\s+—\s+|;\s+", note) if s.strip()]


def _words(s):
    return set(re.findall(r"[a-z0-9_]+", s.lower()))


def extra_note_info(kept_note, other_note):
    """Segments of `other_note` that carry information not already in `kept_note` (boilerplate such as
    'resolved' and 'post_id present in export' is ignored)."""
    kept_words = _words(kept_note)
    return [s for s in _note_segments(other_note) if not BOILERPLATE_NOTE.match(s) and not _words(s) <= kept_words]


def union_source_lines(survivor_lines, older_lines):
    """-> (merged lines, events). Survivor lines keep their order; sources only on the older card are
    appended verbatim. A source on both cards appears once, the more complete line kept, with any
    information found only in the other line's note appended. Raises MergeStop on a scope conflict."""
    s_parsed = [parse_source_line(l) for l in survivor_lines]
    o_parsed = [parse_source_line(l) for l in older_lines]
    merged, events = [], []
    index = {}
    for p in s_parsed:
        index[line_key(p)] = len(merged)
        merged.append(p)
    for o in o_parsed:
        k = line_key(o)
        if k not in index:
            index[k] = len(merged)
            merged.append(o)
            events.append({"event": "added_from_older", "identifier": o["identifier"], "has_uid": bool(o["uid"])})
            continue
        cur = merged[index[k]]
        if cur["scope"] != o["scope"]:
            raise MergeStop(f"scope conflict for {k}: {cur['scope']!r} vs {o['scope']!r}")
        keep, drop = (cur, o) if completeness(cur) >= completeness(o) else (o, cur)
        extra = extra_note_info(keep["note"], drop["note"])
        new = dict(keep)
        if extra:
            new["note"] = keep["note"] + "; " + "; ".join(extra)
            new["line"] = _rebuild(new)
        merged[index[k]] = new
        events.append({"event": "same_source_deduped", "uid": keep["uid"], "kept": "survivor" if keep is cur else "older",
                       "kept_comment_ids": keep["comment_ids"], "dropped_comment_ids": drop["comment_ids"],
                       "note_info_added": extra})
    for p in merged:
        if not p["uid"]:
            events.append({"event": "line_without_source_uid", "identifier": p["identifier"]})
    return [p["line"] for p in merged], events


def _rebuild(p):
    parts = [p["identifier"], p["provenance"], p["scope"], p["note"]]
    s = "- " + " | ".join(x for x in parts if x is not None)
    return s + (f" | source-uid:{p['uid']}" if p["uid"] else "")


def replace_source_section(text, new_lines):
    """Card text with the `## Source Files` bullet lines replaced (the section's position and the blank
    line before the next section are kept)."""
    m = re.search(r"(^## Source Files[ \t]*\n)(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        raise MergeStop("no ## Source Files section")
    body = m.group(2)
    trailing = body[len(body.rstrip("\n")):] or "\n"
    return text[:m.start(2)] + "\n".join(new_lines) + trailing + text[m.end(2):]


# ---- LiveJournal author-comment completeness --------------------------------------------------------

def is_author(comment):
    return comment.get("author") in AUTHOR_HANDLES or comment.get("posterid") in AUTHOR_POSTERIDS


def cited_comment_ids(lines):
    """Comment ids cited by Source Files lines: `comment N on post P` and `(+ author comments ...)` lists.
    -> {post id: set(comment ids)} for LiveJournal lines."""
    out = {}
    for l in lines:
        if "LiveJournal" not in l:
            continue
        post = re.search(r"post `(\d+)`", l)
        if not post:
            continue
        ident = parse_source_line(l)["identifier"]
        ids = {i for i in COMMENT_IDS_RE.findall(ident) if i != post.group(1)}
        out.setdefault(post.group(1), set()).update(ids)
    return out


def thread_report(post_id, comments_by_jitemid, cited):
    """Author comments in the post's thread that neither card cites, and a count of the others.
    `comments_by_jitemid`: {jitemid: [comment dicts]}. -> dict."""
    thread = comments_by_jitemid.get(int(post_id) >> 8, [])
    author = [c for c in thread if is_author(c)]
    uncited = [c for c in author if str(c["id"]) not in cited]
    return {"post": post_id, "author_comments_in_thread": len(author), "cited": sorted(cited, key=int),
            "uncited_author_comments": [{"id": c["id"], "date": c.get("date"), "start": (c.get("body") or "")[:200]} for c in uncited],
            "non_author_comments": len(thread) - len(author),
            "cited_not_in_export": sorted(i for i in cited if i not in {str(c["id"]) for c in thread})}


# ---- Open Questions connection notes -----------------------------------------------------------------

def oq_items(text):
    """-> list of (item number, line index in text.split('\\n')) inside the Open Questions section(s)."""
    lines = text.split("\n")
    out, in_oq = [], False
    for i, l in enumerate(lines):
        if l.startswith("## "):
            in_oq = l.startswith("## Open Questions") or l.startswith("## Questions")
        elif in_oq:
            m = re.match(r"^\s*(\d+)\.\s", l)
            if m:
                out.append((int(m.group(1)), i))
    return out


def connection_notes(text):
    """-> [(item number, line text without the number, line index)] for connection notes in the card."""
    lines = text.split("\n")
    out = []
    for i, l in enumerate(lines):
        m = CONN_RE.match(l)
        if m:
            out.append((int(m.group(2)), m.group(3), i))
    return out


def note_header_title(note):
    m = HEADER_RE.match(note)
    return m.group(2) if m else None


def retarget_note(note, old_title, new_title):
    """Rewrite only the title(s) named in the note's `**Connection to ...:**` header. -> (new note, changed)."""
    m = HEADER_RE.match(note)
    if not m or old_title not in m.group(2):
        return note, False
    return m.group(1) + m.group(2).replace(old_title, new_title) + m.group(3) + m.group(4), True


def titles_in_header(header, known_titles):
    """Known card titles named in a note header (longest match first; a title wholly inside a longer matched
    title is not counted separately)."""
    hits = sorted((t for t in known_titles if t and t in header), key=len, reverse=True)
    out = []
    for t in hits:
        if not any(t in longer for longer in out):
            out.append(t)
    return out


def has_inbound_link(target_text, older_title):
    """True if the target card holds its own connection note naming the older card."""
    return any(older_title in (note_header_title(n) or "") for _no, n, _i in connection_notes(target_text))


def carry_notes(older_text, survivor_text, survivor_title, include_below_6=False, low_item_ok=None):
    """D1: connection notes from the older card's Open Questions item 6 and up, renumbered after the survivor's
    last item. Items 1-5 are carried only when `include_below_6`, or (Desktop 2026-10-12) when `low_item_ok(note)`
    says the note's target holds an inbound link to the older card. Notes naming the survivor itself are dropped.
    -> (new survivor text, carried notes, not_carried notes with reasons)."""
    carried, skipped = [], []
    for n, note, _i in connection_notes(older_text):
        title = note_header_title(note) or ""
        if survivor_title and title.strip() == survivor_title:
            skipped.append({"item": n, "note": note, "reason": "names the survivor itself"})
        elif n >= 6 or include_below_6 or (low_item_ok is not None and low_item_ok(note)):
            carried.append(note)
        else:
            skipped.append({"item": n, "note": note, "reason": "older card's own item 1-5 (not carried: target holds no inbound link)"})
    existing = {note for _n, note, _i in connection_notes(survivor_text)}
    carried = [c for c in carried if c not in existing]
    if not carried:
        return survivor_text, [], skipped
    lines = survivor_text.split("\n")
    items = oq_items(survivor_text)
    last_no = max((n for n, _ in items), default=0)
    insert_at = (max(i for _n, i in items) + 1) if items else len(lines)
    new = [f"{last_no + k}. {note}" for k, note in enumerate(carried, start=1)]
    lines[insert_at:insert_at] = new
    return "\n".join(lines), carried, skipped


def count_check(before, removed, expected_after, actual_after):
    """Archive count check: `before` live cards, `removed` older cards. -> (ok, message)."""
    ok = before - removed == expected_after == actual_after
    return ok, f"{before} - {removed} = {before - removed}; expected {expected_after}; found {actual_after}"


# ---- description-overlap screen ----------------------------------------------------------------------

_Q_STRAIGHT = re.compile(r'"([^"\n]{10,})"')
_Q_CURLY = re.compile("\u201c([^\u201c\u201d\n]{10,})\u201d")
_ELLIPSIS = re.compile(r"\.\.\.|\u2026|\[\.\.\.\]|\[\u2026\]")


def norm_text(s):
    return re.sub(r"[\W_]+", " ", s.lower()).strip()


def quoted_fragments(description, min_chars=15):
    """Quoted passages in a Detailed Description, split at ellipses. Straight quotes are paired only inside
    paragraphs holding an even number of them (an odd count cannot be paired reliably and is skipped); curly
    quotes are unambiguous. -> list of normalized fragments of at least `min_chars` characters."""
    out = []
    for para in (description or "").split("\n"):
        spans = [m.group(1) for m in _Q_CURLY.finditer(para)]
        if para.count('"') % 2 == 0:
            spans += [m.group(1) for m in _Q_STRAIGHT.finditer(para)]
        for sp in spans:
            for frag in _ELLIPSIS.split(sp):
                n = norm_text(frag)
                if len(n) >= min_chars:
                    out.append(n)
    return out


def locate_fragments(fragments, sources):
    """sources: {key: raw text}. -> [(fragment, source key, start, end) or (fragment, None, None, None)] using
    positions in the normalized source text."""
    normed = {k: " " + norm_text(v) + " " for k, v in sources.items()}
    out = []
    for f in fragments:
        for k, t in normed.items():
            i = t.find(" " + f + " ") if len(f) < 25 else t.find(f)
            if i >= 0:
                out.append((f, k, i, i + len(f)))
                break
        else:
            out.append((f, None, None, None))
    return out


def screen_overlap(older_desc, survivor_desc, sources):
    """Whether the two cards quote the same passages of the source. A pair is `disjoint` when the older card has
    located quotes and none of them overlaps a passage the survivor quotes."""
    o = locate_fragments(quoted_fragments(older_desc), sources)
    s = locate_fragments(quoted_fragments(survivor_desc), sources)
    s_loc = [(k, a, b) for _f, k, a, b in s if k]
    shared = 0
    for _f, k, a, b in o:
        if k and any(k == k2 and a < b2 and a2 < b for k2, a2, b2 in s_loc):
            shared += 1
    o_loc = [x for x in o if x[1]]
    return {"older_quotes": len(o), "older_located": len(o_loc), "survivor_quotes": len(s), "survivor_located": len(s_loc),
            "shared": shared, "older_sources": sorted({x[1] for x in o_loc}), "survivor_sources": sorted({k for k, _a, _b in s_loc}),
            "disjoint": bool(o_loc) and shared == 0}

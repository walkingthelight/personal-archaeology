"""LiveJournal authorship audit (Resonance close-out brief, Step 1b): pure functions that label every LiveJournal source unit as a post or a comment, name its
author, and map cards to the units they cite. Nothing here reads the archive or writes a file; `lj_authorship_audit.py` does the I/O.

What the export can and cannot tell us (checked 2026-10-12): `posts-json` / `posts-xml` carry NO poster field, so a post's author is the owner of the journal the
export came from (inferred, with the evidence stated); a comment carries a numeric `posterid` in `comments-xml`, and its username in `comments-markdown`, so a
comment's author is recoverable by joining the two on the comment id.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import collections
import re

HANDLE_PREFIX = "paladincub"
HANDLES_EXTRA = {"cubtop"}
H_NAME = "H = {paladincub*, cubtop}"

MD_COMMENT_RE = re.compile(r'<h3>(.*?)</h3>\s*<a id="comment-(\d+)"', re.S)
XML_COMMENT_RE = re.compile(r"<comment id='(\d+)' jitemid='(\d+)'([^>]*?)(?:/>|>(.*?)</comment>)", re.S)  # deleted comments are self-closing
BODY_RE = re.compile(r"<body>(.*?)</body>", re.S)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(*\[])|\n+")
QUOTE_SPAN_RE = re.compile(r"[\"“]([^\"“”]{12,})[\"”]")
ATTR_RE = re.compile(r"(\w+)='([^']*)'")
CARD_POST_RE = re.compile(r"LiveJournal post `(\d+)`(?: \(\+ author comments ((?:`\d+`(?:, )?)+)\))?")
CARD_COMMENT_RE = re.compile(r"LiveJournal comment `(\d+)` on post `(\d+)`")
REPOST_RE = re.compile(r"originally (?:posted|written|from)|reposted? from|x-?posted|cross-?posted|copied from|\bvia\b[: ]+\w+|forwarded|\bfwd\b|chain letter", re.I)


def is_h(name):
    """True for a handle in H: any `paladincub*` (case-insensitive prefix) or `cubtop`."""
    n = (name or "").strip().lower()
    return n.startswith(HANDLE_PREFIX) or n in HANDLES_EXTRA


def parse_md_authors(md_text):
    """{comment id: username} from one comments-markdown file."""
    out = {}
    for name, cid in MD_COMMENT_RE.findall(md_text):
        name = re.sub(r"<[^>]+>", "", name).strip()
        out[cid] = name.split(":", 1)[0].strip()  # the heading is `username: subject`
    return out


def parse_xml_comments(xml_text):
    """-> list of dict(id, jitemid, posterid or None, parentid or None) from one comments-xml file."""
    import html
    out = []
    for cid, jit, rest, inner in XML_COMMENT_RE.findall(xml_text):
        attrs = dict(ATTR_RE.findall(rest))
        b = BODY_RE.search(inner)
        out.append({"id": cid, "jitemid": jit, "posterid": attrs.get("posterid"), "parentid": attrs.get("parentid"),
                    "body": html.unescape(b.group(1)) if b else ""})
    return out


def posterid_names(comments, md_names):
    """{posterid: username} by consensus of the comments whose username is known; also {posterid: {names}} conflicts."""
    votes = collections.defaultdict(collections.Counter)
    for c in comments:
        if c["posterid"] and c["id"] in md_names:
            votes[c["posterid"]][md_names[c["id"]]] += 1
    names = {p: v.most_common(1)[0][0] for p, v in votes.items()}
    conflicts = {p: dict(v) for p, v in votes.items() if len(v) > 1}
    return names, conflicts


def resolve_author(comment, md_names, pid_names):
    """-> (handle, how, confidence). handle is a username, `(anonymous)` (no posterid), or `(unresolved posterid N)`."""
    cid, pid = comment["id"], comment["posterid"]
    if cid in md_names:
        return md_names[cid], "comments-markdown username for this comment id", "high"
    if not pid:
        return "(anonymous)", "no posterid on the comment in comments-xml", "high"
    if pid in pid_names:
        return pid_names[pid], f"posterid {pid} is named elsewhere in comments-markdown", "medium"
    return f"(unresolved posterid {pid})", f"posterid {pid} never appears with a username", "low"


def post_id_to_jitemid(post_id):
    return int(post_id) >> 8


def card_lj_citations(source_lines):
    """From a card's `## Source Files` lines. -> dict(posts=[post ids], comments=[(post id, comment id)]), author comments of a post line included."""
    posts, comments = [], []
    for line in source_lines:
        m = CARD_POST_RE.search(line)
        if m:
            posts.append(m.group(1))
            for cid in re.findall(r"`(\d+)`", m.group(2) or ""):
                comments.append((m.group(1), cid))
        m2 = CARD_COMMENT_RE.search(line)
        if m2:
            posts.append(m2.group(2))
            comments.append((m2.group(2), m2.group(1)))
    return {"posts": sorted(set(posts)), "comments": sorted(set(comments))}


def thread_view(post_id, cited_comment_ids, comments_by_jitemid, author_of):
    """Thread facts for one post. comments_by_jitemid: {jitemid: [comment dict]}; author_of: {comment id: handle}.
    -> dict(h_comments (all comments in the thread by H), other_commenters (sorted non-H usernames), cited=[{id, author, parent_id, parent_author, author_is_h}])."""
    thread = comments_by_jitemid.get(str(post_id_to_jitemid(post_id)), [])
    h_comments = [c["id"] for c in thread if is_h(author_of.get(c["id"]))]
    others = sorted({author_of[c["id"]] for c in thread if c["id"] in author_of and not is_h(author_of[c["id"]]) and not author_of[c["id"]].startswith("(")})
    by_id = {c["id"]: c for c in thread}
    cited = []
    for cid in cited_comment_ids:
        c = by_id.get(cid)
        if c is None:
            cited.append({"id": cid, "author": None, "parent_id": None, "parent_author": None, "author_is_h": None, "found": False})
            continue
        pa = author_of.get(c["parentid"]) if c["parentid"] else None
        cited.append({"id": cid, "author": author_of.get(cid), "parent_id": c["parentid"], "parent_author": pa,
                      "author_is_h": is_h(author_of.get(cid)), "found": True})
    non_h = [c["id"] for c in thread if not is_h(author_of.get(c["id"]))]
    # who the handle's comments were replying to (None = a reply to the post itself)
    h_replies = [{"id": c["id"], "reply_to": (author_of.get(c["parentid"]) if c["parentid"] else "(the post)")} for c in thread if is_h(author_of.get(c["id"]))]
    return {"h_comments": h_comments, "h_replies": h_replies, "other_commenters": others, "non_h_comments": non_h, "cited": cited, "thread_size": len(thread)}


def thread_subgroup(views):
    """For a G1 card. `G1a`: the handle wrote every comment in the cited thread(s), so any comment text the card attributes to someone else cannot be there.
    `G1b`: the thread also holds comments by other people (named, anonymous or unresolved), so the card may have attributed one of their comments to the handle
    (or the reverse): the correction needs the labeled thread. Returns (subgroup, number of non-handle comments)."""
    n = sum(len(v["non_h_comments"]) for v in views)
    return ("G1b" if n else "G1a"), n


def thread_group(card_names_handle, views, lj_cited):
    """Group a handle-naming card for the correction. G1: Carlos's own thread and the handle posted in it (cited or not) -> the 'handle is Carlos' premise holds
    for the commenter. G2: the card names the handle but the handle never commented on any cited post's thread -> the mention is unsupported by the source.
    G3: the card has no LiveJournal citation or a post/comment could not be found. Returns (group, reason)."""
    if not lj_cited or not views:
        return "G3", "no LiveJournal post cited (or none could be resolved)"
    if any(not c.get("found", True) for v in views for c in v["cited"]):
        return "G3", "a cited comment id was not found in the export"
    if any(c["author"] is not None and not c["author_is_h"] for v in views for c in v["cited"]):
        return "G2", "the card cites a comment as an author comment, but its author is not in H"
    if not card_names_handle:
        return "G1", "does not name the handle"
    if any(v["h_comments"] for v in views):
        return "G1", "the handle (H) commented in the cited post's thread"
    return "G2", "the card names the handle but H wrote no comment in the cited post's thread"


# ---------------------------------------------------------------- does the card attribute the right comment to the handle?

def norm_text(s):
    s = re.sub(r"<[^>]+>", " ", s or "").lower()
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def handle_sentences(text, handle_re):
    """Sentences of `text` that name a handle."""
    return [x.strip() for x in SENT_SPLIT.split(text or "") if handle_re.search(x)]


def locate_quote(span, thread, post_body):
    """Who wrote the text of `span`? thread: [(comment id, author, body)]. -> list of 'post' / 'comment <id> by <author>' whose text contains the span."""
    n = norm_text(span)
    if len(n) < 12:
        return []
    out = ["post"] if n in norm_text(post_body) else []
    out += [f"comment {cid} by {a}" for cid, a, body in thread if n in norm_text(body)]
    return out


def quote_check(body_text, handle_re, thread, post_body):
    """For every handle-naming sentence of a card, find where its quoted spans come from. -> dict(verdict, items).
    verdict: `misattribution_suspect` (a quoted span in a handle sentence appears only in comment(s) by people outside H, not in the post or any comment by H),
    `consistent` (every located span is in a comment by H), `untested` (no quoted span was located)."""
    items, suspect, consistent = [], False, False
    for sent in handle_sentences(body_text, handle_re):
        for span in QUOTE_SPAN_RE.findall(sent):
            where = locate_quote(span, thread, post_body)
            if not where:
                continue
            by_h = [w for w in where if w.startswith("comment") and is_h(w.split(" by ", 1)[1])]
            items.append({"sentence": sent[:200], "span": span[:120], "found_in": where})
            if by_h or "post" in where:  # the post is Carlos's too: a quote from it is not a misattribution
                consistent = True
            else:
                suspect = True
    return {"verdict": "misattribution_suspect" if suspect else ("consistent" if consistent else "untested"), "items": items}

#!/usr/bin/env python3
"""
lj_describe_comments.py

Mechanical describer for Carlos's OWN LiveJournal comments. Other people's
comments are ignored entirely (Carlos, 2026-11-28: always ignore comments or
content from other people): a comment is described only when its raw `author`
is paladincub21. Nothing from another person's comment text, subject or name
is read into the description; a reply is described only as a reply to "his own
comment" or to "another person's comment".

Per comment: the post it was left on (the post's title, since every post in the
archive is Carlos's own), top-level versus reply, word count, links by domain,
images, a flag when the body contains quoted text (which may hold someone
else's words), and the export's state flag (deleted or screened).

Output: Archive Index/lj_comment_descriptions.jsonl, one row per Carlos comment,
keyed by source uid (derived as mint_source_uids.py derives it).

Usage:
    python3 "py scripts/lj_describe_comments.py"            # dry run
    python3 "py scripts/lj_describe_comments.py" --apply    # write the sidecar

Project: Personal Archaeology — LiveJournal
Status: active (new 2026-11-28; dry-run default)
Needs: stdlib only
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
from facebook_describe_posts import domain  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "lj_comment_descriptions.jsonl"
LJ_EXPORT = paths.RAW_SOURCE_DATA / "LiveJournal" / "export"
CARLOS_HANDLE = "paladincub21"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?$")
HREF_RE = re.compile(r"<a\s[^>]*href\s*=\s*[\"']([^\"']+)|https?://[^\s<>\"']+", re.I)
IMG_RE = re.compile(r"<img\b", re.I)
QUOTE_RE = re.compile(r"<blockquote|^\s*>", re.I | re.M)
STATE = {"D": "deleted", "S": "screened", "B": "banned or spam"}


def describe(c, post_subject, parent_kind):
    """c: raw comment dict. post_subject: the post's subject or None if untitled.
    parent_kind: None (top-level), 'own' or 'other'. Returns (facets, description)."""
    body = c.get("body") or ""
    words = len(re.sub(r"<[^>]+>", " ", body).split())
    urls = [m.group(1) or m.group(0) for m in HREF_RE.finditer(body)]
    doms = list(dict.fromkeys(d for d in (domain(u) for u in urls) if d))
    imgs = len(IMG_RE.findall(body))
    quoted = bool(QUOTE_RE.search(body))
    state = STATE.get(c.get("state"))
    facets = {
        "post_subject": post_subject, "post_untitled": post_subject is None,
        "reply_to": parent_kind, "word_count": words, "has_text": words > 0,
        "link_domains": doms, "images": imgs, "contains_quoted_text": quoted,
        "state": state, "date": c.get("date"),
    }
    where = "his own untitled post" if post_subject is None else f'his own post "{post_subject}"'
    kind = {None: "Top-level comment", "own": "Reply to his own comment",
            "other": "Reply to another person's comment"}[parent_kind]
    p = [f"{kind} on {where}" + (", with text" if words else ", no text")]
    bits = []
    if doms:
        bits.append("link to " + ", ".join(doms[:3]))
    if imgs:
        bits.append(f"{imgs} image" + ("s" if imgs != 1 else ""))
    if bits:
        p.append(", ".join(bits))
    if quoted:
        p.append("contains quoted text (may include someone else's words)")
    if state:
        p.append(f"export state: {state}")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "livejournal" and r["item_type"] == "comment" and r.get("status") != "missing":
                minted.add(r["uid"])
    subjects = {}
    for pf in (LJ_EXPORT / "posts-json").glob("*.json"):
        if pf.name == "all.json":
            continue
        d = json.loads(pf.read_text(encoding="utf-8"))
        post = d.get("post") or {}
        s = (post.get("subject") or "").strip()
        subjects[int(d["id"]) >> 8] = None if (not s or DATE_RE.match(s)) else s
    comments = json.loads((LJ_EXPORT / "comments-json" / "all.json").read_text(encoding="utf-8"))
    by_key = {(str(c["jitemid"]), str(c["id"])): c for c in comments}
    rows = []
    others_skipped = 0
    for c in comments:
        if c.get("author") != CARLOS_HANDLE:
            others_skipped += 1
            continue
        uid = msu.mint(f"livejournal:comment:{c['jitemid']}:{c['id']}")
        if uid not in minted:
            continue
        pid = c.get("parentid")
        parent_kind = None
        if pid:
            par = by_key.get((str(c["jitemid"]), str(pid)))
            parent_kind = "own" if par and par.get("author") == CARLOS_HANDLE else "other"
        facets, desc = describe(c, subjects.get(int(c["jitemid"])), parent_kind)
        rows.append({
            "uid": uid, "corpus": "livejournal", "item_type": "comment",
            "date": (c.get("date") or "")[:10] or None,
            "description": desc, "facets": facets, "describer_version": DESCRIBER_VERSION,
            "locator": "LiveJournal/export/comments-json/all.json",
        })
    return rows, others_skipped


def main():
    ap = argparse.ArgumentParser(description="Describe Carlos's own LJ comments; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write lj_comment_descriptions.jsonl")
    args = ap.parse_args()
    rows, skipped = build()
    F = [r["facets"] for r in rows]
    print(f"Carlos comments described: {len(rows)}; others' comments ignored: {skipped}")
    print("reply_to:", dict(Counter(str(f["reply_to"]) for f in F)))
    print(f"no text {sum(not f['has_text'] for f in F)}; under 10 words {sum(f['word_count'] < 10 for f in F)}; "
          f"quoted text {sum(f['contains_quoted_text'] for f in F)}; with links {sum(bool(f['link_domains']) for f in F)}; "
          f"states {dict(Counter(f['state'] for f in F if f['state']))}")
    print("\nsamples:")
    for r in rows[:: max(1, len(rows) // 6)][:6]:
        print("  -", r["description"])
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    tmp = OUT_PATH.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(OUT_PATH)
    print(f"\nWrote {len(rows)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()

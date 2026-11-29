#!/usr/bin/env python3
"""
lj_describe_posts.py

Mechanical describer for LiveJournal posts: a deterministic, no-model
description of WHAT each post is, built from the structure the export keeps:
subject, post time versus event time, security, current mood and music, the
HTML features of `raw_html` (images, links, embeds, cuts, polls, user tags),
the earlier `dont_bother` sweep's labels, the word count, and how many comments
Carlos himself left on the post.

Sibling of facebook_describe_posts.py (Carlos, 2026-11-28: every item gets at
least a lightweight record that says what it is, built mechanically where the
raw record allows). A model-written gist is a separate field, added by triage.

Other people's comments are ignored entirely (Carlos, 2026-11-28: always ignore
comments or content from other people): only Carlos's own comments on the post
are counted (raw `author` == paladincub21); his comments are described by
lj_describe_comments.py. A comment's thread is found by
`post id >> 8 == comment jitemid` (checked: matches all 3,988 posts that have
comments).

Output: Archive Index/lj_post_descriptions.jsonl, one row per minted
LiveJournal post, keyed by source uid (derived exactly as mint_source_uids.py
derives it, so rows join to source_uid_index.jsonl). Links are reduced to
their domain.

Usage:
    python3 "py scripts/lj_describe_posts.py"            # dry run, report only
    python3 "py scripts/lj_describe_posts.py" --apply    # write the sidecar

Project: Personal Archaeology — LiveJournal
Status: active (new 2026-11-28; dry-run default)
Needs: stdlib only
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
from facebook_describe_posts import domain  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "lj_post_descriptions.jsonl"
CARLOS_HANDLE = "paladincub21"
LJ_EXPORT = paths.RAW_SOURCE_DATA / "LiveJournal" / "export"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?$")
IMG_RE = re.compile(r"<img\b", re.I)
HREF_RE = re.compile(r"<a\s[^>]*href\s*=\s*[\"']([^\"']+)", re.I)
EMBED_RE = re.compile(r"<lj-embed|<iframe|<embed|<object|<video|<audio", re.I)
CUT_RE = re.compile(r"<lj-cut", re.I)
USER_RE = re.compile(r"<lj[ -]user", re.I)
POLL_RE = re.compile(r"<lj-poll", re.I)
REASON_LABELS = {
    "photo_link_dump": "photo or link dump", "loudtwitter_autopost": "LoudTwitter autopost",
    "short-emo": "short emotional post", "logistics": "logistics", "empty": "empty",
    "greetings": "greeting", "voice_post": "voice post",
}


def comment_stats():
    """{jitemid: number of Carlos's own comments} from comments-json (raw author handle)."""
    stats = {}
    for c in json.loads((LJ_EXPORT / "comments-json" / "all.json").read_text(encoding="utf-8")):
        if c.get("author") == CARLOS_HANDLE:
            j = int(c["jitemid"])
            stats[j] = stats.get(j, 0) + 1
    return stats


def describe(post, carlos_comments=0):
    """Return (facets, description) for one post dict (the `post` object of a posts-json file)."""
    subject = (post.get("subject") or "").strip()
    untitled = (not subject) or bool(DATE_RE.match(subject))
    plain = post.get("plain_text") or ""
    words = len(plain.split())
    html = post.get("raw_html") or ""
    imgs = len(IMG_RE.findall(html))
    hrefs = HREF_RE.findall(html)
    doms = list(dict.fromkeys(d for d in (domain(h) for h in hrefs) if d))
    embeds = len(EMBED_RE.findall(html))
    cuts = len(CUT_RE.findall(html))
    users = len(USER_RE.findall(html))
    polls = len(POLL_RE.findall(html))
    security = post.get("security") or "unknown"
    mood = (post.get("current_mood") or "").strip()
    music = (post.get("current_music") or "").strip()
    reasons = [r for r in (post.get("dont_bother_reasons") or []) if isinstance(r, str)]
    posted, event = post.get("date") or "", post.get("eventtime") or ""
    gap = None
    try:
        gap = (datetime.fromisoformat(event) - datetime.fromisoformat(posted)).days
    except ValueError:
        pass
    mine = carlos_comments

    facets = {
        "subject": None if untitled else subject, "untitled": untitled,
        "word_count": words, "has_text": words > 0,
        "security": security, "allowmask": post.get("allowmask"),
        "mood": mood or None, "music": music or None,
        "images": imgs, "links": len(hrefs), "link_domains": doms, "embeds": embeds,
        "lj_cuts": cuts, "lj_user_tags": users, "polls": polls,
        "earlier_sweep_flags": reasons,
        "posted": posted, "event_time": event, "event_vs_posted_days": gap,
        "comments_by_carlos": mine,
        "tags": post.get("tags") or [],
    }

    p = ["Untitled post" if untitled else f'Post titled "{subject}"']
    p[0] += ", with text" if words else ", no text"
    if security != "public":
        p.append(f"security: {security} (not public)")
    bits = []
    if imgs:
        bits.append(f"{imgs} image" + ("s" if imgs != 1 else ""))
    if embeds:
        bits.append(f"{embeds} embedded media")
    if doms:
        bits.append(f"{len(hrefs)} link" + ("s" if len(hrefs) != 1 else "") + " to " + ", ".join(doms[:3])
                    + (f" and {len(doms) - 3} more" if len(doms) > 3 else ""))
    if cuts:
        bits.append("lj-cut")
    if polls:
        bits.append("poll")
    if users:
        bits.append("lj-user tag" + ("s" if users != 1 else ""))
    if bits:
        p.append(", ".join(bits))
    if mood:
        p.append(f'mood "{mood}"')
    if music:
        p.append(f'music "{music}"')
    if reasons:
        p.append("earlier sweep: " + ", ".join(REASON_LABELS.get(r, r) for r in reasons))
    if gap is not None and abs(gap) > 1:
        p.append(f"event time {abs(gap)} day{'s' if abs(gap) != 1 else ''} {'after' if gap > 0 else 'before'} post time")
    if mine:
        p.append(f"{mine} comment" + ("s" if mine != 1 else "") + " by Carlos")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "livejournal" and r["item_type"] == "post" and r.get("status") != "missing":
                minted.add(r["uid"])
    cstats = comment_stats()
    rows = []
    for pf in sorted((LJ_EXPORT / "posts-json").glob("*.json")):
        if pf.name == "all.json":
            continue
        d = json.loads(pf.read_text(encoding="utf-8"))
        pid = d["id"]
        uid = msu.mint(f"livejournal:post:{pid}")
        if uid not in minted:
            continue
        post = d.get("post") or {}
        facets, desc = describe(post, cstats.get(int(pid) >> 8, 0))
        rows.append({
            "uid": uid, "corpus": "livejournal", "item_type": "post",
            "date": (post.get("date") or "")[:10] or None,
            "description": desc, "facets": facets,
            "describer_version": DESCRIBER_VERSION,
            "locator": f"LiveJournal/export/posts-json/{pf.name}",
        })
    return rows, minted


def main():
    ap = argparse.ArgumentParser(description="Mechanical LiveJournal post describer; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write lj_post_descriptions.jsonl")
    args = ap.parse_args()
    rows, minted = build()
    got = {r["uid"] for r in rows}
    print(f"posts described: {len(rows)}; minted LJ post UIDs: {len(minted)}; minted but not described: {len(minted - got)}")
    F = [r["facets"] for r in rows]
    print(f"untitled {sum(f['untitled'] for f in F)}; non-public {sum(f['security'] != 'public' for f in F)}; "
          f"with mood {sum(bool(f['mood']) for f in F)}; with music {sum(bool(f['music']) for f in F)}")
    print(f"with images {sum(f['images'] > 0 for f in F)}; with links {sum(f['links'] > 0 for f in F)}; "
          f"with embeds {sum(f['embeds'] > 0 for f in F)}; with lj-cut {sum(f['lj_cuts'] > 0 for f in F)}; "
          f"with a Carlos comment {sum(f['comments_by_carlos'] > 0 for f in F)}")
    print("earlier-sweep flags:", dict(Counter(r for f in F for r in f["earlier_sweep_flags"])))
    notext = [r for r in rows if not r["facets"]["has_text"]]
    print(f"\nno text: {len(notext)}; under 30 words: {sum(f['word_count'] < 30 for f in F)}")
    print("\nsamples:")
    step = max(1, len(rows) // 8)
    for r in rows[::step][:8] + notext[:3]:
        print("  -", r["description"])
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_PATH.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(OUT_PATH)
    print(f"\nWrote {len(rows)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()

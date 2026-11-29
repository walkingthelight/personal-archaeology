#!/usr/bin/env python3
"""
facebook_describe_comments.py

Mechanical describer for Carlos's own Facebook comments (corpus
`facebook_comment`). Other people's content is ignored entirely (Carlos,
2026-11-28): an entry is described only when its comment author is
"Carlos Deleon" (entries with any other author are skipped and counted; the
mint step already verified none exist). The post or comment being replied to
is described only by its type and the name the export's title gives for its
owner, never by its content.

Per comment: target (own post, another person's post, a reply to his own or
another person's comment, a recommendation), the target's type (post, photo,
video, ...), the owner's name as the export writes it, word count, media,
external links by domain, place, any attachment text, and whether the export
holds comment text at all (154 entries do not).

Output: Archive Index/facebook_comment_descriptions.jsonl, one row per minted
comment, keyed by source uid (derived as mint_source_uids.py derives it).
Upload IPs and exif data are never copied; links are reduced to domains.

Usage:
    python3 "py scripts/facebook_describe_comments.py"            # dry run
    python3 "py scripts/facebook_describe_comments.py" --apply    # write the sidecar

Project: Personal Archaeology — Facebook
Status: active (new 2026-11-28; dry-run default)
Needs: stdlib only
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
from facebook_describe_posts import PHOTO_EXT, VIDEO_EXT, domain, fix_mojibake  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "facebook_comment_descriptions.jsonl"
CARLOS = "Carlos Deleon"

TARGET_LABEL = {
    "own_post": "Comment on his own {t}",
    "other_post": "Comment on {n}'s {t}",
    "generic_post": "Comment on a {t}",
    "ambiguous_bare": "Comment (the export does not say on what)",
    "reply_own_comment": "Reply to his own comment",
    "reply_other_comment": "Reply to {n}'s comment",
    "reply_generic_comment": "Reply to a comment",
    "recommendation": "Recommendation or reply to a recommendation",
    "unrecognized": "Comment (unrecognized title)",
}


def target_parts(title):
    """(target kind, owner name or None, target type or None) from the export's title line."""
    kind = msu.classify_comment_target(title)
    name = ttype = None
    for pat in (r"commented on (?:his|her|their) own (\w+)\.$", r"commented on (.+?)'s (\w+)\.$",
                r"commented on a (\w+)\.$", r"replied to (.+?)'s comment\.$"):
        m = re.search(pat, title or "")
        if m:
            g = m.groups()
            if len(g) == 2:
                name, ttype = fix_mojibake(g[0]), g[1]
            elif "replied" in pat:
                name = fix_mojibake(g[0])
            else:
                ttype = g[0]
            break
    return kind, name, ttype


def describe(item):
    title = item.get("title") or ""
    kind, name, ttype = target_parts(title)
    comments = [(d.get("comment") or {}) for d in (item.get("data") or [])]
    text = "".join(c.get("comment", "") for c in comments)
    words = len(text.split())
    photos = videos = other = 0
    links, places, att_text = [], [], []
    for a in item.get("attachments", []):
        for d in a.get("data", []):
            if "media" in d:
                ext = Path((d["media"].get("uri") or "").lower()).suffix
                if ext in PHOTO_EXT:
                    photos += 1
                elif ext in VIDEO_EXT:
                    videos += 1
                else:
                    other += 1
            if "external_context" in d:
                dom = domain(d["external_context"].get("url") or "")
                if dom:
                    links.append(dom)
            if "place" in d:
                places.append(fix_mojibake(d["place"].get("name")))
            if "text" in d and (d["text"] or "").strip():
                att_text.append(fix_mojibake(d["text"].strip())[:120])
    links = list(dict.fromkeys(links))
    facets = {
        "title": fix_mojibake(title), "target_kind": kind, "target_owner": name, "target_type": ttype,
        "word_count": words, "has_text": words > 0, "photos": photos, "videos": videos, "other_media": other,
        "link_domains": links, "places": [p for p in places if p], "attachment_text": att_text[:3],
        "no_comment_data": not item.get("data"),
    }
    label = TARGET_LABEL[kind].format(n=name or "another person", t=ttype or "post")
    p = [label + (", with text" if words else ", no text")]
    bits = []
    if photos:
        bits.append(f"{photos} photo" + ("s" if photos != 1 else ""))
    if videos:
        bits.append(f"{videos} video" + ("s" if videos != 1 else ""))
    if other:
        bits.append(f"{other} other media")
    if links:
        bits.append("link to " + ", ".join(links[:3]))
    if facets["places"]:
        bits.append("place: " + "; ".join(facets["places"][:2]))
    if bits:
        p.append(", ".join(bits))
    if att_text and not words:
        p.append("attachment text: " + "; ".join(f'"{t}"' for t in att_text[:2]))
    if facets["no_comment_data"]:
        p.append("no comment data in the export")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "facebook_comment" and r.get("status") != "missing":
                minted.add(r["uid"])
    data = json.loads(msu.FACEBOOK_COMMENTS_PATH.read_text(encoding="utf-8"))["comments_v2"]
    rows, others, seen = [], 0, set()
    for i, item in enumerate(data):
        if any((d.get("comment") or {}).get("author", CARLOS) != CARLOS for d in item.get("data") or []):
            others += 1
            continue
        uid = msu.mint("facebook_comment:sha256:" + msu.sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False)))
        if uid not in minted or uid in seen:
            continue
        seen.add(uid)
        facets, desc = describe(item)
        rows.append({
            "uid": uid, "corpus": "facebook_comment", "item_type": "comment",
            "date": datetime.fromtimestamp(item["timestamp"], tz=timezone.utc).date().isoformat(),
            "description": desc, "facets": facets, "describer_version": DESCRIBER_VERSION,
            "locator": f"comments.json#{i}",
        })
    return rows, minted, others


def main():
    ap = argparse.ArgumentParser(description="Describe Carlos's own Facebook comments; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write facebook_comment_descriptions.jsonl")
    args = ap.parse_args()
    rows, minted, others = build()
    got = {r["uid"] for r in rows}
    print(f"described: {len(rows)}; minted comment UIDs: {len(minted)}; minted but not described: {len(minted - got)}; "
          f"entries with a non-Carlos author skipped: {others}")
    F = [r["facets"] for r in rows]
    print("targets:", dict(Counter(f["target_kind"] for f in F)))
    print(f"no text {sum(not f['has_text'] for f in F)}; with media {sum(bool(f['photos'] or f['videos'] or f['other_media']) for f in F)}; "
          f"with links {sum(bool(f['link_domains']) for f in F)}; no comment data {sum(f['no_comment_data'] for f in F)}")
    print("\nsamples:")
    for r in rows[:: max(1, len(rows) // 7)][:7]:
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

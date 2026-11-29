#!/usr/bin/env python3
"""
facebook_describe_posts.py

Mechanical describer for Facebook posts: builds a deterministic, no-model
description of WHAT each post is (status update, shared link, photo upload,
check-in, cross-post via Twitter/Instagram, ...) from the structure the raw
export already carries: the title line, attachments (media, external links,
places, events), tags, edit/backdate fields, and the post text's word count.

Why: most of the ~50k minted Facebook posts have no card, and ~8k have no
text at all. A text-less post should still be findable as "photo-only post,
tagged X" rather than something nobody can identify later (Carlos,
2026-11-28). Nothing here reads meaning into text; it only reports what the
export says. A model-written gist is a separate field, added by triage.

Output: Archive Index/facebook_post_descriptions.jsonl, one row per minted
Facebook post, keyed by source uid. The uid is derived exactly as
mint_source_uids.py derives it (full-record hash), so rows join to
source_uid_index.jsonl. Posts that were never minted (matched to a Day One
entry, Day One is their source of record) get no row.

Privacy: media upload IPs and exif data are never copied. External links are
reduced to their domain.

Usage:
    python3 "py scripts/facebook_describe_posts.py"            # dry run, report only
    python3 "py scripts/facebook_describe_posts.py" --apply    # write the sidecar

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
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for mint_source_uids
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "facebook_post_descriptions.jsonl"

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".gif", ".heic", ".webp", ".bmp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".avi", ".3gp", ".webm", ".mkv"}

# title tail (after "Carlos Deleon ") -> (kind slug, label). Checked in order.
KIND_RULES = [
    (r"^updated (his|her|their) status\.?$", "status_update", "status update"),
    (r"^shared a link to the group", "group_link", "link shared to a group"),
    (r"^shared a post to the group", "group_post", "post shared to a group"),
    (r"^shared a link\.?$", "shared_link", "shared link"),
    (r"^shared a post\.?$", "shared_post", "shared post"),
    (r"^shared a memory\.?$", "shared_memory", "shared memory"),
    (r"^shared a photo\.?$", "shared_photo", "shared photo"),
    (r"^shared a reel\.?$", "shared_reel", "shared reel"),
    (r"^shared a quote\.?$", "shared_quote", "shared quote"),
    (r"^added (a|\d+) new photos?( to .*)?\.?$", "photo_upload", "photo upload"),
    (r"^added (a|\d+) new videos?( to .*)?\.?$", "video_upload", "video upload"),
    (r"^added a photo and a video\.?$", "photo_video_upload", "photo and video upload"),
    (r"^shared an? (event|note|group|album|page|fundraiser|life event)( to .*)?\.?$", "shared_other", "shared item"),
    (r"^shared a (link|post|photo|album) to ", "shared_to_place", "item shared to a group or page"),
    (r"^wrote on .*profile", "profile_post", "post on someone's profile"),
    (r"^answered a question", "answered_question", "answered a question"),
    (r"^(is|was) (feeling|celebrating)", "feeling", "feeling or celebrating post"),
    (r"^posted something via (.+?)\.?$", "crosspost", "cross-post"),
    (r"^was (at|in) ", "check_in", "check-in"),
    (r"^was (traveling|watching|listening|reading|feeling|eating|drinking|playing|with)", "activity", "activity post"),
]
SHARED_FROM_RE = re.compile(r"^Shared from (.+?)\.?$", re.I)
SELF_NAME = "Carlos Deleon"


def fix_mojibake(s):
    """Facebook exports UTF-8 double-encoded as Latin-1; undo it for display strings only."""
    if not s:
        return s
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def classify_title(title):
    t = (title or "").strip()
    if not t:
        return "no_title", "post with no title", None
    tail = t[len(SELF_NAME):].strip() if t.startswith(SELF_NAME) else t
    m = SHARED_FROM_RE.match(tail)
    if m:
        return "crosspost", "cross-post", fix_mojibake(m.group(1))
    if tail == "" and t == SELF_NAME:
        return "bare_name_title", "post with only the author's name as title", None
    for pat, slug, label in KIND_RULES:
        m = re.match(pat, tail, re.I)
        if m:
            via = fix_mojibake(m.group(1)) if slug == "crosspost" and m.groups() else None
            if slug == "shared_other":
                label = "shared " + m.group(1).lower()
            return slug, label, via
    return "other", "other post", None


def domain(url):
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return None
    return host[4:] if host.startswith("www.") else (host or None)


def describe(item):
    """Return the facets dict and description string for one raw post record."""
    title = fix_mojibake(item.get("title") or "")
    kind, label, via = classify_title(item.get("title"))
    text = "".join(d.get("post", "") for d in item.get("data", []))
    words = len(text.split())

    photos = videos = other_media = 0
    albums, captions = [], 0
    links, link_names = [], []
    places, events = [], []
    attach_text_items = attach_text_words = 0
    attach_text_samples, empty_links = [], 0
    flags = []
    for a in item.get("attachments", []):
        for d in a.get("data", []):
            if "media" in d:
                m = d["media"]
                ext = Path((m.get("uri") or "").lower()).suffix
                if ext in PHOTO_EXT:
                    photos += 1
                elif ext in VIDEO_EXT:
                    videos += 1
                else:
                    other_media += 1
                if m.get("title"):
                    albums.append(fix_mojibake(m["title"]))
                if (m.get("description") or "").strip():
                    captions += 1
            if "external_context" in d:
                e = d["external_context"]
                dom = domain(e.get("url") or "")
                if not (e.get("url") or "").strip():
                    empty_links += 1
                if dom:
                    links.append(dom)
                if e.get("name"):
                    link_names.append(fix_mojibake(e["name"]))
                elif e.get("source"):
                    link_names.append(fix_mojibake(e["source"]))
            if "place" in d:
                p = d["place"]
                places.append({
                    "name": fix_mojibake(p.get("name")), "address": fix_mojibake(p.get("address")),
                    "latitude": (p.get("coordinate") or {}).get("latitude"),
                    "longitude": (p.get("coordinate") or {}).get("longitude"),
                })
            if "event" in d:
                events.append(fix_mojibake(d["event"].get("name")))
            if "text" in d:
                attach_text_items += 1
                attach_text_words += len((d["text"] or "").split())
                snippet = fix_mojibake((d["text"] or "").strip())
                if snippet and len(attach_text_samples) < 3:
                    attach_text_samples.append(snippet[:200])
            for k in ("life_event", "fun_fact", "fundraiser", "name"):
                if k in d and k not in flags:
                    flags.append(k)
    tags = [fix_mojibake(t.get("name")) for t in item.get("tags", []) if t.get("name")]
    backdated = any("backdated_timestamp" in d for d in item.get("data", []))
    edited = any("update_timestamp" in d for d in item.get("data", []))
    uniq = lambda xs: list(dict.fromkeys(x for x in xs if x))

    facets = {
        "title": title, "post_kind": kind, "via": via,
        "word_count": words, "has_text": words > 0,
        "photos": photos, "videos": videos, "other_media": other_media,
        "albums": uniq(albums), "media_with_caption": captions,
        "link_domains": uniq(links), "link_count": len(links), "link_names": uniq(link_names)[:3],
        "places": places, "events": uniq(events),
        "attachment_text_items": attach_text_items, "attachment_text_words": attach_text_words,
        "attachment_text_samples": attach_text_samples, "empty_link_attachments": empty_links,
        "tagged": uniq(tags), "backdated": backdated, "edited": edited,
        "special": flags,
    }

    parts = [label[0].upper() + label[1:] + (f" via {via}" if via else "")]
    parts[0] += ", with text" if words else ", no text"
    media_bits = []
    if photos:
        media_bits.append(f"{photos} photo" + ("s" if photos != 1 else ""))
    if videos:
        media_bits.append(f"{videos} video" + ("s" if videos != 1 else ""))
    if other_media:
        media_bits.append(f"{other_media} other media file" + ("s" if other_media != 1 else ""))
    if media_bits:
        s = " and ".join(media_bits)
        if facets["albums"]:
            s += " (album: " + ", ".join(facets["albums"][:2]) + ")"
        if captions:
            s += ", captioned"
        parts.append(s)
    if links:
        doms = uniq(links)
        s = f"link to {', '.join(doms[:3])}" + (f" and {len(doms) - 3} more" if len(doms) > 3 else "")
        parts.append(s)
    if places:
        pl = uniq([p["name"] for p in places])
        parts.append("place: " + "; ".join(pl[:2]))
    if events:
        parts.append("event: " + "; ".join(facets["events"][:2]))
    if empty_links and not links:
        parts.append("link attachment with no URL in the export")
    if attach_text_samples and not words:
        short = [t for t in attach_text_samples if len(t.split()) <= 15][:2]
        if short:
            parts.append("attachment text: " + "; ".join(f'"{t}"' for t in short))
    if flags:
        parts.append("also: " + ", ".join(flags))
    if tags:
        parts.append("tagged " + ", ".join(facets["tagged"][:5]) + (f" and {len(facets['tagged']) - 5} more" if len(facets["tagged"]) > 5 else ""))
    if backdated:
        parts.append("backdated")
    if not (words or media_bits or links or places or events or tags or attach_text_samples or flags or empty_links):
        parts.append("no attachments or tags in the export")
    return facets, ". ".join(parts) + "."


def iter_posts():
    for jf in sorted(msu.FACEBOOK_POSTS_DIR.glob("your_posts*.json")):
        arr = json.loads(jf.read_text(encoding="utf-8"))
        for i, item in enumerate(arr):
            yield jf.name, i, item


def uid_of(item):
    record_hash = msu.sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False))
    return msu.mint(f"facebook:sha256:{record_hash}")


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "facebook" and r.get("status") != "missing":
                minted.add(r["uid"])
    rows, not_minted, seen = [], 0, set()
    for fname, i, item in iter_posts():
        uid = uid_of(item)
        if uid not in minted:
            not_minted += 1
            continue
        if uid in seen:  # byte-identical record twice: the index already merged it into one row
            continue
        seen.add(uid)
        facets, desc = describe(item)
        ts = item["timestamp"]
        rows.append({
            "uid": uid, "corpus": "facebook", "item_type": "post",
            "date": datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat(),
            "description": desc, "facets": facets,
            "describer_version": DESCRIBER_VERSION,
            "locator": f"{fname}#{i}",
        })
    return rows, minted, not_minted


def main():
    ap = argparse.ArgumentParser(description="Mechanical Facebook post describer; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write facebook_post_descriptions.jsonl")
    args = ap.parse_args()
    rows, minted, not_minted = build()
    got = {r["uid"] for r in rows}
    print(f"posts described: {len(rows)}; minted FB post UIDs: {len(minted)}; "
          f"minted but not described: {len(minted - got)}; raw records not minted (Day One is source): {not_minted}")
    kinds = Counter(r["facets"]["post_kind"] for r in rows)
    print("\nkinds:", ", ".join(f"{k} {v}" for k, v in kinds.most_common()))
    notext = [r for r in rows if not r["facets"]["has_text"]]
    print(f"\nno post text: {len(notext)}")
    nt = Counter()
    for r in notext:
        f = r["facets"]
        if f["photos"] or f["videos"]:
            nt["has photo/video"] += 1
        elif f["link_count"]:
            nt["has link"] += 1
        elif f["places"]:
            nt["has place"] += 1
        elif f["events"]:
            nt["has event"] += 1
        elif f["attachment_text_items"]:
            nt["has attachment text only"] += 1
        else:
            nt["only title/tags"] += 1
    for k, v in nt.most_common():
        print(f"  {v:5d} {k}")
    other = [r for r in rows if r["facets"]["post_kind"] in ("other", "no_title")]
    print(f"\nkind 'other' or no title: {len(other)}")
    print("\nsamples (no-text):")
    for r in notext[:: max(1, len(notext) // 8)][:8]:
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

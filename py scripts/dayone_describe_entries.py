#!/usr/bin/env python3
"""
dayone_describe_entries.py

Mechanical describer for Day One entries: a deterministic, no-model description
of WHAT each entry is, built from the structure the export keeps: journal name,
creation date and time zone, photo / video / audio attachments, location,
weather, music, tags, activity (walking, steps), how the entry came in
(Email, import), and the text's markdown shape (image markers, links by domain,
headings, lists, block quotes, paragraphs, word count).

Sibling of facebook_describe_posts.py and lj_describe_posts.py (Carlos,
2026-11-28: every item gets at least a lightweight record that says what it
is). A model-written gist is a separate field, added by triage. Entry text is
never quoted or summarized here, only measured.

Only entries the unified UID index holds are described; the canonical export is
the one named by `DayOne/CURRENT_EXPORT.txt`. An entry present in two journals
is described once and lists both journals. Device names are not copied (only
the device type); no coordinates beyond the place names.

Output: Archive Index/dayone_entry_descriptions.jsonl, keyed by source uid
(derived as mint_source_uids.py derives it).

Usage:
    python3 "py scripts/dayone_describe_entries.py"            # dry run
    python3 "py scripts/dayone_describe_entries.py" --apply    # write the sidecar

Project: Personal Archaeology — Day One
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
from urllib.parse import unquote
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
from facebook_describe_posts import domain  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "dayone_entry_descriptions.jsonl"

MOMENT_RE = re.compile(r"!\[[^\]]*\]\(dayone-moment:/+[^)]*\)")
MEDIA_MARKER_RE = re.compile(r"\(dayone-moment:/+(video|audio|pdfAttachment)", re.I)
URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
HEAD_RE = re.compile(r"^\s{0,3}#{1,6}\s", re.M)
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S", re.M)
QUOTE_RE = re.compile(r"^\s*>", re.M)


def local_date(created, tz_name):
    """(UTC ISO string, local date, local time) of creationDate in the entry's own time zone."""
    try:
        dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return created, None, None
    try:
        loc = dt.astimezone(ZoneInfo(tz_name)) if tz_name else dt
    except Exception:
        loc = dt
    return dt.astimezone(timezone.utc).isoformat(), loc.date().isoformat(), loc.strftime("%H:%M")


def place_name(loc):
    if not loc:
        return None
    bits = [loc.get("placeName"), loc.get("localityName"), loc.get("administrativeArea")]
    out, seen = [], set()
    for b in bits:
        if b and b not in seen:
            out.append(b)
            seen.add(b)
    return ", ".join(out) or loc.get("country")


def describe(e, journals):
    text = e.get("text") or ""
    words = len(re.sub(r"[!\[\]()#*_>\\`-]", " ", MOMENT_RE.sub(" ", text)).split())
    paras = len([p for p in re.split(r"\n\s*\n", text) if p.strip()])
    urls = URL_RE.findall(text)
    doms = list(dict.fromkeys(d for d in (domain(u) for u in urls) if d))
    photos, videos, audios = e.get("photos") or [], e.get("videos") or [], e.get("audios") or []
    pdfs = e.get("pdfAttachments") or []
    markers = len(MOMENT_RE.findall(text)) + len(MEDIA_MARKER_RE.findall(text))
    created, ldate, ltime = local_date(e.get("creationDate"), e.get("timeZone"))
    weather = e.get("weather") or {}
    music = e.get("music") or {}
    act = e.get("userActivity") or {}
    place = place_name(e.get("location"))
    tags = [t for t in (e.get("tags") or []) if isinstance(t, str)]
    try:
        editing = round(float(e.get("editingTime") or 0))
    except (TypeError, ValueError):
        editing = 0
    facets = {
        "journals": journals, "created_utc": created, "local_date": ldate, "local_time": ltime,
        "time_zone": e.get("timeZone"), "is_all_day": str(e.get("isAllDay")) == "True",
        "word_count": words, "has_text": words > 0, "paragraphs": paras,
        "photos": len(photos), "photo_types": sorted({p.get("type") for p in photos if p.get("type")}),
        "videos": len(videos), "audios": len(audios), "pdfs": len(pdfs), "media_markers_in_text": markers,
        "link_domains": doms, "links": len(urls),
        "headings": len(HEAD_RE.findall(text)), "list_items": len(LIST_RE.findall(text)),
        "quote_lines": len(QUOTE_RE.findall(text)),
        "place": place,
        "weather": weather.get("conditionsDescription"),
        "temperature_c": round(weather["temperatureCelsius"], 1) if isinstance(weather.get("temperatureCelsius"), (int, float)) else None,
        "music": {k: music.get(k) for k in ("artist", "track", "album") if music.get(k)} or None,
        "activity": act.get("activityName"), "steps": act.get("stepCount"),
        "tags": tags, "source": e.get("sourceString"),
        "device_type": e.get("creationDeviceType"), "editing_seconds": editing,
        "starred": bool(e.get("starred")) and str(e.get("starred")) != "False",
        "pinned": bool(e.get("isPinned")) and str(e.get("isPinned")) != "False",
    }

    jn = " and ".join(f'"{j}"' for j in journals)
    p = [f"Entry in journal{'s' if len(journals) > 1 else ''} {jn}" + (", with text" if words else ", no text")]
    media = []
    if photos:
        media.append(f"{len(photos)} photo" + ("s" if len(photos) != 1 else ""))
    if videos:
        media.append(f"{len(videos)} video" + ("s" if len(videos) != 1 else ""))
    if audios:
        media.append(f"{len(audios)} audio recording" + ("s" if len(audios) != 1 else ""))
    if pdfs:
        media.append(f"{len(pdfs)} PDF" + ("s" if len(pdfs) != 1 else ""))
    if media:
        p.append(", ".join(media))
    elif markers:
        p.append(f"{markers} media marker" + ("s" if markers != 1 else "") + " in the text, attachment not listed in the export")
    elif not words:
        p.append("no text or attachments in the export")
    if doms:
        p.append(f"{len(urls)} link" + ("s" if len(urls) != 1 else "") + " to " + ", ".join(doms[:3]))
    shape = []
    if facets["headings"]:
        shape.append("headings")
    if facets["list_items"]:
        shape.append(f"{facets['list_items']} list items")
    if facets["quote_lines"]:
        shape.append("quoted lines")
    if shape:
        p.append("text has " + ", ".join(shape))
    if place:
        p.append(f"place: {place}")
    if facets["weather"]:
        t = facets["temperature_c"]
        p.append("weather: " + facets["weather"] + (f", {t}°C" if t is not None else ""))
    if facets["music"]:
        m = facets["music"]
        p.append("music: " + " - ".join(x for x in (m.get("artist"), m.get("track")) if x))
    if facets["activity"]:
        p.append(f"activity: {facets['activity']}" + (f", {facets['steps']} steps" if facets["steps"] else ""))
    if tags:
        p.append("tags: " + ", ".join(tags))
    if facets["source"]:
        p.append(f"came in via {facets['source']}")
    if facets["is_all_day"]:
        p.append("all-day entry")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "dayone" and r.get("status") != "missing":
                minted.add(r["uid"])
    current = (msu.RSD / "DayOne" / "CURRENT_EXPORT.txt").read_text().strip()
    export_dir = msu.RSD / "DayOne" / current
    first, journals = {}, {}
    for jf in sorted(export_dir.glob("*.json")):
        jname = unquote(jf.stem)
        for e in json.loads(jf.read_text(encoding="utf-8")).get("entries", []):
            u = e["uuid"]
            first.setdefault(u, (e, jf.name))
            journals.setdefault(u, [])
            if jname not in journals[u]:
                journals[u].append(jname)
    rows = []
    for u, (e, fname) in first.items():
        uid = msu.mint(f"dayone:{u}")
        if uid not in minted:
            continue
        facets, desc = describe(e, journals[u])
        rows.append({
            "uid": uid, "corpus": "dayone", "item_type": "entry",
            "date": facets["local_date"], "description": desc, "facets": facets,
            "describer_version": DESCRIBER_VERSION, "locator": f"DayOne/{current}/{fname}#{u}",
        })
    return rows, minted


def main():
    ap = argparse.ArgumentParser(description="Mechanical Day One entry describer; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write dayone_entry_descriptions.jsonl")
    args = ap.parse_args()
    rows, minted = build()
    got = {r["uid"] for r in rows}
    print(f"entries described: {len(rows)}; minted Day One UIDs: {len(minted)}; minted but not described: {len(minted - got)}")
    F = [r["facets"] for r in rows]
    print("journals:", dict(Counter(j for f in F for j in f["journals"])))
    print(f"no text {sum(not f['has_text'] for f in F)}; under 30 words {sum(f['word_count'] < 30 for f in F)}; "
          f"photos {sum(f['photos'] > 0 for f in F)}; videos {sum(f['videos'] > 0 for f in F)}; audio {sum(f['audios'] > 0 for f in F)}; "
          f"place {sum(bool(f['place']) for f in F)}; weather {sum(bool(f['weather']) for f in F)}; "
          f"music {sum(bool(f['music']) for f in F)}; tags {sum(bool(f['tags']) for f in F)}; "
          f"links {sum(f['links'] > 0 for f in F)}; in 2 journals {sum(len(f['journals']) > 1 for f in F)}")
    print("\nsamples:")
    notext = [r for r in rows if not r["facets"]["has_text"]]
    for r in rows[:: max(1, len(rows) // 6)][:6] + notext[:3]:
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

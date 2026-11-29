#!/usr/bin/env python3
"""
gkeep_describe_notes.py

Mechanical describer for Google Keep notes: a deterministic, no-model
description of WHAT each note is, built from the structure the Takeout HTML
keeps: the heading timestamp, pinned / archived / trashed icons, the note
colour, the title, whether the body is prose or a checklist (items, checked
count), audio and image attachments (an audio file name carries its recording
time), label chips, web-link chips, and the text's shape (paragraph breaks, links
by domain, word count).

Sibling of the Facebook, LiveJournal and Day One describers (Carlos,
2026-11-28: every item gets at least a lightweight record that says what it
is). A model-written gist is a separate field, added by triage. Note text is
never quoted or summarized here, only measured.

Byte-identical note files share one UID (as mint_source_uids.py merges them);
each is described once and lists all its file names.

Output: Archive Index/gkeep_note_descriptions.jsonl, keyed by source uid.

Usage:
    python3 "py scripts/gkeep_describe_notes.py"            # dry run
    python3 "py scripts/gkeep_describe_notes.py" --apply    # write the sidecar

Project: Personal Archaeology — Google Keep
Status: active (new 2026-11-28; dry-run default)
Needs: stdlib only
"""
import argparse
import html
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
from facebook_describe_posts import domain  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "gkeep_note_descriptions.jsonl"
GKEEP_DIR = msu.RSD / "GKeep" / "GKeep Text"

HEADING_RE = re.compile(r'<div class="heading">(.*?)</div>\s*(?:<div class="title">|<div class="content">)', re.S)
DATE_RE = re.compile(r"([A-Z][a-z]{2} \d{1,2}, \d{4}, \d{1,2}:\d{2}:\d{2})")
NOTE_RE = re.compile(r'<div class="note([^"]*)"')
TITLE_RE = re.compile(r'<div class="title">(.*?)</div>', re.S)
CONTENT_RE = re.compile(r'<div class="content">(.*?)</div>\s*(?:<div class="(?:attachments|chips)"|</div>\s*</body>)', re.S)
ITEM_RE = re.compile(r'<li class="listitem( checked)?">', re.S)
CHIP_LABEL_RE = re.compile(r'<span class="label-name">(.*?)</span>', re.S)
WEBLINK_RE = re.compile(r'<span class="chip annotation WEBLINK"><a [^>]*href="([^"]+)".*?<span class="annotation-text">(.*?)</span>', re.S)
AUDIO_RE = re.compile(r'<a class="audio" href="([^"]+)"')
IMG_RE = re.compile(r"<img\b", re.I)
URL_RE = re.compile(r"https?://[^\s<>\"']+")
TAG_RE = re.compile(r"<[^>]+>")


def plain(s):
    return html.unescape(TAG_RE.sub(" ", s.replace("<br>", "\n").replace("<br/>", "\n"))).replace(" ", " ")


def audio_time(href):
    m = re.match(r"(\d{13})\.", href)
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date().isoformat()


def describe(doc):
    body = doc[doc.find("<body>"):]
    hm = HEADING_RE.search(body)
    heading = hm.group(1) if hm else ""
    dm = DATE_RE.search(html.unescape(heading).replace(" ", " "))
    try:
        dt = datetime.strptime(dm.group(1), "%b %d, %Y, %I:%M:%S") if dm else None
        # the heading carries an AM/PM after a narrow no-break space
        ampm = re.search(r"(AM|PM)", html.unescape(heading))
        if dt and ampm:
            dt = datetime.strptime(dm.group(1) + " " + ampm.group(1), "%b %d, %Y, %I:%M:%S %p")
    except ValueError:
        dt = None
    note_cls = NOTE_RE.search(body)
    color = (note_cls.group(1).strip() if note_cls else "") or None
    tm = TITLE_RE.search(body)
    title = html.unescape(TAG_RE.sub("", tm.group(1))).strip() if tm else ""
    cm = CONTENT_RE.search(body)
    content = cm.group(1) if cm else ""
    items = ITEM_RE.findall(content)
    is_list = bool(items)
    text = plain(content)
    words = len(text.split())
    paras = len([p for p in re.split(r"\n\s*\n", text) if p.strip()])
    urls = URL_RE.findall(text)
    doms = list(dict.fromkeys(d for d in (domain(u) for u in urls) if d))
    labels = [html.unescape(x).strip() for x in CHIP_LABEL_RE.findall(body)]
    weblinks = [(u, html.unescape(t).strip()) for u, t in WEBLINK_RE.findall(body)]
    audios = AUDIO_RE.findall(body)
    imgs = len(IMG_RE.findall(body[body.find('class="attachments"'):])) if 'class="attachments"' in body else 0
    adates = sorted({d for d in (audio_time(a) for a in audios) if d})
    flags = {k: f'class="{k}"' in body for k in ("pinned", "archived", "trashed")}

    facets = {
        "title": title or None, "has_title": bool(title),
        "heading_date": dt.date().isoformat() if dt else None,
        "heading_time": dt.strftime("%H:%M") if dt else None,
        "color": color, "pinned": flags["pinned"], "archived": flags["archived"], "trashed": flags["trashed"],
        "kind": "checklist" if is_list else "text",
        "list_items": len(items), "list_items_checked": sum(bool(x) for x in items),
        "word_count": words, "has_text": words > 0, "paragraphs": paras,
        "link_domains": doms, "links_in_text": len(urls),
        "labels": labels, "weblink_chips": [{"domain": domain(u), "title": t} for u, t in weblinks],
        "audio_attachments": len(audios), "audio_recorded_dates": adates, "image_attachments": imgs,
    }

    kind = "Checklist" if is_list else "Note"
    p = [f'{kind} titled "{title}"' if title else f"Untitled {kind.lower()}"]
    p[0] += ", with text" if words else ", no text"
    if is_list:
        p.append(f"{len(items)} items, {facets['list_items_checked']} checked")
    att = []
    if audios:
        a = f"{len(audios)} audio recording" + ("s" if len(audios) != 1 else "")
        if adates:
            a += f" (recorded {adates[0]}" + (f" to {adates[-1]}" if adates[-1] != adates[0] else "") + ")"
        att.append(a)
    if imgs:
        att.append(f"{imgs} image" + ("s" if imgs != 1 else ""))
    if att:
        p.append(", ".join(att))
    if doms or weblinks:
        alld = list(dict.fromkeys(doms + [d for d in (domain(u) for u, _ in weblinks) if d]))
        p.append("links to " + ", ".join(alld[:3]) + (f" and {len(alld) - 3} more" if len(alld) > 3 else ""))
    if labels:
        p.append("labels: " + ", ".join(labels))
    st = [k for k, v in flags.items() if v]
    if st:
        p.append(", ".join(st))
    if color:
        p.append(f"colour {color.lower()}")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "gkeep" and r.get("status") != "missing":
                minted.add(r["uid"])
    docs, names = {}, {}
    for f in sorted(GKEEP_DIR.glob("*.html")):
        raw = f.read_bytes()
        uid = msu.mint(f"gkeep:sha256:{msu.sha256_bytes(raw)}")
        names.setdefault(uid, []).append(f.name)
        docs.setdefault(uid, raw.decode("utf-8", errors="replace"))
    rows = []
    for uid, doc in docs.items():
        if uid not in minted:
            continue
        facets, desc = describe(doc)
        facets["file_names"] = names[uid]
        rows.append({
            "uid": uid, "corpus": "gkeep", "item_type": "note", "date": facets["heading_date"],
            "description": desc, "facets": facets, "describer_version": DESCRIBER_VERSION,
            "locator": f"GKeep/GKeep Text/{names[uid][0]}",
        })
    return rows, minted


def main():
    ap = argparse.ArgumentParser(description="Mechanical Google Keep note describer; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write gkeep_note_descriptions.jsonl")
    args = ap.parse_args()
    rows, minted = build()
    got = {r["uid"] for r in rows}
    print(f"notes described: {len(rows)}; minted GKeep UIDs: {len(minted)}; minted but not described: {len(minted - got)}")
    F = [r["facets"] for r in rows]
    print(f"checklists {sum(f['kind'] == 'checklist' for f in F)}; no text {sum(not f['has_text'] for f in F)}; "
          f"under 30 words {sum(f['word_count'] < 30 for f in F)}; untitled {sum(not f['has_title'] for f in F)}; "
          f"no heading date {sum(f['heading_date'] is None for f in F)}")
    print(f"audio {sum(f['audio_attachments'] > 0 for f in F)}; images {sum(f['image_attachments'] > 0 for f in F)}; "
          f"labels {sum(bool(f['labels']) for f in F)}; weblink chips {sum(bool(f['weblink_chips']) for f in F)}; "
          f"pinned {sum(f['pinned'] for f in F)}; archived {sum(f['archived'] for f in F)}; trashed {sum(f['trashed'] for f in F)}")
    print("top labels:", Counter(l for f in F for l in f["labels"]).most_common(6))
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

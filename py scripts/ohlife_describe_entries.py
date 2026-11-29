#!/usr/bin/env python3
"""
ohlife_describe_entries.py

Mechanical describer for OhLife diary entries. The OhLife mbox holds two kinds
of messages: the daily prompt emails OhLife sent ("How did your day go?"), and
Carlos's replies, which are the diary entries. Per the standing rule (Carlos,
2026-11-28: always ignore content from other people) only Carlos's own replies
are described; the OhLife prompts are skipped and counted.

For each reply: the diary day (read from the prompt subject, "It's Tuesday,
Sep 9", with the year chosen so the weekday matches), when it was sent and how
many days late, whether it is a reply or a forward, the word count of what
Carlos wrote (cut before the quoted prompt or any forwarded text, so quoted or
forwarded words are never counted as his), paragraph count, links by domain,
and attachments. Entry text is never quoted or summarized here, only measured.

Output: Archive Index/ohlife_entry_descriptions.jsonl, keyed by source uid
(derived as mint_source_uids.py derives it). The sender address is never
copied.

Usage:
    python3 "py scripts/ohlife_describe_entries.py"            # dry run
    python3 "py scripts/ohlife_describe_entries.py" --apply    # write the sidecar

Project: Personal Archaeology — OhLife
Status: active (new 2026-11-28; dry-run default)
Needs: stdlib only
"""
import argparse
import html
import json
import mailbox
import re
import sys
from collections import Counter
from datetime import date
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
from facebook_describe_posts import domain  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "ohlife_entry_descriptions.jsonl"
MBOX_PATH = msu.RSD / "OhLife" / "OhLife.mbox"
CARLOS_ADDRESS = "carlosadeleon@gmail.com"  # matched only; never written to output

SUBJECT_DAY_RE = re.compile(r"It's (Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), ([A-Z][a-z]{2}) (\d{1,2})")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
CUT_RES = [
    re.compile(r"^On .{5,200}?wrote:\s*$", re.M | re.S),
    re.compile(r"^-{2,}\s*Forwarded message\s*-{2,}", re.M | re.I),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}", re.M | re.I),
    re.compile(r"^\s*>", re.M),
    re.compile(r"^Begin forwarded message", re.M | re.I),
]
URL_RE = re.compile(r"https?://[^\s<>\"')]+")


def entry_text(msg):
    """The text/plain body (or tag-stripped html), decoded."""
    parts = list(msg.walk()) if msg.is_multipart() else [msg]
    for want in ("text/plain", "text/html"):
        for p in parts:
            if p.get_content_type() == want:
                raw = p.get_payload(decode=True) or b""
                t = raw.decode(p.get_content_charset() or "utf-8", errors="replace")
                return re.sub(r"<[^>]+>", " ", html.unescape(t)) if want == "text/html" else t
    return ""


def own_text(full):
    """What Carlos wrote: everything before the first quoted-prompt or forwarded marker."""
    t = full.replace("\r\n", "\n")
    cut = len(t)
    for rx in CUT_RES:
        m = rx.search(t)
        if m:
            cut = min(cut, m.start())
    return t[:cut], cut < len(t)


def diary_day(subject, sent):
    """Date of the diary day from 'It's Tuesday, Sep 9' and the send date: pick the year
    (send year or the one before) whose weekday matches; None if the subject has no day."""
    m = SUBJECT_DAY_RE.search(subject or "")
    if not m or sent is None:
        return None
    wd, mon, day = WEEKDAYS.index(m.group(1)), MONTHS[m.group(2)], int(m.group(3))
    for yr in (sent.year, sent.year - 1, sent.year + 1):
        try:
            d = date(yr, mon, day)
        except ValueError:
            continue
        if d.weekday() == wd and -3 <= (sent.date() - d).days <= 366:
            return d
    return None


def describe(msg):
    subject = (msg.get("Subject") or "").strip()
    try:
        sent = parsedate_to_datetime(msg.get("Date", ""))
    except (TypeError, ValueError):
        sent = None
    own, cut_applied = own_text(entry_text(msg))
    words = len(own.split())
    paras = len([p for p in re.split(r"\n\s*\n", own) if p.strip()])
    urls = URL_RE.findall(own)
    doms = list(dict.fromkeys(d for d in (domain(u) for u in urls) if d))
    other_parts = [p.get_content_type() for p in (msg.walk() if msg.is_multipart() else [])
                   if not p.is_multipart() and p.get_content_type() not in ("text/plain", "text/html")]
    day = diary_day(subject, sent)
    late = (sent.date() - day).days if (sent and day) else None
    fwd = bool(re.match(r"\s*(Fwd?|FW):", subject, re.I))
    first = "first OhLife entry" in subject
    facets = {
        "diary_day": day.isoformat() if day else None,
        "sent": sent.isoformat() if sent else None,
        "days_after_diary_day": late, "forwarded": fwd, "first_entry_prompt": first,
        "word_count": words, "has_text": words > 0, "paragraphs": paras,
        "link_domains": doms, "links": len(urls),
        "quoted_or_forwarded_text_cut": cut_applied, "attachments": len(other_parts),
    }
    p = [("Forwarded OhLife message" if fwd else "OhLife diary entry") + (", with text" if words else ", no text of his own")]
    if day:
        p.append(f"for {day.isoformat()}" + (f", sent {late} day{'s' if late != 1 else ''} later" if late and late > 0 else ""))
    if first:
        p.append("reply to OhLife's first-entry prompt")
    if doms:
        p.append(f"{len(urls)} link" + ("s" if len(urls) != 1 else "") + " to " + ", ".join(doms[:3]))
    if other_parts:
        p.append(f"{len(other_parts)} attachment" + ("s" if len(other_parts) != 1 else ""))
    if cut_applied and fwd:
        p.append("forwarded text not counted")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "ohlife" and r.get("status") != "missing":
                minted.add(r["uid"])
    rows, skipped, seen = [], 0, set()
    for msg in mailbox.mbox(str(MBOX_PATH), factory=None, create=False):
        mid = (msg.get("Message-Id") or msg.get("Message-ID") or "").strip()
        if not mid:
            continue
        if parseaddr(msg.get("From") or "")[1].lower() != CARLOS_ADDRESS:
            skipped += 1
            continue
        uid = msu.mint(f"ohlife:{mid}")
        if uid not in minted or uid in seen:
            continue
        seen.add(uid)
        facets, desc = describe(msg)
        rows.append({
            "uid": uid, "corpus": "ohlife", "item_type": "message",
            "date": facets["diary_day"] or (facets["sent"] or "")[:10] or None,
            "description": desc, "facets": facets, "describer_version": DESCRIBER_VERSION,
            "locator": "OhLife/OhLife.mbox",
        })
    return rows, skipped, minted


def main():
    ap = argparse.ArgumentParser(description="Describe Carlos's own OhLife entries; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write ohlife_entry_descriptions.jsonl")
    args = ap.parse_args()
    rows, skipped, minted = build()
    F = [r["facets"] for r in rows]
    print(f"Carlos entries described: {len(rows)}; OhLife prompt messages ignored: {skipped}; minted OhLife UIDs: {len(minted)}")
    print(f"no diary day parsed {sum(f['diary_day'] is None for f in F)}; forwarded {sum(f['forwarded'] for f in F)}; "
          f"no text of his own {sum(not f['has_text'] for f in F)}; under 30 words {sum(f['word_count'] < 30 for f in F)}; "
          f"with links {sum(f['links'] > 0 for f in F)}; sent late (>0 days) {sum((f['days_after_diary_day'] or 0) > 0 for f in F)}")
    dd = sorted(f["diary_day"] for f in F if f["diary_day"])
    print("diary days:", dd[0], "to", dd[-1])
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

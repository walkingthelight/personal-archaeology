#!/usr/bin/env python3
"""
mailbox_describe_messages.py

Mechanical describer for Carlos's own sent email in the consolidated mail
archive (`OhLife/MBOX_Work/archive/mail_archive.sqlite3`, corpus `mailbox`).
Everyone else's email is ignored (Carlos, 2026-11-28: always ignore content
from other people): newsletters, LiveJournal notifications, list traffic and
mail from other people are skipped and counted. A message counts as Carlos's
only when its sender address is one of his own addresses (CARLOS_ADDRESSES).
Two sender addresses that might be his but cannot be confirmed from the data
(AMBIGUOUS_ADDRESSES) are skipped and listed in the report for Carlos to
confirm; a YouSendIt delivery notice is a system message and is skipped.

Per message: date, new message versus reply versus forward (from the subject
prefix and in-reply-to; the subject text itself is not copied, because it is
often someone else's), recipient count and display names as written (never
addresses), word count of only what Carlos wrote (cut before any quoted reply,
"Original Message" block or forwarded header, so quoted or forwarded words are
never counted as his), paragraph count, links by domain, and attachments by
type. Body text is never quoted or summarized here, only measured.

Output: Archive Index/mailbox_message_descriptions.jsonl, keyed by source uid
(derived as mint_source_uids.py derives it). Sender and recipient addresses
are never copied.

Usage:
    python3 "py scripts/mailbox_describe_messages.py"            # dry run
    python3 "py scripts/mailbox_describe_messages.py" --apply    # write the sidecar

Project: Personal Archaeology — Mailbox
Status: active (new 2026-11-28; dry-run default)
Needs: stdlib only
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from email.utils import getaddresses
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # for sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
from facebook_describe_posts import domain  # noqa: E402

DESCRIBER_VERSION = "1"
OUT_PATH = paths.ARCHIVE_INDEX / "mailbox_message_descriptions.jsonl"
DB_PATH = msu.RSD / "OhLife" / "MBOX_Work" / "archive" / "mail_archive.sqlite3"

# Carlos's own sender addresses (the display name "Carlos"/"Carlos Deleon" appears with each).
CARLOS_ADDRESSES = {
    "paladincub@rcn.com", "paladincub@gmail.com", "c-deleon@northwestern.edu",
    "cdeleon@expressvisa.com", "cad875@lulu.acns.nwu.edu", "carlosadeleon@gmail.com",
    "carlos.deleon@abnamro.com", "paladincub21@pm.sprint.com",  # confirmed his by Carlos, 2026-11-28
}
# Addresses that might be his but cannot be confirmed from the data (none at present).
AMBIGUOUS_ADDRESSES = set()
# Attachment types that usually hold the writing itself (a letter or document sent as a file):
# flagged as worth looking at when the Mailbox source is catalogued (Carlos, 2026-11-28).
TEXT_LIKE_TYPES = {"application/rtf", "text/rtf", "text/plain", "application/pdf", "application/msword",
                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                   "application/vnd.oasis.opendocument.text", "text/html"}

CUT_RES = [
    re.compile(r"^On .{5,200}?wrote:\s*$", re.M | re.S),
    re.compile(r"^-{2,}\s*(Forwarded message|Original Message)\s*-{2,}", re.M | re.I),
    re.compile(r"^Begin forwarded message", re.M | re.I),
    re.compile(r"^_{8,}\s*$", re.M),
    re.compile(r"^From:[^\n]*\n(?:Sent|Date|To):", re.M),
    re.compile(r"^\s*>", re.M),
]
URL_RE = re.compile(r"https?://[^\s<>\"')]+")
PREFIX_RE = re.compile(r"^\s*((?:re|fwd?)\s*:\s*)+", re.I)


def own_text(body):
    t = (body or "").replace("\r\n", "\n")
    cut = len(t)
    for rx in CUT_RES:
        m = rx.search(t)
        if m:
            cut = min(cut, m.start())
    return t[:cut], cut < len(t)


def names_only(header):
    """Display names as written; addresses are dropped."""
    out = []
    for name, addr in getaddresses([header or ""]):
        name = (name or "").strip().strip('"')
        if name and "@" not in name:
            out.append(name)
    return out


def describe(row, attachments):
    subject = row["subject"] or ""
    pm = PREFIX_RE.match(subject)
    prefix = (pm.group(0).lower() if pm else "")
    forwarded = bool(re.search(r"\bfwd?\s*:", prefix))
    reply = bool(re.search(r"\bre\s*:", prefix)) or (row["in_reply_to"] not in (None, "", "None"))
    own, cut = own_text(row["body_text"])
    words = len(own.split())
    paras = len([p for p in re.split(r"\n\s*\n", own) if p.strip()])
    urls = URL_RE.findall(own)
    doms = list(dict.fromkeys(d for d in (domain(u) for u in urls) if d))
    to = getaddresses([row["to_addrs"] or ""])
    cc = getaddresses([row["cc_addrs"] or ""])
    to_names = names_only(row["to_addrs"])
    text_atts = sum(1 for a in attachments if (a["mime_type"] or "").lower() in TEXT_LIKE_TYPES)
    types = Counter((a["mime_type"] or "unknown").split("/")[0] + "/" + (a["mime_type"] or "unknown").split("/")[-1]
                    for a in attachments)
    facets = {
        "kind": "forward" if forwarded else "reply" if reply else "new",
        "word_count": words, "has_text": words > 0, "paragraphs": paras,
        "quoted_or_forwarded_text_cut": cut,
        "link_domains": doms, "links": len(urls),
        "recipients_to": len([a for _, a in to if a]), "recipients_cc": len([a for _, a in cc if a]),
        "recipient_names": to_names[:5],
        "attachments": len(attachments), "attachment_types": dict(types),
        "text_attachments": text_atts, "worth_looking_at": text_atts > 0,
        "date": row["date"],
    }
    label = {"forward": "Forwarded email", "reply": "Reply email", "new": "New email"}[facets["kind"]]
    p = [f"{label} sent by Carlos" + (", with text" if words else ", no text of his own")]
    if facets["recipients_to"] or facets["recipients_cc"]:
        r = f"to {facets['recipients_to']} recipient" + ("s" if facets["recipients_to"] != 1 else "")
        if to_names:
            r += " (" + ", ".join(to_names[:3]) + (" and more" if len(to_names) > 3 else "") + ")"
        if facets["recipients_cc"]:
            r += f", {facets['recipients_cc']} cc"
        p.append(r)
    if doms:
        p.append(f"{len(urls)} link" + ("s" if len(urls) != 1 else "") + " to " + ", ".join(doms[:3]))
    if attachments:
        p.append(f"{len(attachments)} attachment" + ("s" if len(attachments) != 1 else "")
                 + " (" + ", ".join(sorted(types)[:3]) + ")")
    if text_atts:
        p.append(f"{text_atts} text-like attachment" + ("s" if text_atts != 1 else "") + " (worth looking at when cataloguing)")
    if cut and (forwarded or reply):
        p.append("quoted or forwarded text not counted")
    return facets, ". ".join(p) + "."


def build():
    minted = set()
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] == "mailbox" and r.get("status") != "missing":
                minted.add(r["uid"])
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    att = {}
    for a in con.execute("SELECT message_id, mime_type FROM attachments"):
        att.setdefault(a["message_id"], []).append(a)
    rows, skipped, ambiguous = [], 0, Counter()
    for r in con.execute("SELECT * FROM messages"):
        addr = (r["from_addr"] or "").strip().lower()
        if addr in AMBIGUOUS_ADDRESSES:
            ambiguous[addr] += 1
            continue
        if addr not in CARLOS_ADDRESSES:
            skipped += 1
            continue
        mid = (r["message_id"] or "").strip()
        uid = msu.mint(f"mailbox:{mid}" if mid else f"mailbox:sha256:{r['content_hash']}")
        if uid not in minted:
            continue
        facets, desc = describe(r, att.get(r["id"], []))
        rows.append({
            "uid": uid, "corpus": "mailbox", "item_type": "message",
            "date": (r["date"] or "")[:10] or None, "description": desc, "facets": facets,
            "describer_version": DESCRIBER_VERSION, "locator": r["eml_path"],
        })
    con.close()
    return rows, skipped, ambiguous, minted


def main():
    ap = argparse.ArgumentParser(description="Describe Carlos's own sent email; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write mailbox_message_descriptions.jsonl")
    args = ap.parse_args()
    rows, skipped, ambiguous, minted = build()
    F = [r["facets"] for r in rows]
    print(f"Carlos messages described: {len(rows)}; other people's mail ignored: {skipped}; "
          f"ambiguous senders skipped: {dict(ambiguous)}; minted mailbox UIDs: {len(minted)}")
    print("kinds:", dict(Counter(f["kind"] for f in F)))
    print(f"no text of his own {sum(not f['has_text'] for f in F)}; under 30 words {sum(f['word_count'] < 30 for f in F)}; "
          f"with attachments {sum(f['attachments'] > 0 for f in F)}; worth looking at (text attachments) {sum(f['worth_looking_at'] for f in F)}; with links {sum(f['links'] > 0 for f in F)}")
    ds = sorted(r["date"] for r in rows if r["date"])
    print("dates:", ds[0], "to", ds[-1])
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

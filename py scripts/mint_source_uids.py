#!/usr/bin/env python3
"""
mint_source_uids.py

Per `Unified UID Scheme -- Spec for Code.md`: mints one uniform-format UID
for every raw source item across every in-scope corpus, so card-to-source
linking never again has to special-case incompatible native id formats
(LiveJournal's int post_id vs. Day One's hex uuid vs. a bare filename).

UIDs are uuid5(NAMESPACE, anchor) -- deterministic. Re-running this script
after Carlos adds more material to an already-covered corpus reproduces
every existing UID exactly and only adds rows for genuinely new items; no
state file to lose, nothing to keep in sync by hand.

Corpora covered (see the spec for why each anchor was chosen):
  dayone      -- entry uuid                       (native id)
  livejournal -- post jitemid / comment (jitemid, id)  (native id)
  ohlife      -- mbox Message-Id header            (native id)
  mailbox     -- sqlite message_id, else its own content_hash column
  gkeep       -- sha256 of raw .html bytes         (no native id)
  writings    -- sha256 of raw file bytes          (no native id -- also
                 covers the former Paladincub_Cubtop content, now folded
                 into Writings/paladincub/ and Writings/_Porn/cubtop/)
  vlog        -- sha256 of raw .txt bytes          (no native id; read from
                 Raw Source Data/Vlog Transcripts/Validated Transcripts/)
  nonvlog     -- sha256 of raw .txt bytes          (no native id; spoken-word
                 transcripts that are not vlogs -- phone recordings, talks,
                 phone calls, walk-and-talks -- read from `Raw Source Data/
                 non-vlog transcripts/`. Journaling material, added 2026-11-28.
                 Zero-byte files are skipped (nothing to catalogue); byte-
                 identical copies merge into one UID with several locators.)
  misc        -- sha256 of raw file bytes          (no native id -- one-off
                 sources that don't fit an existing corpus: idea briefs and
                 companion documents. Single folder `Raw Source Data/Misc Items/`;
                 the UID depends only on the bytes, not the folder.)
  facebook    -- sha256 of the full raw post record (timestamp/data/
                 attachments/title), canonical-JSON serialized -- no native
                 id, and unlike gkeep/writings/vlog this isn't one-file-per-
                 item (53k posts share 6 JSON files), so the anchor can't be
                 a raw-file hash: a full-record hash is the mechanical
                 equivalent. `content_hash` is separately the sha256 of just
                 the joined post text (raw, NOT mojibake-corrected -- see
                 below), matching `dayone_facebook_duplicates.jsonl`'s own
                 hash convention so the two stay cross-referenceable.
                 Excludes posts already represented via a Day One card/entry
                 per that registry (matched on content_hash + timestamp,
                 built 2026-09-19) -- those keep their Day One-anchored UID
                 as the source of record; Facebook only mints an identity
                 for posts not already collected that way.
                 Known encoding bug confirmed present in this export:
                 classic Facebook mojibake (UTF-8 double-encoded as
                 Latin-1, e.g. "jÃ¤ger" for "jäger"). Left uncorrected here
                 deliberately -- identity anchoring on raw bytes needs no
                 interpretation, same principle as hashing a raw .docx's
                 bytes without extracting its text first. Fixing the
                 encoding is a Cataloguing-time text-extraction concern.
  facebook_comment -- per `Facebook Comments Extraction + Population
                 Pruning -- Spec for Code.md` (2026-09-19). Same anchor
                 style as facebook (full-record canonical-JSON hash, no
                 native id, not one-file-per-item). A separate corpus name
                 (not folded into `facebook`) so the two populations stay
                 independently queryable -- comments have a different
                 population-rule shape (word-count floors depend on whose
                 post/comment is being responded to) and, per the spec, a
                 wider title-parse taxonomy than originally anticipated
                 (see `comment_target` below) that hasn't been fully
                 resolved into Bucket A/B/C population rules yet -- that's
                 a Desktop decision, reported and paused on rather than
                 guessed at (see Project Log 2026-09-19).
                 Every entry gets an identity row, even the 154 with no
                 captured text (`data` absent) -- identity is permanent,
                 population/pruning decisions are a separate downstream
                 layer, same principle as facebook's zero-text posts.
                 `comment_target` classifies each entry from its `title`
                 string: own_post / other_post / generic_post (target
                 exists but Facebook didn't name it) / ambiguous_bare (bare
                 "commented." -- spec's anticipated ambiguous case) /
                 reply_own_comment / reply_other_comment /
                 reply_generic_comment (all three: a reply nested under a
                 comment, not directly on a post -- not anticipated by the
                 spec's original 3-pattern scheme, found scanning the full
                 9,974-entry file rather than the spec's 4-entry manual
                 sample) / recommendation (Facebook's separate
                 "recommended X to Y" local-business-recommendation
                 activity type, bundled into this same file but not a
                 comment-on-a-post at all) / unrecognized.

Output: Archive/Archive Index/source_uid_index.jsonl
  one row per unique UID: {uid, corpus, item_type, native_ids, content_hash,
  locators, date[, comment_target]}. The index is rebuilt from disk on --apply
  (after a dated .bak of the previous one), but rows whose item is no longer on
  disk are KEPT, marked "status": "missing", so a card's source-uid never
  resolves to nothing.

Lineage (hash-anchored corpora only: writings, gkeep, vlog, misc): those UIDs
are sha256 of the file's bytes, so editing a file gives it a new UID. When a
previously indexed UID is no longer on disk AND a new UID appears at the same
locator, the pair is written to Archive/Archive Index/source_uid_lineage.jsonl
as {old_uid, new_uid, locator, status: "proposed", ...}. Nothing is linked
automatically: a person confirms or rejects each proposal. Vlog also pairs by the
recording's date+time in the filename (a replaced transcript sits at a different path); a name with no time reads as 0001.
Vlog entries excluded from the archive on 2026-10-14 (VLOG_EXCLUDED_KEYS, lyrics only) are
kept as missing with a `missing_reason`. Other renamed or copied files have a different
locator and are not detected here; record those by hand (--link-lineage).

Usage:
    python3 mint_source_uids.py                          # dry run: report only
    python3 mint_source_uids.py --apply                  # write index + lineage proposals
    python3 mint_source_uids.py --confirm-lineage NEW_UID
    python3 mint_source_uids.py --reject-lineage  NEW_UID
    python3 mint_source_uids.py --link-lineage OLD_UID NEW_UID   # manual link (e.g. renamed copy)

Status: active

Project: Personal Archaeology — identity/registry infra
Needs: stdlib only
"""

import argparse
import hashlib
import json
import mailbox
import re
import sys
import sqlite3
import shutil
import uuid
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

# Minted once (uuid.uuid4()) and fixed forever -- never regenerate this.
UID_NAMESPACE = uuid.UUID("d3b8a4c2-6f1e-4a9d-9c3b-7e2f5a1d8b6c")

ARCHAEOLOGY = paths.ARCHAEOLOGY
RSD = paths.RAW_SOURCE_DATA
OUT_PATH = paths.SOURCE_UID_INDEX
LINEAGE_PATH = paths.SOURCE_UID_LINEAGE
HASH_ANCHORED = {"writings", "gkeep", "vlog", "misc", "nonvlog"}  # no native id: UID = sha256 of bytes
DAYONE_FB_DUPLICATES = paths.DAYONE_FACEBOOK_DUPLICATES

VLOG_EXCLUDED_NAMES = {"duplicate_hashes.txt", "duplicate_files.txt", "proofread_hashes.txt"}
VLOG_KEY_RE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2}) (\d{2})\.?(\d{2})")
VLOG_DATE_RE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})")
# Recordings excluded from the archive in the 2026-10-14 vlog validation (lyrics only, no personal
# text). Their UIDs stay in the index, marked missing with this reason, never deleted.
VLOG_EXCLUDED_KEYS = {
    ("2023.02.13", "2152"), ("2023.11.02", "1838"), ("2024.03.26", "1253"),
}

FACEBOOK_POSTS_DIR = (
    RSD / "Facebook Data" / "FB Export 2026.09.19"
    / "facebook-paladincub-2026-09-19-6VhW6RBO" / "your_facebook_activity" / "posts"
)
FACEBOOK_COMMENTS_PATH = (
    RSD / "Facebook Data" / "FB Export 2026.09.19"
    / "facebook-paladincub-2026-09-19-6VhW6RBO" / "your_facebook_activity"
    / "comments_and_reactions" / "comments.json"
)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_text(s):
    return sha256_bytes((s or "").encode("utf-8", errors="replace"))


def mint(anchor):
    return str(uuid.uuid5(UID_NAMESPACE, anchor))


def row(corpus, item_type, native_id, content_hash, locator, anchor, date=None):
    return {
        "uid": mint(anchor),
        "corpus": corpus,
        "item_type": item_type,
        "native_id": native_id,
        "content_hash": content_hash,
        "locator": locator,
        "date": date,
    }


def mint_dayone():
    dayone_dir = RSD / "DayOne"
    current = (dayone_dir / "CURRENT_EXPORT.txt").read_text().strip()
    export_dir = dayone_dir / current
    rows = []
    for jf in sorted(export_dir.glob("*.json")):
        data = json.loads(jf.read_text(encoding="utf-8"))
        for e in data.get("entries", []):
            u = e["uuid"]
            rows.append(row(
                "dayone", "entry", u, sha256_text(e.get("text", "")),
                f"DayOne/{current}/{jf.name}#{u}", f"dayone:{u}",
            ))
    return rows


def mint_livejournal():
    lj = RSD / "LiveJournal" / "export"
    rows = []
    for pf in sorted((lj / "posts-json").glob("*.json")):
        if pf.name == "all.json":
            continue  # redundant combined dump of every individual post file
        d = json.loads(pf.read_text(encoding="utf-8"))
        pid = d["id"]
        post = d.get("post") or {}
        text = post.get("plain_text") or post.get("raw_html") or ""
        rows.append(row(
            "livejournal", "post", str(pid), sha256_text(text),
            f"LiveJournal/export/posts-json/{pf.name}",
            f"livejournal:post:{pid}",
        ))
    comments = json.loads((lj / "comments-json" / "all.json").read_text(encoding="utf-8"))

    def walk(items):
        for c in items:
            jitemid, cid = c["jitemid"], c["id"]
            native = f"{jitemid}:{cid}"
            rows.append(row(
                "livejournal", "comment", native, sha256_text(c.get("body", "")),
                "LiveJournal/export/comments-json/all.json",
                f"livejournal:comment:{jitemid}:{cid}",
            ))
            if c.get("children"):
                walk(c["children"])

    walk(comments)
    return rows


def mint_ohlife():
    mb = mailbox.mbox(str(RSD / "OhLife" / "OhLife.mbox"), factory=None, create=False)
    rows = []
    for msg in mb:
        mid = (msg.get("Message-Id") or msg.get("Message-ID") or "").strip()
        if not mid:
            continue
        body = msg.get_payload(decode=True) if not msg.is_multipart() else b""
        if not body:
            for part in msg.walk() if msg.is_multipart() else []:
                if part.get_content_type() == "text/plain":
                    body = part.get_payload(decode=True) or b""
                    break
        date_str = None
        try:
            dt = parsedate_to_datetime(msg.get("Date", ""))
            if dt:
                date_str = dt.date().isoformat()
        except (TypeError, ValueError):
            pass
        rows.append(row(
            "ohlife", "message", mid, sha256_bytes(body or b""),
            "OhLife/OhLife.mbox", f"ohlife:{mid}", date=date_str,
        ))
    return rows


def mint_mailbox():
    db_path = RSD / "OhLife" / "MBOX_Work" / "archive" / "mail_archive.sqlite3"
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    rows = []
    for r in con.execute("SELECT message_id, content_hash, eml_path FROM messages"):
        mid = (r["message_id"] or "").strip()
        chash = r["content_hash"]
        anchor = f"mailbox:{mid}" if mid else f"mailbox:sha256:{chash}"
        locator = r["eml_path"] or f"sqlite:mail_archive.sqlite3:messages.content_hash={chash}"
        rows.append(row(
            "mailbox", "message", mid or None, chash, locator, anchor,
        ))
    con.close()
    return rows


def mint_gkeep():
    rows = []
    for f in sorted((RSD / "GKeep" / "GKeep Text").glob("*.html")):
        h = sha256_bytes(f.read_bytes())
        rel = f"GKeep/GKeep Text/{f.name}"
        rows.append(row("gkeep", "note", None, h, rel, f"gkeep:sha256:{h}"))
    return rows


def mint_writings():
    rows = []
    base = RSD / "Writings"
    for f in sorted(base.rglob("*")):
        if not f.is_file() or f.name == ".DS_Store":
            continue
        h = sha256_bytes(f.read_bytes())
        rel = f"Writings/{f.relative_to(base)}"
        rows.append(row("writings", "file", None, h, rel, f"writings:sha256:{h}"))
    return rows


def vlog_key(name):
    """(YYYY.MM.DD, HHMM) from a vlog filename ('P_2025.03.02 0944 Current.txt',
    '2022.04.17 22.33 Current.txt'), or None. Used to pair a replaced transcript with
    the one it replaced when the paths differ."""
    m = VLOG_KEY_RE.search(name)
    if m:
        return (f"{m[1]}.{m[2]}.{m[3]}", m[4] + m[5])
    m = VLOG_DATE_RE.search(name)  # no time in the name: 0001, "no timestamp" (Carlos)
    return (f"{m[1]}.{m[2]}.{m[3]}", "0001") if m else None


def mint_vlog():
    rows = []
    base = RSD / "Vlog Transcripts" / "Validated Transcripts"
    for f in sorted(base.rglob("*.txt")):
        if f.name in VLOG_EXCLUDED_NAMES:
            continue
        h = sha256_bytes(f.read_bytes())
        rel = f"Vlog Transcripts/Validated Transcripts/{f.relative_to(base)}"
        rows.append(row("vlog", "transcript", None, h, rel, f"vlog:sha256:{h}"))
    return rows


def mint_nonvlog():
    rows = []
    base = RSD / "non-vlog transcripts"
    vlog_hashes = {r["content_hash"] for r in mint_vlog()}
    for f in sorted(base.rglob("*.txt")):
        b = f.read_bytes()
        if not b:  # zero-byte file: no content, nothing to identify
            continue
        h = sha256_bytes(b)
        if h in vlog_hashes:  # byte-identical to a vlog transcript: that one is the record
            print(f"  nonvlog: skipped (byte-identical to a vlog transcript): {f.name}")
            continue
        rel = f"non-vlog transcripts/{f.relative_to(base)}"
        rows.append(row("nonvlog", "transcript", None, h, rel, f"nonvlog:sha256:{h}"))
    return rows


def mint_misc():
    # Single folder "Misc Items" (the earlier "Misc" folder was merged into it
    # 2026-09-30; anchor is sha256 of bytes, so the move changed only the
    # locator string, never a UID).
    rows = []
    base = RSD / "Misc Items"
    for f in sorted(base.rglob("*")):
        if not f.is_file() or f.name == ".DS_Store":
            continue
        h = sha256_bytes(f.read_bytes())
        rel = f"Misc Items/{f.relative_to(base)}"
        rows.append(row("misc", "file", None, h, rel, f"misc:sha256:{h}"))
    return rows


def load_already_collected_fb_keys():
    """(content_hash, unix_timestamp) pairs for posts already represented in
    the archive via a matched Day One entry -- see dayone_facebook_duplicates
    .jsonl (built 2026-09-19). Matching on the pair, not content_hash alone,
    matters: a handful of posts were reposted verbatim at a different time,
    and content_hash alone over-excludes those genuinely-distinct posts."""
    keys = set()
    for line in DAYONE_FB_DUPLICATES.open(encoding="utf-8"):
        r = json.loads(line)
        ts = int(datetime.fromisoformat(r["facebook_date"]).timestamp())
        keys.add((r["facebook_content_hash"], ts))
    return keys


def mint_facebook():
    already_collected = load_already_collected_fb_keys()
    rows = []
    skipped = 0
    for jf in sorted(FACEBOOK_POSTS_DIR.glob("your_posts*.json")):
        arr = json.loads(jf.read_text(encoding="utf-8"))
        for i, item in enumerate(arr):
            text = "".join(d.get("post", "") for d in item.get("data", []))
            text_hash = sha256_text(text)
            ts = item["timestamp"]
            if (text_hash, ts) in already_collected:
                skipped += 1
                continue
            record_hash = sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False))
            date_str = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
            rows.append(row(
                "facebook", "post", None, text_hash,
                f"Facebook Data/FB Export 2026.09.19/facebook-paladincub-2026-09-19-6VhW6RBO/"
                f"your_facebook_activity/posts/{jf.name}#{i}",
                f"facebook:sha256:{record_hash}", date=date_str,
            ))
    print(f"  facebook: {skipped} already collected via Day One (skipped)")
    return rows


COMMENT_TITLE_PATTERNS = [
    ("own_post", re.compile(r"^Carlos Deleon commented on (his|her|their) own (post|photo|video|status|note|link|reel|story)\.$")),
    ("other_post", re.compile(r"^Carlos Deleon commented on (.+?)'s (post|photo|video|status|note|link|reel|story)\.$")),
    ("generic_post", re.compile(r"^Carlos Deleon commented on a (post|photo|video|status|note|link|reel|story)\.$")),
    ("ambiguous_bare", re.compile(r"^Carlos Deleon commented\.$")),
    ("reply_own_comment", re.compile(r"^Carlos Deleon replied to (his|her|their) own comment\.$")),
    ("reply_other_comment", re.compile(r"^Carlos Deleon replied to (.+?)'s comment\.$")),
    ("reply_generic_comment", re.compile(r"^Carlos Deleon replied to a comment\.$")),
    ("recommendation", re.compile(r"^Carlos Deleon (recommended .+? to .+?|replied to .+?'s recommendation.*)\.$")),
]


def classify_comment_target(title):
    for name, rx in COMMENT_TITLE_PATTERNS:
        if rx.match(title or ""):
            return name
    return "unrecognized"


def mint_facebook_comments():
    data = json.loads(FACEBOOK_COMMENTS_PATH.read_text(encoding="utf-8"))
    rows = []
    author_mismatches = []
    for i, item in enumerate(data["comments_v2"]):
        title = item.get("title", "")
        target = classify_comment_target(title)
        comment_texts = []
        for d in item.get("data") or []:
            c = d.get("comment") or {}
            if c.get("author") and c["author"] != "Carlos Deleon":
                author_mismatches.append((title, c["author"]))
            comment_texts.append(c.get("comment", ""))
        text = "".join(comment_texts)
        record_hash = sha256_text(json.dumps(item, sort_keys=True, ensure_ascii=False))
        date_str = datetime.fromtimestamp(item["timestamp"], tz=timezone.utc).date().isoformat()
        r = row(
            "facebook_comment", "comment", None, sha256_text(text),
            f"Facebook Data/FB Export 2026.09.19/facebook-paladincub-2026-09-19-6VhW6RBO/"
            f"your_facebook_activity/comments_and_reactions/comments.json#{i}",
            f"facebook_comment:sha256:{record_hash}", date=date_str,
        )
        r["comment_target"] = target
        rows.append(r)
    if author_mismatches:
        print(f"  facebook_comment: WARNING {len(author_mismatches)} entries with non-Carlos author:")
        for title, author in author_mismatches[:10]:
            print(f"    {author!r} in {title!r}")
    else:
        print(f"  facebook_comment: verified all {len(rows)} entries authored by Carlos Deleon")
    return rows


def main():
    builders = [
        ("dayone", mint_dayone), ("livejournal", mint_livejournal),
        ("ohlife", mint_ohlife), ("mailbox", mint_mailbox),
        ("gkeep", mint_gkeep), ("writings", mint_writings),
        ("vlog", mint_vlog), ("nonvlog", mint_nonvlog), ("misc", mint_misc),
        ("facebook", mint_facebook), ("facebook_comment", mint_facebook_comments),
    ]
    all_rows = []
    for name, fn in builders:
        rows = fn()
        print(f"  {name}: {len(rows)} items")
        all_rows.extend(rows)

    # Merge rows that minted the same UID (two locators, one anchor -- either
    # a genuine byte-identical duplicate file, or in one observed Day One
    # case, the same entry uuid present in two different journal exports)
    # into a single row with a locators list, so the index has exactly one
    # row per unique UID and nothing silently overwrites anything on lookup.
    merged = {}
    for r in all_rows:
        u = r["uid"]
        if u not in merged:
            merged[u] = {
                "uid": u, "corpus": r["corpus"], "item_type": r["item_type"],
                "native_ids": [], "content_hash": r["content_hash"], "locators": [],
                "date": r.get("date"),
            }
            if "comment_target" in r:
                merged[u]["comment_target"] = r["comment_target"]
        m = merged[u]
        if r["native_id"] and r["native_id"] not in m["native_ids"]:
            m["native_ids"].append(r["native_id"])
        m["locators"].append(r["locator"])

    exact_dupes = {u: m for u, m in merged.items() if len(m["locators"]) > 1}
    if exact_dupes:
        print(f"\n{len(exact_dupes)} UIDs have more than one locator (genuine duplicate raw content found):")
        for u, m in exact_dupes.items():
            print(f"  {m['corpus']}: {m['locators']}")

    # Keep rows for items no longer on disk (marked, never dropped) and detect
    # edits: same locator, old UID gone, new UID present.
    old = load_jsonl(OUT_PATH)
    old_by_uid = {r["uid"]: r for r in old}
    missing = []
    for uid, r in old_by_uid.items():
        if uid not in merged:
            kept = dict(r)
            kept["status"] = "missing"
            if r["corpus"] == "vlog" and any(
                    vlog_key(Path(l).name) in VLOG_EXCLUDED_KEYS for l in r["locators"]):
                kept["missing_reason"] = "excluded 2026-10-14: lyrics only, no personal text"
            missing.append(kept)
    by_locator = {}
    for uid, m in merged.items():
        for loc in m["locators"]:
            by_locator.setdefault(loc, []).append(uid)
    proposals = []
    for r in missing:
        if r["corpus"] not in HASH_ANCHORED:
            continue
        for loc in r["locators"]:
            for new_uid in by_locator.get(loc, []):
                if new_uid != r["uid"]:
                    proposals.append({
                        "old_uid": r["uid"], "new_uid": new_uid, "locator": loc,
                        "old_content_hash": r["content_hash"],
                        "new_content_hash": merged[new_uid]["content_hash"],
                        "basis": "same locator, different content hash",
                        "detected": date.today().isoformat(), "status": "proposed",
                    })
    # Vlog: the validation replaced some proofread files with the longer Current version
    # (new bytes, new path), so pair old and new by recording date+time, not locator.
    new_vlog_by_key = {}
    for uid, m in merged.items():
        if m["corpus"] == "vlog":
            for loc in m["locators"]:
                new_vlog_by_key.setdefault(vlog_key(Path(loc).name), []).append(uid)
    for r in missing:
        if r["corpus"] != "vlog" or "missing_reason" in r:
            continue
        for loc in r["locators"]:
            key = vlog_key(Path(loc).name)
            for new_uid in new_vlog_by_key.get(key, []):
                if new_uid != r["uid"] and new_uid not in old_by_uid:
                    proposals.append({
                        "old_uid": r["uid"], "new_uid": new_uid,
                        "locator": merged[new_uid]["locators"][0], "old_locator": loc,
                        "old_content_hash": r["content_hash"],
                        "new_content_hash": merged[new_uid]["content_hash"],
                        "basis": f"vlog recording date+time {key[0]} {key[1]}, different path and hash",
                        "detected": date.today().isoformat(), "status": "proposed",
                    })
    lineage = load_jsonl(LINEAGE_PATH)
    known = {(l["old_uid"], l["new_uid"]) for l in lineage}
    fresh = [p for p in proposals if (p["old_uid"], p["new_uid"]) not in known]

    new_uids = [u for u in merged if u not in old_by_uid]
    print(f"\nIndex now: {len(old_by_uid)} rows -> {len(merged)} active + {len(missing)} kept as missing")
    print(f"New UIDs (not previously indexed): {len(new_uids)}")
    print(f"Rows whose item is no longer on disk: {len(missing)}")
    for r in missing:
        print(f"  missing: {r['corpus']} {r['uid']} {r['locators']}")
    print(f"Lineage proposals: {len(fresh)} new ({len(proposals) - len(fresh)} already recorded)")
    for p in fresh:
        print(f"  {p['locator']}: {p['old_uid']} -> {p['new_uid']}  [needs confirmation]")

    if not APPLY:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    if OUT_PATH.exists():
        bak = OUT_PATH.with_name(f"source_uid_index.pre-remint-{date.today().isoformat()}.jsonl.bak")
        n = 1
        while bak.exists():
            n += 1
            bak = OUT_PATH.with_name(f"source_uid_index.pre-remint-{date.today().isoformat()}-{n}.jsonl.bak")
        shutil.copy2(OUT_PATH, bak)
        print(f"Backed up previous index -> {bak.name}")
    with OUT_PATH.open("w", encoding="utf-8") as f:
        for m in merged.values():
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
        for m in missing:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    print(f"Wrote {len(merged)} active + {len(missing)} missing rows ({len(all_rows)} raw items) to {OUT_PATH}")
    if fresh:
        write_jsonl(LINEAGE_PATH, lineage + fresh)
        print(f"Wrote {len(fresh)} lineage proposal(s) to {LINEAGE_PATH.name}")


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def set_lineage_status(new_uid, status):
    rows = load_jsonl(LINEAGE_PATH)
    hit = [r for r in rows if r["new_uid"] == new_uid]
    if not hit:
        raise SystemExit(f"No lineage row with new_uid {new_uid}")
    for r in hit:
        r["status"] = status
        r["decided"] = date.today().isoformat()
    write_jsonl(LINEAGE_PATH, rows)
    print(f"{len(hit)} lineage row(s) for {new_uid} -> {status}")


def link_lineage(old_uid, new_uid):
    index = {r["uid"]: r for r in load_jsonl(OUT_PATH)}
    for u in (old_uid, new_uid):
        if u not in index:
            raise SystemExit(f"{u} is not in {OUT_PATH.name}")
    rows = load_jsonl(LINEAGE_PATH)
    if any(r["old_uid"] == old_uid and r["new_uid"] == new_uid for r in rows):
        raise SystemExit("That pair is already recorded.")
    rows.append({
        "old_uid": old_uid, "new_uid": new_uid,
        "locator": index[new_uid]["locators"][0],
        "old_locator": index[old_uid]["locators"][0],
        "old_content_hash": index[old_uid]["content_hash"],
        "new_content_hash": index[new_uid]["content_hash"],
        "basis": "manual link", "detected": date.today().isoformat(),
        "status": "confirmed", "decided": date.today().isoformat(),
    })
    write_jsonl(LINEAGE_PATH, rows)
    print(f"Linked {old_uid} -> {new_uid} (confirmed)")


APPLY = False


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Mint source UIDs; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write the index and lineage proposals")
    ap.add_argument("--confirm-lineage", metavar="NEW_UID")
    ap.add_argument("--reject-lineage", metavar="NEW_UID")
    ap.add_argument("--link-lineage", nargs=2, metavar=("OLD_UID", "NEW_UID"))
    args = ap.parse_args()
    if args.confirm_lineage:
        set_lineage_status(args.confirm_lineage, "confirmed")
    elif args.reject_lineage:
        set_lineage_status(args.reject_lineage, "rejected")
    elif args.link_lineage:
        link_lineage(*args.link_lineage)
    else:
        APPLY = args.apply
        main()

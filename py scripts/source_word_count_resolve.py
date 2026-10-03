#!/usr/bin/env python3
"""Builds a uid -> word_count lookup across all 9 corpora, for the
`Source Word Count(s):` header backfill. Reuses each corpus's existing
raw-text location exactly as `mint_source_uids.py` established it (same
files, same parsing), so a word count is computed from the same text
whose hash is already the corpus's identity anchor -- not a fresh, looser
re-extraction.

Per-corpus source of the actual text counted:
  - facebook / facebook_comment: the mojibake-FIXED `text` field in
    facebook_text_extracted.jsonl / facebook_comments_text_extracted.jsonl
    (not text_raw) -- same convention the Facebook specs already established
    for word-count purposes.
  - writings: word_count already computed and cached in
    writings_step0_5_candidates.jsonl -- reused directly, not recomputed.
  - dayone: the `text` field of the matching entry (by uuid) in the current
    DayOne export's JSON files (10 files, small enough to load whole).
  - livejournal: `plain_text` (falling back to `raw_html`, stripped) for
    posts; `body` (HTML-stripped -- ~5% of comments carry light markup,
    confirmed by sampling) for comments, walked recursively through
    `children` same as `mint_source_uids.py`'s own comment walk.
  - ohlife: the decoded plain-text body of the matching message in the
    single mbox file, keyed by Message-Id, same extraction mint_ohlife()
    already does.
  - mailbox: the decoded body of the referenced .eml file.
  - gkeep: the referenced .html note file, tags stripped.
  - vlog: the referenced .txt transcript file, read directly.
  - misc: the referenced file, read directly (all observed misc sources
    are plain text).

Three real "no number" cases, kept distinct rather than collapsed to one
marker (matches this project's own established distinction between
genuinely-sourceless and citation-gap-but-real-document cards):
  - "N/A" -- chat-pitch (no underlying document ever existed) and
    unknown/mixed source lines (no single resolvable document to trace).
  - "unresolved" -- a real provenance (livejournal/ohlife/dayone/writings/
    vlog/gkeep) but the source line has no `source-uid:` at all -- a
    pre-existing citation gap (266 lines), not a missing-document case;
    a real word count exists, this script just can't safely compute it
    without the same kind of manual resolution work the project's earlier
    no-citation-recovery passes did.

Usage (as a library):
    from source_word_count_resolve import WordCountResolver
    r = WordCountResolver()
    r.build()
    value = r.resolve_source_line(source_files_line_text)

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import html
import json
import mailbox
import re
from email.utils import parsedate_to_datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
RSD = ARCHIVE / "Raw Source Data"

TAG_RE = re.compile(r"<[^>]+>")


def strip_html_to_text(s):
    s = TAG_RE.sub(" ", s or "")
    return html.unescape(s)


def word_count(text):
    return len((text or "").split())


class WordCountResolver:
    def __init__(self):
        self.source_uid_index = {}   # uid -> row
        self.wc_by_uid = {}          # uid -> int, resolved on first use (cached)
        self._facebook_text = None
        self._facebook_comment_text = None
        self._writings_wc = None
        self._dayone_text = None     # uuid -> text
        self._lj_posts_text = None   # post id (str) -> text
        self._lj_comments_text = None  # "jitemid:cid" -> text
        self._ohlife_text = None     # message-id -> text

    def build(self):
        for l in (ARCHIVE_INDEX / "source_uid_index.jsonl").open(encoding="utf-8"):
            r = json.loads(l)
            self.source_uid_index[r["uid"]] = r

    # ---------------------------------------------------------------- facebook
    def _load_facebook_text(self):
        if self._facebook_text is None:
            self._facebook_text = {}
            for l in (ARCHIVE_INDEX / "facebook_text_extracted.jsonl").open(encoding="utf-8"):
                r = json.loads(l)
                self._facebook_text[r["uid"]] = r["text"]
        return self._facebook_text

    def _load_facebook_comment_text(self):
        if self._facebook_comment_text is None:
            self._facebook_comment_text = {}
            for l in (ARCHIVE_INDEX / "facebook_comments_text_extracted.jsonl").open(encoding="utf-8"):
                r = json.loads(l)
                self._facebook_comment_text[r["uid"]] = r["text"]
        return self._facebook_comment_text

    # ---------------------------------------------------------------- writings
    def _load_writings_wc(self):
        if self._writings_wc is None:
            self._writings_wc = {}
            for l in (ARCHIVE_INDEX / "writings_step0_5_candidates.jsonl").open(encoding="utf-8"):
                r = json.loads(l)
                self._writings_wc[r["relative_path"]] = r["word_count"]
        return self._writings_wc

    # ---------------------------------------------------------------- dayone
    def _load_dayone_text(self):
        if self._dayone_text is None:
            self._dayone_text = {}
            dayone_dir = RSD / "DayOne"
            current = (dayone_dir / "CURRENT_EXPORT.txt").read_text().strip()
            export_dir = dayone_dir / current
            for jf in sorted(export_dir.glob("*.json")):
                data = json.loads(jf.read_text(encoding="utf-8"))
                for e in data.get("entries", []):
                    self._dayone_text[e["uuid"]] = e.get("text", "")
        return self._dayone_text

    # ---------------------------------------------------------------- livejournal
    def _load_lj_text(self):
        if self._lj_posts_text is None:
            self._lj_posts_text = {}
            lj = RSD / "LiveJournal" / "export"
            for pf in sorted((lj / "posts-json").glob("*.json")):
                if pf.name == "all.json":
                    continue
                d = json.loads(pf.read_text(encoding="utf-8"))
                pid = str(d["id"])
                post = d.get("post") or {}
                text = post.get("plain_text") or strip_html_to_text(post.get("raw_html") or "")
                self._lj_posts_text[pid] = text

            self._lj_comments_text = {}
            comments = json.loads((lj / "comments-json" / "all.json").read_text(encoding="utf-8"))

            def walk(items):
                for c in items:
                    key = f"{c['jitemid']}:{c['id']}"
                    self._lj_comments_text[key] = strip_html_to_text(c.get("body", ""))
                    if c.get("children"):
                        walk(c["children"])

            walk(comments if isinstance(comments, list) else comments.get("comments", []))
        return self._lj_posts_text, self._lj_comments_text

    # ---------------------------------------------------------------- ohlife
    def _load_ohlife_text(self):
        if self._ohlife_text is None:
            self._ohlife_text = {}
            mb = mailbox.mbox(str(RSD / "OhLife" / "OhLife.mbox"), factory=None, create=False)
            for msg in mb:
                mid = (msg.get("Message-Id") or msg.get("Message-ID") or "").strip()
                if not mid:
                    continue
                body = msg.get_payload(decode=True) if not msg.is_multipart() else b""
                if not body:
                    for part in (msg.walk() if msg.is_multipart() else []):
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True) or b""
                            break
                try:
                    text = (body or b"").decode("utf-8", errors="replace")
                except Exception:
                    text = ""
                self._ohlife_text[mid] = text
        return self._ohlife_text

    # ---------------------------------------------------------------- dispatch
    def _resolve_uid_wc(self, uid):
        if uid in self.wc_by_uid:
            return self.wc_by_uid[uid]

        idx_row = self.source_uid_index.get(uid)
        if not idx_row:
            self.wc_by_uid[uid] = None
            return None
        corpus = idx_row["corpus"]
        locators = idx_row.get("locators") or []
        native_ids = idx_row.get("native_ids") or []

        wc = None
        try:
            if corpus == "facebook":
                text = self._load_facebook_text().get(uid)
                wc = word_count(text) if text is not None else None
            elif corpus == "facebook_comment":
                text = self._load_facebook_comment_text().get(uid)
                wc = word_count(text) if text is not None else None
            elif corpus == "writings":
                rel = locators[0].split("Writings/", 1)[-1] if locators else None
                wcmap = self._load_writings_wc()
                wc = wcmap.get(rel)
            elif corpus == "dayone":
                dmap = self._load_dayone_text()
                dayone_uuid = native_ids[0] if native_ids else (locators[0].split("#")[-1] if locators else None)
                text = dmap.get(dayone_uuid)
                wc = word_count(text) if text is not None else None
            elif corpus == "livejournal":
                posts, comments = self._load_lj_text()
                if idx_row.get("item_type") == "post":
                    pid = native_ids[0] if native_ids else None
                    text = posts.get(pid)
                else:
                    native = native_ids[0] if native_ids else None  # "jitemid:cid"
                    text = comments.get(native)
                wc = word_count(text) if text is not None else None
            elif corpus == "ohlife":
                omap = self._load_ohlife_text()
                mid = native_ids[0] if native_ids else None
                text = omap.get(mid)
                wc = word_count(text) if text is not None else None
            elif corpus == "mailbox":
                if locators and locators[0].endswith(".eml"):
                    import email
                    from email import policy
                    p = RSD / "OhLife" / "MBOX_Work" / "archive" / locators[0]
                    if p.exists():
                        with p.open("rb") as f:
                            msg = email.message_from_binary_file(f, policy=policy.default)
                        body = msg.get_body(preferencelist=("plain",))
                        text = body.get_content() if body else ""
                        wc = word_count(text)
            elif corpus == "gkeep":
                p = RSD / locators[0] if locators else None
                if p and p.exists():
                    text = strip_html_to_text(p.read_text(encoding="utf-8", errors="replace"))
                    wc = word_count(text)
            elif corpus == "vlog":
                p = RSD / locators[0] if locators else None
                if p and p.exists():
                    text = p.read_text(encoding="utf-8", errors="replace")
                    wc = word_count(text)
            elif corpus == "misc":
                p = RSD / locators[0] if locators else None
                if p and p.exists():
                    text = p.read_text(encoding="utf-8", errors="replace")
                    wc = word_count(text)
        except Exception as e:
            wc = None

        self.wc_by_uid[uid] = wc
        return wc

    SOURCE_LINE_RE = re.compile(r"^-\s*`?[^`|]*`?\s*\|\s*([^|]+)\|.*?source-uid:([0-9a-f-]+)", re.IGNORECASE)
    NO_DOC_PROVENANCE = {"chat-pitch", "unknown", "mixed"}

    def resolve_source_line(self, line):
        """Returns (value_str, status) for one '- ... | provenance | ... ' line."""
        parts = [p.strip() for p in line.split("|")]
        provenance = parts[1] if len(parts) > 1 else ""
        if provenance in self.NO_DOC_PROVENANCE:
            return "N/A", "no_document"

        m = re.search(r"source-uid:([0-9a-fA-F-]{36})", line)
        if not m:
            return None, "unresolved"  # real provenance, no source-uid -- citation gap

        uid = m.group(1)
        wc = self._resolve_uid_wc(uid)
        if wc is None:
            return None, "lookup_failed"
        return str(wc), "ok"

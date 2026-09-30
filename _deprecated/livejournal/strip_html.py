#!/usr/bin/python3
# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/strip_html.py. Not maintained; may reference paths or services that no longer exist.
"""Strip HTML out of the LiveJournal export so every post/comment body has a
plain-text counterpart alongside the original markup.

For post.body and every comment body (recursive through `children`, all
authors - this is a text-format conversion, not an API call, so the
Carlos-only privacy rule from the prose_clean project doesn't apply here):

  - the existing `body` field is renamed to `raw_html` (original untouched)
  - a new `plain_text` field is added: structure-aware conversion - links
    become "text (url)", <br>/<p> become line breaks, lists become "- item"
    lines, entities are decoded, <lj-cut>/<img>/formatting tags are dropped
    but their content (except <img>, which has none worth keeping) is kept,
    <lj-user> becomes the bare username.

Runs in place on posts-json/*.json (skips all.json, the aggregate dump).
Makes a one-time backup copy of posts-json/ before writing, so the run is
reversible.

Usage:
    ./venv/bin/python strip_html.py            # convert full corpus
    ./venv/bin/python strip_html.py --dry-run  # convert + report, don't write
    ./venv/bin/python strip_html.py --sample 5502.json 1321047.json
"""

import argparse
import html
import json
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

SOURCE_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/JSON Work/"
    "livejournal_export/posts-json"
)
BACKUP_DIR = SOURCE_DIR.parent / "posts-json.backup-pre-html-strip"

BLOCK_TAGS = {"p", "div", "blockquote", "center", "table", "tr", "ul", "ol"}
SKIP_DATA_TAGS = {"script", "style"}


class HTMLToPlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip_data_depth = 0
        self._link_href_stack = []
        self._link_text_stack = []
        self._lj_user_skip = False

    def _emit(self, s):
        self.parts.append(s)

    def _close_top_link(self):
        if not self._link_href_stack:
            return
        href = self._link_href_stack.pop()
        text = "".join(self._link_text_stack.pop()).strip()
        if not href:
            self._emit(text)
        elif not text or text == href:
            self._emit(href)
        else:
            self._emit(f"{text} ({href})")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in SKIP_DATA_TAGS:
            self._skip_data_depth += 1
            return
        if tag == "br":
            self._emit("\n")
            return
        if tag == "lj-cut":
            return
        if tag == "lj-user":
            username = attrs.get("user") or attrs.get("name") or ""
            if username:
                self._emit(username)
            self._lj_user_skip = True
            return
        if tag == "img":
            return
        if tag == "a":
            # Malformed source HTML occasionally omits the closing </a> (a
            # stray "/a>" typo). Treat a new <a> as implicitly closing any
            # still-open one, rather than letting the rest of the document
            # get swallowed into the unclosed link's text.
            self._close_top_link()
            self._link_href_stack.append(attrs.get("href", ""))
            self._link_text_stack.append([])
            return
        if tag == "li":
            self._emit("\n- ")
            return
        if tag in BLOCK_TAGS:
            self._emit("\n")
            return
        if tag in ("td", "th"):
            return

    def handle_startendtag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "lj-user":
            username = attrs.get("user") or attrs.get("name") or ""
            if username:
                self._emit(username)
            return
        if tag == "br":
            self._emit("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_DATA_TAGS:
            self._skip_data_depth = max(0, self._skip_data_depth - 1)
            return
        if tag == "lj-user":
            self._lj_user_skip = False
            return
        if tag == "a":
            self._close_top_link()
            return
        if tag in ("td", "th"):
            self._emit(" | ")
            return
        if tag in BLOCK_TAGS:
            self._emit("\n")
            return

    def handle_data(self, data):
        if self._skip_data_depth or self._lj_user_skip:
            return
        if self._link_text_stack:
            self._link_text_stack[-1].append(data)
        else:
            self._emit(data)

    def close(self):
        super().close()
        while self._link_href_stack:
            self._close_top_link()

    def get_text(self):
        raw = "".join(self.parts)
        raw = html.unescape(raw)
        lines = [ln.strip() for ln in raw.split("\n")]
        text = "\n".join(lines)
        while "\n\n\n" in text:
            text = text.replace("\n\n\n", "\n\n")
        return text.strip()


def html_to_plain_text(raw_html):
    if not raw_html:
        return ""
    parser = HTMLToPlainText()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


def convert_body_dict(node):
    """Rename node['body'] -> raw_html, add plain_text, preserving key order."""
    if "body" not in node:
        return
    new_node = {}
    for k, v in node.items():
        if k == "body":
            new_node["raw_html"] = v
            new_node["plain_text"] = html_to_plain_text(v)
        else:
            new_node[k] = v
    node.clear()
    node.update(new_node)


def walk_comments(comments):
    for c in comments:
        convert_body_dict(c)
        if c.get("children"):
            walk_comments(c["children"])


def process_file(path, dry_run=False):
    data = json.loads(path.read_text(encoding="utf-8"))
    post = data.get("post", {})
    convert_body_dict(post)
    if data.get("comments"):
        walk_comments(data["comments"])

    if not dry_run:
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return post.get("plain_text", "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="convert and print a preview, write nothing")
    ap.add_argument("--sample", nargs="*", help="only process these filenames (e.g. 1321047.json)")
    ap.add_argument("--no-backup", action="store_true", help="skip the pre-run backup copy (dangerous)")
    args = ap.parse_args()

    if args.sample:
        paths = [SOURCE_DIR / name for name in args.sample]
        for p in paths:
            if not p.exists():
                sys.exit(f"Not found: {p}")
    else:
        paths = sorted(p for p in SOURCE_DIR.glob("*.json") if p.name != "all.json")

    if not args.dry_run and not args.sample:
        if BACKUP_DIR.exists():
            print(f"Backup already exists at {BACKUP_DIR}, skipping backup step.")
        elif not args.no_backup:
            print(f"Backing up {SOURCE_DIR} -> {BACKUP_DIR} ...")
            shutil.copytree(SOURCE_DIR, BACKUP_DIR)
            print("Backup complete.")

    n = 0
    for path in paths:
        preview = process_file(path, dry_run=args.dry_run)
        n += 1
        if args.dry_run or args.sample:
            print(f"--- {path.name} ---")
            print(preview[:500])
            print()

    print(f"Processed {n} file(s).{' (dry run, nothing written)' if args.dry_run else ''}")


if __name__ == "__main__":
    main()

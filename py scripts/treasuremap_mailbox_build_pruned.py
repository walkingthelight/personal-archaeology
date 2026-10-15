#!/usr/bin/env python3
"""Pruning/cleaning step for the Mailbox treasure-map pipeline (third source
under the same project as the LiveJournal and Day One treasure-map pipelines
— see projects in work/JSON Work/Making_Treasure_Maps.md).

Unlike LJ and Day One, this source is small enough after scoping+pruning
(~391 of 3,080 messages) that classification is done directly by Claude in
conversation rather than via API calls — see treasure_map/README.md for the
design discussion. This script only does the mechanical, deterministic part:

1. Scope: only messages Carlos himself sent (from_addr matches one of his
   six known addresses across accounts/eras) — everything received is
   disregarded per explicit decision, unlike LJ/Day One where the scope
   question was "own words only" from the start.
2. Strip quoted reply-chains from body_text — confirmed by inspection that
   raw body_text is dominated by quoted material from whoever Carlos was
   replying to (136,145 raw words -> 20,170 words of Carlos's own actual
   writing, an 85% reduction). Three quoting conventions found and handled:
   Outlook's "----- Original Message -----", Gmail-style "On ... wrote:"
   (which can wrap onto a second line before "wrote:" - a real bug found
   and fixed during validation), and a From:/Sent: header block. Any
   remaining "> quoted" lines are also stripped.
3. Drop messages with zero real content after cleaning (58 confirmed by
   inspection - the quote chain was the entire message).
4. Drop auto-generated read-receipts (subject starts with "Read:" - 10
   confirmed, zero authorial content by definition regardless of length).

Everything else is written out with its cleaned text for direct reading and
classification - no length-based cut beyond the zero-content case, same
principle already applied to LJ and Day One (a one-line reply can still be
a real premise; blind length cuts risk losing exactly that).

Usage:
    ./treasuremap_mailbox_build_pruned.py

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import json
import re
import sqlite3
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

DB_PATH = paths.RAW_SOURCE_DATA / "OhLife" / "MBOX_Work" / "archive" / "mail_archive.sqlite3"
OUT_DIR = paths.EXCAVATION_TOOLS / "treasure_map" / "mailbox"
PRUNED_PATH = OUT_DIR / "mailbox_pruned.json"

# Carlos's own mailbox addresses live outside git (public-repo hygiene, 2026-10-14):
# _local_data/treasuremap/own_addrs.json = ["addr1@...", ...]
_OWN_ADDRS_FILE = paths.LOCAL_DATA / "treasuremap" / "own_addrs.json"
if not _OWN_ADDRS_FILE.exists():
    raise SystemExit(f"missing {_OWN_ADDRS_FILE} (JSON list of Carlos's own addresses; untracked)")
OWN_ADDRS = json.loads(_OWN_ADDRS_FILE.read_text(encoding="utf-8"))

ORIG_MSG_RE = re.compile(r"-----\s*Original Message\s*-----", re.IGNORECASE)
ON_WROTE_RE = re.compile(r"^On .{5,150}?wrote:\s*$", re.MULTILINE | re.DOTALL)
HEADER_BLOCK_RE = re.compile(r"^From:.*\n(?:To:.*\n)?Sent:", re.MULTILINE)
QUOTE_LINE_RE = re.compile(r"^>.*$\n?", re.MULTILINE)


def clean_reply_text(body):
    if not body:
        return ""
    text = body
    cut_points = [m.start() for pat in (ORIG_MSG_RE, ON_WROTE_RE, HEADER_BLOCK_RE) if (m := pat.search(text))]
    if cut_points:
        text = text[: min(cut_points)]
    text = QUOTE_LINE_RE.sub("", text)
    return text.strip()


def word_count(text):
    return len((text or "").split())


def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    placeholders = ",".join("?" * len(OWN_ADDRS))
    cur.execute(
        f"SELECT id, subject, date, body_text FROM messages WHERE from_addr IN ({placeholders})",
        OWN_ADDRS,
    )
    rows = cur.fetchall()

    survivors = []
    n_read_receipt = 0
    n_zero_content = 0

    for msg_id, subject, date, body in rows:
        if (subject or "").startswith("Read:"):
            n_read_receipt += 1
            continue
        cleaned = clean_reply_text(body)
        if word_count(cleaned) == 0:
            n_zero_content += 1
            continue
        survivors.append(
            {
                "message_id": msg_id,
                "subject": subject,
                "date": date,
                "clean_text": cleaned,
                "word_count": word_count(cleaned),
            }
        )

    print(f"Authored messages scanned: {len(rows)}")
    print(f"Read-receipts pruned: {n_read_receipt}")
    print(f"Zero-real-content pruned: {n_zero_content}")
    print(f"Survivors (ready for classification): {len(survivors)}")
    print(f"Total words across survivors: {sum(s['word_count'] for s in survivors):,}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PRUNED_PATH.write_text(json.dumps(survivors, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PRUNED_PATH}")


if __name__ == "__main__":
    main()

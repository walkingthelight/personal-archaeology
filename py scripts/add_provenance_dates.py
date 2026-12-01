#!/usr/bin/env python3
"""
add_provenance_dates.py

§7a.1 revision (Carlos, 2026-09-08). Replace the single `Last Modified:`
header with a three-line provenance block on every card:

    Category: Fiction
    Card Created Date: 2026-08-29      # file birthtime (st_birthtime)
    Card Modified Date: 2026-08-29     # was `Last Modified:` — see below
    Idea Date: 2021-12-21              # date of the underlying source

    # Title

Rules:
  * Card Created Date  — filesystem creation date of the .md file.
  * Card Modified Date — the old `Last Modified:` value, EXCEPT
      `unknown (pre-2026-09-06)`  ->  Card Created Date  (Carlos's call:
      the created date is the best "known touched by" proxy).
      A real date (2026-09-06 / -07 / ...) is kept as-is.
  * Idea Date —
      - card has a resolvable source WITH a date  -> that date
        (draft-pipeline record date > prose `**Source material (X, date)**`
         > Day One UUID / LiveJournal post id -> corpus date > date in the
         `## Source Files` line)
      - card has a resolvable source but NO extractable date  -> `unknown`
      - card has no source ("(unresolved)" / "(this card is the source)" /
        "no matching LiveJournal or Day One")  -> = Card Created Date

This pass is metadata bookkeeping, so it does NOT bump Card Modified Date
to today.

Idempotent: a card that already has `Card Created Date:` is left alone.

Usage:
    python3 add_provenance_dates.py --dry-run
    python3 add_provenance_dates.py --dry-run --spot-check 20
    python3 add_provenance_dates.py

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tag_source_resolvability as T          # noqa: E402
import backfill_source_files as B             # noqa: E402

IDEAS = T.IDEAS
JTI = T.JTI
REPORT = JTI / "provenance_dates_report.json"

SOURCELESS_MARKERS = ("(unresolved)", "(this card is the source)",
                      "no matching LiveJournal or Day One")
H1_RE = re.compile(r"^#\s", re.M)
HEADER_KEY_RE = re.compile(
    r"^(Category|Last Modified|Card Created Date|Card Modified Date|Idea Date):")
PROSE_DATE_RE = re.compile(
    r"\*\*Source material \([^)]*?(\d{1,2}\.\d{1,2}\.\d{4})")
SF_BLOCK_RE = re.compile(r"^## Source Files\s*\n((?:- [^\n]*\n?)+)", re.M)


def iso_from_mdY(s):
    mo, d, y = s.split(".")
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"


def birthdate(p):
    st = p.stat()
    ts = getattr(st, "st_birthtime", st.st_ctime)
    return datetime.fromtimestamp(ts).date().isoformat()


# ---- source-date corpora -------------------------------------------------
def lj_id_dates():
    out = {}
    pj = T.RAW / "LiveJournal" / "export" / "posts-json"
    for f in pj.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, list):
            d = d[0] if d and isinstance(d[0], dict) else {}
        post = d.get("post", d) if isinstance(d, dict) else {}
        if not isinstance(post, dict):
            continue
        pid = str(post.get("id") or f.stem)
        dt = str(post.get("date") or "")[:10]
        if re.match(r"\d{4}-\d\d-\d\d", dt):
            out[pid] = dt
    return out


def dayone_uuid_dates():
    return {(e.get("uuid") or "").upper(): (e.get("date") or "")[:10]
            for e in json.loads((JTI / "dayone_master.json")
                                .read_text(encoding="utf-8"))}


def _date_from_identifier(ident, ljd, dod):
    """A date from ONE `## Source Files` identifier field (never the note —
    notes carry annotation dates like 'Set 2026-09-07' that are not the
    idea date)."""
    m = re.search(r"Day One `([0-9A-Fa-f]{32})`", ident)
    if m and dod.get(m.group(1).upper()):
        return dod[m.group(1).upper()]
    m = re.search(r"LiveJournal (?:post |comment `\d+` on post )?`(\d{4,8})`",
                  ident)
    if m and ljd.get(m.group(1)):
        return ljd[m.group(1)]
    # vlog / GKeep filename timestamps
    m = re.search(r"FinalVideo_(\d{9,10})(?:\.\d+)?\.txt", ident)
    if m:
        try:
            return datetime.fromtimestamp(int(m.group(1))).date().isoformat()
        except (OSError, ValueError, OverflowError):
            pass
    m = re.search(r"export_(\d{12,13})\.txt", ident)
    if m:
        try:
            return datetime.fromtimestamp(int(m.group(1)) / 1000).date().isoformat()
        except (OSError, ValueError, OverflowError):
            pass
    # explicit date inside the identifier: `12.23.2021`, 2007-09-11,
    # `_Posts/2021-12-23_...`, `2026.07.07 2332.txt`
    m = re.search(r"`(\d{1,2})\.(\d{1,2})\.(\d{4})`", ident)
    if m:
        return f"{int(m.group(3)):04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = re.search(r"(?:`|/|_|\s)(\d{4})[.\-](\d{2})[.\-](\d{2})(?:[ _T]|`)", ident)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"\b(\d{4}-\d\d-\d\d)\b", ident)
    if m:
        return m.group(1)
    return None


def idea_date(text, draft_rec, ljd, dod):
    """-> (iso_date | 'unknown' | None). None means 'no source'."""
    sfm = SF_BLOCK_RE.search(text)
    sf = sfm.group(1) if sfm else ""
    if any(k in sf for k in SOURCELESS_MARKERS):
        return None

    # 1. the drafting pipeline's own recorded date (authoritative)
    if draft_rec and draft_rec.get("date"):
        dt = str(draft_rec["date"])[:10]
        if re.match(r"\d{4}-\d\d-\d\d", dt):
            return dt

    # 2. the prose `**Source material (Type, MM.DD.YYYY)**` line
    m = PROSE_DATE_RE.search(text)
    if m:
        return iso_from_mdY(m.group(1))

    # 2b. any body `*Source:*` / `**Source material:**` line —
    #     a backtick id -> corpus date, or a spelled-out date
    bm = re.search(r"(?:<br>\s*)?\*{1,2}Source(?: material)?:?\*{0,2}[^\n]*", text)
    if bm:
        line = bm.group(0)
        idm = re.search(r"post `(\d{4,8})`", line)
        if idm and ljd.get(idm.group(1)):
            return ljd[idm.group(1)]
        dm = T.parse_date_any(line)
        if dm:
            return dm

    # 3. a date from a `## Source Files` identifier field (earliest wins for
    #    multi-source cards); for GKeep lines the convention puts the note's
    #    real date right after "Google Keep note" and before the first ";",
    #    ahead of any "set/restored 2026-…" annotation.
    dates = []
    for line in sf.splitlines():
        parts = line.lstrip("- ").split(" | ")
        ident = parts[0]
        d = _date_from_identifier(ident, ljd, dod)
        if not d and len(parts) >= 4 and parts[1].strip() == "gkeep":
            gm = re.search(r"Google Keep note[^;]*?(\d{4}-\d\d-\d\d)", parts[3])
            if gm:
                d = gm.group(1)
        if d:
            dates.append(d)
    if dates:
        return min(dates)

    return "unknown"     # source exists, date not machine-extractable


def rebuild_header(text, created, modified, idea):
    lines = text.split("\n")
    h1 = next((i for i, ln in enumerate(lines) if ln.startswith("#")), None)
    if h1 is None:
        return None
    # everything before the H1 that is a header key or blank is replaceable
    for i in range(h1):
        if lines[i].strip() and not HEADER_KEY_RE.match(lines[i]):
            return None      # unexpected content in the header zone — skip
    cat = lines[0] if lines[0].startswith("Category:") else "Category: unknown"
    header = [cat,
              f"Card Created Date: {created}",
              f"Card Modified Date: {modified}",
              f"Idea Date: {idea}",
              ""]
    return "\n".join(header + lines[h1:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--spot-check", type=int, default=0)
    args = ap.parse_args()

    print("loading corpora + draft index ...")
    didx = B.build_draft_index()
    ljd = lj_id_dates()
    dod = dayone_uuid_dates()
    print(f"  LJ id->date {len(ljd)}   Day One uuid->date {len(dod)}   "
          f"draft titles {len(didx)}")

    cards = sorted([_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]])
    edits = []
    skipped = 0
    idea_kind = Counter()
    modified_kind = Counter()
    spot = []

    for p in cards:
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.split("\n")
        if any(ln.startswith("Card Created Date:") for ln in lines[:6]):
            skipped += 1
            continue

        created = birthdate(p)

        lm = next((ln.split(":", 1)[1].strip() for ln in lines[:6]
                   if ln.startswith("Last Modified:")), None)
        if lm is None:
            modified = created
            modified_kind["no Last Modified -> created"] += 1
        elif lm.startswith("unknown"):
            modified = created
            modified_kind["unknown -> created"] += 1
        elif re.match(r"\d{4}-\d\d-\d\d$", lm) and lm < created:
            modified = created            # a real date earlier than creation
            modified_kind["kept-date < created -> created"] += 1
        else:
            modified = lm
            modified_kind[f"kept {lm}"] += 1

        m = H1_RE.search(text)
        h1title = text[m.start():text.index("\n", m.start())].lstrip("# ").strip()
        recs = didx.get(B.norm_title(h1title), [])
        rec = None
        if recs:
            rec, _ = B.pick_rec(recs, text)

        idt = idea_date(text, rec, ljd, dod)
        if idt is None:
            idea = created
            idea_kind["= created (no source)"] += 1
        elif idt == "unknown":
            idea = "unknown"
            idea_kind["unknown (source undated)"] += 1
        else:
            idea = idt
            idea_kind["from source"] += 1

        new_text = rebuild_header(text, created, modified, idea)
        if new_text is None:
            idea_kind["!! header-zone skip"] += 1
            continue
        if new_text != text:
            edits.append((p, new_text))
            if len(spot) < args.spot_check:
                spot.append((str(p.relative_to(IDEAS)), created, modified, idea))

    print(f"\ncards: {len(cards)}   to edit: {len(edits)}   "
          f"already done: {skipped}")
    print("\nCard Modified Date:")
    for k, v in modified_kind.most_common(8):
        print(f"  {v:5}  {k}")
    print("Idea Date:")
    for k, v in idea_kind.most_common():
        print(f"  {v:5}  {k}")
    if spot:
        print("\nspot-check (card | created | modified | idea):")
        for s in spot:
            print(f"  {s[0][:60]:62} {s[1]}  {s[2]:<22}  {s[3]}")

    REPORT.write_text(json.dumps(
        {"edited": len(edits), "skipped": skipped,
         "modified_kind": dict(modified_kind), "idea_kind": dict(idea_kind)},
        ensure_ascii=False, indent=1), encoding="utf-8")

    if args.dry_run:
        print("\nDRY RUN — nothing written.")
        return
    for p, new_text in edits:
        p.write_text(new_text, encoding="utf-8")
    print(f"\nWROTE {len(edits)} cards. report -> {REPORT}")


if __name__ == "__main__":
    sys.exit(main())

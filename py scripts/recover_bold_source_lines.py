#!/usr/bin/env python3
"""
recover_bold_source_lines.py

Fixes a `tag_source_resolvability.py` classifier miss (found by Carlos,
2026-09-07): `extract_citation` only recognised `**Source material (X):**`
(parenthetical form). It missed the very common **prose** form the drafting
pipeline actually used:

    **Source material:** a LiveJournal post (2005-06-27, `431606`).
    **Source:** Conversation, July 19, 2026.
    <br>*Source: LiveJournal post `1418273` (...), October 27, 2009.*

So ~74 cards that carry a real, resolvable LiveJournal post_id landed in the
`no-citation` bucket. This re-reads the real source line from each still-
sourceless no-citation card's Detailed Description and rewrites its
`## Source Files`:

  LJ `post_id` in the export      -> exact-id       (writes the resolved line)
  Day One + explicit YYYY-MM-DD   -> exact-date     (single entry that day)
  "Conversation" / "in chat"      -> chat-pitch     (sourceless-but-attributed)
  names a Writings / class file   -> writings       (named source)
  anything vaguer (journal, MonYY / dictated note / "the post recounts...")
                                 -> left as no-citation, listed for a human

Adds `Last Modified: 2026-09-07`. Reports the residual.

Usage:
    python3 recover_bold_source_lines.py --dry-run
    python3 recover_bold_source_lines.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

BASE = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive"
)
RAW = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Raw Source Data"
)
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
SRR = JTI / "source_resolvability_report.json"
REPORT = JTI / "bold_source_recovery_report.json"
TODAY = "2026-09-07"

MONTHS = {m: i for i, m in enumerate(
    ["", "January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], )}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items()) if m})


def load_lj():
    ids, bydate = set(), defaultdict(list)
    for f in (RAW / "LiveJournal/export/posts-json").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, list):
            d = d[0] if d and isinstance(d[0], dict) else {}
        post = d.get("post", d) if isinstance(d, dict) else {}
        pid = str(post.get("id") or f.stem)
        ids.add(pid)
        dt = str(post.get("date") or "")[:10]
        if re.match(r"\d{4}-\d{2}-\d{2}", dt):
            bydate[dt].append(pid)
    return ids, dict(bydate)


def load_do_bydate():
    bydate = defaultdict(list)
    for e in json.loads((JTI / "dayone_master.json").read_text(encoding="utf-8")):
        dt = (e.get("date") or "")[:10]
        if re.match(r"\d{4}-\d{2}-\d{2}", dt):
            bydate[dt].append((e.get("uuid") or "").upper())
    return dict(bydate)


def real_source_line(text):
    dd = re.search(r"##\s+(?:Detailed Description|Description)\s*\n+(.+?)(?:\n##\s|\Z)",
                   text, re.S)
    body = dd.group(1) if dd else text
    for rx in (r"^\s*(?:<br>\s*)?\**Source material\b[^\n]*",
               r"^\s*(?:<br>\s*)?\**Source:\**[^\n]*",
               r"^\s*(?:<br>\s*)?\**Origin\b[^\n]*"):
        m = re.search(rx, body, re.M | re.I)
        if m:
            return m.group(0).strip()
    return ""


def parse_iso(s):
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s)
    if m:
        return m.group(0)
    m = re.search(r"\b([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+(\d{4})\b", s)
    if m and m.group(1)[:3] in MONTHS:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(1)[:3]]:02d}-{int(m.group(2)):02d}"
    return None


def classify(line, lj_ids, lj_bydate, do_bydate):
    """-> (bucket, source_files_line) or (bucket, None) to leave alone."""
    m = re.search(r"`(\d{4,8})`", line) or \
        re.search(r"LiveJournal post[^\d`]{0,20}(\d{4,8})", line)
    if m:
        pid = m.group(1)
        if pid in lj_ids:
            d = parse_iso(line)
            return "exact-id", (f"- LiveJournal post `{pid}` | livejournal | whole | "
                                f"resolved {TODAY} — `**Source material:**` prose line "
                                f"the earlier pass missed" + (f"; {d}" if d else ""))
        return "broken", None

    if re.search(r"\bconversation\b|\bin chat\b|pitched by Carlos in chat", line, re.I):
        d = parse_iso(line)
        return "chat-pitch", (f"- (conversation) | chat-pitch | whole | Desktop-authored "
                              f"from conversation" + (f", {d}" if d else "") +
                              f"; recorded {TODAY}")

    if re.search(r"\bDay One\b", line, re.I):
        d = parse_iso(line)
        if d and len(do_bydate.get(d, [])) == 1:
            return "exact-date", (f"- Day One `{do_bydate[d][0]}` | dayone | whole | "
                                  f"resolved {TODAY} — single Day One entry on {d}, from "
                                  f"the prose source line")
        if d:
            return "dayone-date-ambiguous", None
        return "dayone-nodate", None

    if re.search(r"LiveJournal", line):
        d = parse_iso(line)
        if d and len(lj_bydate.get(d, [])) == 1:
            return "exact-date", (f"- LiveJournal {d} | livejournal | whole | resolved "
                                  f"{TODAY} — single LiveJournal post on {d}, from the "
                                  f"prose source line (`{lj_bydate[d][0]}`)")
        return "lj-date-only", None

    if re.search(r"Writings archive|Writing Class archive|Ideas for sketches|"
                 r"RB Exports|cubtop|\.(txt|highland|docx?|rtf|abw)\b", line, re.I):
        ident = "(named in prose)"
        if "Ideas for sketches" in line:
            ident = "`_Writing Class/_Sketches/Ideas for sketches.highland`"
        note = re.sub(r"\s+", " ",
                      re.sub(r"[*`\"]", "", re.sub(r"^\**Source material\b:?\s*", "",
                                                   line))).strip()[:180]
        return "writings", f"- {ident} | writings | whole | prose source line: {note}"

    return "vague", None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    lj_ids, lj_bydate = load_lj()
    do_bydate = load_do_bydate()
    srr = json.loads(SRR.read_text(encoding="utf-8"))
    nc = [r["card_path"] for r in srr["per_card"] if r["bucket"] == "no-citation"]

    buckets = Counter()
    applied, residual = [], []
    for rel in nc:
        p = IDEAS / rel
        text = p.read_text(encoding="utf-8", errors="replace")
        if "matched to `Just The Ideas" in text:
            continue
        line = real_source_line(text)
        if not line:
            buckets["no-marker"] += 1
            residual.append({"card": rel, "bucket": "no-marker", "line": ""})
            continue
        bucket, sf = classify(line, lj_ids, lj_bydate, do_bydate)
        buckets[bucket] += 1
        if sf is None:
            residual.append({"card": rel, "bucket": bucket, "line": line[:200]})
            continue
        new = re.sub(r"^##\s+Source Files\s*\n.*?(?=\n##\s|\Z)",
                     f"## Source Files\n{sf}\n", text, count=1, flags=re.S | re.M)
        # `Last Modified:` (pre-2026-09-08) or §7a.1's `Card Modified Date:`
        if re.search(r"^Card Modified Date:", new, re.M):
            new = re.sub(r"^Card Modified Date:.*$",
                         f"Card Modified Date: {TODAY}", new, count=1, flags=re.M)
        elif re.search(r"^Last Modified:", new, re.M):
            new = re.sub(r"^Last Modified:.*$", f"Last Modified: {TODAY}", new,
                         count=1, flags=re.M)
        else:
            new = re.sub(r"^(Category:[^\n]*\n)",
                         rf"\1Card Modified Date: {TODAY}\n",
                         new, count=1, flags=re.M)
        if new != text:
            if not args.dry_run:
                p.write_text(new, encoding="utf-8")
            applied.append({"card": rel, "bucket": bucket, "source_files": sf})

    print(f"still-sourceless no-citation cards scanned: {sum(buckets.values())}")
    for k, v in buckets.most_common():
        print(f"  {v:4}  {k}")
    print(f"\n{'[DRY RUN] would write' if args.dry_run else 'wrote'}: {len(applied)} cards")
    print(f"residual (left no-citation, need a human): {len(residual)}")

    if not args.dry_run:
        REPORT.write_text(json.dumps({"applied": applied, "residual": residual},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"-> {REPORT}")


if __name__ == "__main__":
    main()

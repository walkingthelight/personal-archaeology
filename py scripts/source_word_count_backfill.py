#!/usr/bin/env python3
"""Backfills a `Source Word Count(s):` line into every live card's header
block, per Carlos's 2026-09-22 request. Positioned after `Idea Date:` and
before `Card UID:`, matching the example he gave. Multi-source cards get
each source's count joined with "; ", in the order the Source Files
section already lists them (no per-source labeling, per his instruction --
the cards are brief by design, this is just heft-context, not a citation
index).

Metadata-only change -- does NOT bump `Card Modified Date`, matching every
precedent this session (Card UID minting, date backfill, folder moves):
none of those touched card content, and this doesn't either.

Word counts computed via `source_word_count_resolve.WordCountResolver`,
reusing each corpus's already-established raw-text location (the same
files/fields `mint_source_uids.py` already hashes for identity) rather than
a fresh extraction. Two distinct "no real number" outcomes, not collapsed
to one marker: "N/A" for genuinely no underlying document (chat-pitch,
unknown, mixed), "unresolved" for a real provenance whose source line has
no `source-uid:` at all (a pre-existing citation gap, not a missing-
document case).

Usage:
    ./source_word_count_backfill.py --report-only   # full-archive dry pass, no writes
    ./source_word_count_backfill.py --dry-run        # per-card preview, no writes
    ./source_word_count_backfill.py                  # write live

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from source_word_count_resolve import WordCountResolver

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

CATALOG = paths.CATALOG
OUT_DIR = paths.EXCAVATION_TOOLS / "source_word_count"
SOURCE_FILES_RE = re.compile(r"## Source Files\s*\n(.*?)(?=\n## |\Z)", re.MULTILINE | re.DOTALL)
HEADER_IDEA_DATE_RE = re.compile(r"^(Idea Date:.*)$", re.MULTILINE)
HEADER_CARD_UID_RE = re.compile(r"^(Card UID:.*)$", re.MULTILINE)
ALREADY_HAS_LINE_RE = re.compile(r"^Source Word Count\(s\):", re.MULTILINE)


def compute_card_value(resolver, source_files_body):
    lines = [l for l in source_files_body.split("\n") if l.strip().startswith("-")]
    values = []
    statuses = []
    for l in lines:
        val, status = resolver.resolve_source_line(l)
        statuses.append(status)
        values.append(val if val is not None else status)
    return "; ".join(values), statuses


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report-only", action="store_true", help="full-archive dry pass, write a report, no card writes")
    ap.add_argument("--dry-run", action="store_true", help="preview per-card, no writes")
    args = ap.parse_args()

    resolver = WordCountResolver()
    resolver.build()

    files = sorted([_p for _p in CATALOG.rglob("*.md") if _p.relative_to(CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]])
    print(f"Cards found: {len(files)}")

    status_counter = Counter()
    already_has = 0
    results = []
    zero_word_flags = []

    for p in files:
        text = p.read_text(encoding="utf-8")
        if ALREADY_HAS_LINE_RE.search(text):
            already_has += 1
            continue
        m = SOURCE_FILES_RE.search(text)
        if not m:
            status_counter["NO_SOURCE_FILES_SECTION"] += 1
            continue
        value, statuses = compute_card_value(resolver, m.group(1))
        for s in statuses:
            status_counter[s] += 1
        results.append((p, text, value))
        for l, s in zip([x for x in m.group(1).split("\n") if x.strip().startswith("-")], statuses):
            if s == "ok":
                pass
        # flag zero-word "ok" results for a look
        parts = value.split("; ")
        if any(part == "0" for part in parts):
            zero_word_flags.append((str(p), value))

    print(f"\nAlready has Source Word Count(s) line (skipped): {already_has}")
    print(f"Cards to update: {len(results)}")
    print(f"\nPer-source-line status breakdown: {dict(status_counter)}")
    print(f"\nZero-word 'ok' results (worth a look): {len(zero_word_flags)}")
    for path, val in zero_word_flags[:15]:
        print(f"  {val!r}  {path}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = OUT_DIR / "source_word_count_report.json"
    report_path.write_text(json.dumps({
        "total_cards": len(files), "already_has_line": already_has, "to_update": len(results),
        "status_breakdown": dict(status_counter), "zero_word_flags": zero_word_flags,
    }, indent=2), encoding="utf-8")
    print(f"\nWrote {report_path}")

    if args.report_only:
        print("\n--report-only: no card writes.")
        return

    written = 0
    for p, text, value in results:
        new_line = f"Source Word Count(s): {value}"
        if HEADER_IDEA_DATE_RE.search(text):
            new_text = HEADER_IDEA_DATE_RE.sub(lambda m: m.group(1) + "\n" + new_line, text, count=1)
        else:
            print(f"  !! no Idea Date line found, skipping: {p}")
            continue
        if args.dry_run:
            if written < 5:
                print(f"\n--- preview: {p.name} ---")
                print(new_text[:300])
            written += 1
            continue
        p.write_text(new_text, encoding="utf-8")
        written += 1

    print(f"\n{'Would write' if args.dry_run else 'Wrote'}: {written}")


if __name__ == "__main__":
    main()

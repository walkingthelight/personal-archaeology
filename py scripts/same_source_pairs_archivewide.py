#!/usr/bin/env python3
"""Archive-wide report of live cards that share a `source-uid` with another live card (Addendum 6 section 5).

Read only. Groups every `source-uid` carried by two or more live cards, expands each group into card pairs,
removes the 23 pairs already flagged among the 75 new cards (`resonance_new75_same_source_pairs_2026-10-05.jsonl`,
kind `same-source`), and reports the rest by category pair (Essays/Essays, Essays/Fiction, ...) and provenance,
listing every pair. Nothing is changed.

Output: Archive Index/same_source_pairs_archivewide_2026-10.md (chunked at 240 KB; refuses to overwrite unless --force).

Usage:
    ./same_source_pairs_archivewide.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 6)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import collections
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import paths  # noqa: E402
from pa import same_source_merge as ssm  # noqa: E402

AI = paths.ARCHIVE_INDEX
OUT = AI / "same_source_pairs_archivewide_2026-10.md"
CHUNK_BYTES = 240_000


def collect(cards):
    """cards: {path: text}. -> {source-uid: {path: provenance}} for source-uids carried by 2+ cards."""
    by = collections.defaultdict(dict)
    for path, text in cards.items():
        for line in cardtext.source_lines(text):
            p = ssm.parse_source_line(line)
            if p["uid"]:
                by[p["uid"]].setdefault(path, p["provenance"] or "unknown")
    return {u: d for u, d in by.items() if len(d) > 1}


def pairs_from(groups, excluded):
    """-> [(uid, path_a, path_b, provenance)] with `excluded` (set of frozenset path pairs) removed."""
    out = []
    for uid, d in sorted(groups.items()):
        for a, b in itertools.combinations(sorted(d), 2):
            if frozenset((a, b)) not in excluded:
                out.append((uid, a, b, d[a] if d[a] == d[b] else f"{d[a]}/{d[b]}"))
    return out


def category_pair(a, b):
    return " / ".join(sorted((a.split("/")[0], b.split("/")[0])))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if OUT.exists() and not args.force:
        print("output exists; use --force")
        return 1
    cards = {str(f.relative_to(paths.CATALOG)): f.read_text(encoding="utf-8") for f in [_p for _p in paths.CATALOG.rglob("*.md") if _p.relative_to(paths.CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]}
    excluded = set()
    for line in (AI / "resonance_new75_same_source_pairs_2026-10-05.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("kind") == "same-source":
            excluded.add(frozenset((r["a"]["path"], r["b"]["path"])))
    groups = collect(cards)
    pairs = pairs_from(groups, excluded)
    by_cat = collections.Counter(category_pair(a, b) for _u, a, b, _p in pairs)
    by_prov = collections.Counter(p for _u, _a, _b, p in pairs)
    by_both = collections.Counter((category_pair(a, b), p) for _u, a, b, p in pairs)
    cards_in = {x for _u, a, b, _p in pairs for x in (a, b)}
    L = ["# Same-source pairs across the whole archive (2026-10)", "",
         "Read only; nothing changed. A pair is two live cards that share a `source-uid` on a `## Source Files` line. "
         f"The {len(excluded)} pairs already flagged among the 75 new cards are excluded.", "",
         f"- Live cards scanned: **{len(cards):,}**",
         f"- `source-uid`s carried by 2+ cards: **{len(groups):,}** (before exclusion)",
         f"- Pairs after excluding the {len(excluded)} flagged pairs: **{len(pairs):,}**, involving **{len(cards_in):,}** cards", "",
         "## By category pair", "", "| Categories | Pairs |", "|---|---:|"]
    L += [f"| {k} | {v} |" for k, v in sorted(by_cat.items())]
    L += ["", "## By provenance", "", "| Provenance | Pairs |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in sorted(by_prov.items())]
    L += ["", "## By category pair and provenance", "", "| Categories | Provenance | Pairs |", "|---|---|---:|"]
    L += [f"| {k[0]} | {k[1]} | {v} |" for k, v in sorted(by_both.items())]
    L += ["", "## Pairs", "", "| Source-uid | Card A | Card B | Provenance |", "|---|---|---|---|"]
    L += [f"| `{u}` | {a} | {b} | {p} |" for u, a, b, p in pairs]
    text = "\n".join(L) + "\n"
    parts = [text[i:i + CHUNK_BYTES] for i in range(0, len(text), CHUNK_BYTES)] or [text]
    names = [OUT.name] + [f"same_source_pairs_archivewide_2026-10_part{i}.md" for i in range(2, len(parts) + 1)]
    for n, t in zip(names, parts):
        (AI / n).write_text(t, encoding="utf-8")
    print(f"groups {len(groups)}; pairs {len(pairs)} ({len(excluded)} excluded); categories {dict(by_cat)}")
    for n in names:
        print(f"{n}: {(AI / n).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
names_variants_csv.py

A spell-check style index of every person, place, organization and work named in the Journaling Summary cards
(`Catalog/Journaling`, the "## Names" lines), with a suggested correction where one is clear. The cards' names come
from transcribed speech, so the same name turns up garbled several ways ("Gate the Chorus" / "Gay Men's Chorus",
"Tupperman" / "Tepperman", "Maurice Crisis" / "Marie's Crisis").

Output `Archive Index/names_variants.csv`, one row per distinct name as written:
  Category, As Written, Cards (how many cards list it), Example Card,
  Correction (High Confidence), Possible Correction (Medium), Basis.
Corrections come from three sources, in this order:
  1. `Archive Index/name_corrections.json`: the curated, growing index (add entries there; high = safe to
     auto-correct, medium = likely, review first; category "any" applies everywhere);
  2. mechanical high: a name that differs from a more frequent form only by case, punctuation or spacing, or that carries a parenthetical annotation ("Boots (the dog)" -> "Boots");
  3. mechanical medium: multi-word names that are 82%+ similar to a more frequent name in the same category.
The cards themselves are not changed. Dry run (counts) unless --apply.

Usage:
    python3 "py scripts/names_variants_csv.py"
    python3 "py scripts/names_variants_csv.py" --apply

Project: Personal Archaeology — Names (Journaling)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only
"""
import argparse
import csv
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

JOURNALING = paths.CATALOG / "Journaling"
CORRECTIONS = paths.ARCHIVE_INDEX / "name_corrections.json"
OUT = paths.ARCHIVE_INDEX / "names_variants.csv"
CATEGORIES = ("Persons", "Places", "Organizations", "Works")
NAMES_RE = re.compile(r"^## Names\n(.*?)(?=^## )", re.S | re.M)
LINE_RE = re.compile(r"- ([^:]+): (.*)")
PAREN_RE = re.compile(r"\s*\([^()]*\)")


def split_items(text):
    """The comma-separated names on one Names line (commas inside parentheses do not split)."""
    return [i.strip() for i in re.split(r",\s*(?![^()]*\))", text) if i.strip() and i.strip().lower() not in ("none", "n/a")]


def collect(root=JOURNALING):
    """{category: Counter(name -> cards)}, {(category, name): [card relative paths]}."""
    counts = {c: Counter() for c in CATEGORIES}
    where = defaultdict(list)
    for p in sorted(root.rglob("*.md")):
        m = NAMES_RE.search(p.read_text(encoding="utf-8"))
        if not m:
            continue
        seen = set()
        for line in m.group(1).splitlines():
            mm = LINE_RE.match(line)
            if not mm or mm.group(1).strip() not in CATEGORIES:
                continue
            for item in split_items(mm.group(2)):
                if (mm.group(1).strip(), item) not in seen:
                    seen.add((mm.group(1).strip(), item))
                    counts[mm.group(1).strip()][item] += 1
                    where[(mm.group(1).strip(), item)].append(p.relative_to(root).as_posix())
    return counts, where


def key(name):
    """Comparison key: annotation removed; case, punctuation and spacing ignored."""
    s = PAREN_RE.sub("", name).lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", s)


def curated(path=CORRECTIONS):
    out = {}
    for e in json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []:
        if e["variant"] != e["correct"]:
            out[(e["category"], e["variant"])] = e
    return out


def suggest(counts, entries):
    """-> {(category, name): (correction, confidence, basis)}; only names that have one."""
    result = {}
    preferred = {e["correct"] for e in entries.values()}      # a curated correct form wins its group
    for cat in CATEGORIES:
        names = list(counts[cat])
        for n in names:
            e = entries.get((cat, n)) or entries.get(("any", n))
            if e:
                result[(cat, n)] = (e["correct"], e["confidence"], e["basis"])
        groups = defaultdict(list)
        for n in names:
            groups[key(n)].append(n)
        for variants in groups.values():
            clean = {v: PAREN_RE.sub("", v).strip() for v in variants}
            best = max(variants, key=lambda v: (v in preferred, v == clean[v], clean[v][:1].isupper(), counts[cat][v], len(clean[v])))
            target = clean[best]
            for v in variants:
                if (cat, v) not in result and v != target:
                    basis = "annotation removed" if clean[v] == target and v != clean[v] else \
                        "case, spacing or punctuation variant of a more common form"
                    result[(cat, v)] = (target, "high", basis)
        multi = [n for n in names if " " in PAREN_RE.sub("", n).strip() and (cat, n) not in result and n not in preferred
                 and not re.search(r"\d", n)]          # 'Mr. 1940' and 'Mr. 1960' are different characters
        for a in multi:
            ka = key(a)
            for b in names:
                if b == a or key(b) == ka or counts[cat][b] <= counts[cat][a] * 2 or " " not in b \
                        or abs(len(key(b)) - len(ka)) > 3:
                    continue
                if (cat, a) not in result and difflib.SequenceMatcher(None, ka, key(b)).ratio() >= 0.82:
                    result[(cat, a)] = (PAREN_RE.sub("", b).strip(), "medium",
                                        f"82%+ similar to '{b}', which appears on {counts[cat][b]} cards (unverified)")
    return result


def rows(counts, where, sugg):
    out = []
    for cat in CATEGORIES:
        for name in counts[cat]:
            corr, conf, basis = sugg.get((cat, name), ("", "", ""))
            out.append({"Category": cat, "As Written": name, "Cards": counts[cat][name], "Example Card": where[(cat, name)][0],
                        "Correction (High Confidence)": corr if conf == "high" else "",
                        "Possible Correction (Medium)": corr if conf == "medium" else "", "Basis": basis})
    has = lambda r: bool(r["Correction (High Confidence)"] or r["Possible Correction (Medium)"])  # noqa: E731
    out.sort(key=lambda r: (CATEGORIES.index(r["Category"]), not has(r),
                            (r["Correction (High Confidence)"] or r["Possible Correction (Medium)"]).lower() if has(r) else "",
                            r["As Written"].lower()))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help=f"write {OUT.name}")
    args = ap.parse_args()
    counts, where = collect()
    entries = curated()
    sugg = suggest(counts, entries)
    table = rows(counts, where, sugg)
    print(f"distinct names {len(table)}: " + ", ".join(f"{c} {len(counts[c])}" for c in CATEGORIES))
    print(f"high-confidence corrections {sum(1 for v in sugg.values() if v[1] == 'high')}; "
          f"possible (medium) {sum(1 for v in sugg.values() if v[1] == 'medium')}")
    unused = [k for k in entries if k not in sugg and (k[0] == "any" or k[1] in counts.get(k[0], {}))]
    print(f"curated entries whose variant no longer appears on any card: "
          f"{sum(1 for (c, v) in entries if not any(v in counts[x] for x in (CATEGORIES if c == 'any' else (c,))))}")
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    print(f"\nWrote {len(table)} rows to {OUT}")


if __name__ == "__main__":
    main()

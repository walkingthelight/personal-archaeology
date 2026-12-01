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

Carlos's own edits live in the two JSON files, never only in the CSV (the CSV is regenerated):
  name_corrections.json  spelling corrections (his entries have source "carlos"), plus "confirmed" (a name he marked
                         correct as written) and "rejected" (a suggestion he cleared);
  name_context.json      who a bare name refers to ("Bryan" -> Bryan Vanderhoof) and his notes. Context only: it is
                         never used to expand or change a name, so it is shown in its own column.
`--import-edits <csv>` reads a hand-edited copy of the CSV into those files (a name whose new value only extends
what is written, "Bryan" -> "Bryan Vanderhoof", is context, not a correction).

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
CONTEXT = paths.ARCHIVE_INDEX / "name_context.json"
OUT = paths.ARCHIVE_INDEX / "names_variants.csv"
H, P = "Correction (High Confidence)", "Possible Correction (Medium)"
ALWAYS_CONTEXT = {("Persons", "Lindsay"), ("Persons", "Joseph"), ("Persons", "Jonathan Elliott")}   # not extensions, still context
CATEGORIES = ("Persons", "Places", "Organizations", "Works")
NAMES_RE = re.compile(r"^## Names\n(.*?)(?=^## )", re.S | re.M)
LINE_RE = re.compile(r"- ([^:]+): (.*)")
PAREN_RE = re.compile(r"\s*\([^()]*\)")


def split_items(text):
    """The comma-separated names on one Names line (commas inside parentheses do not split)."""
    return [i.strip() for i in re.split(r",\s*(?![^()]*\))", text) if i.strip() and i.strip().lower() not in ("none", "n/a")]


def summary_cards(root=None):
    """(root, file) for every Summary card: Catalog/Journaling and the Summary cards under Catalog/Conversation."""
    if root is not None:
        return [(root, p) for p in sorted(root.rglob("*.md"))]
    out = [(JOURNALING, p) for p in sorted(JOURNALING.rglob("*.md"))]
    conv = JOURNALING.parent / "Conversation"
    out += [(conv, p) for p in sorted(conv.rglob("*.md")) if "Card Type: Summary" in p.read_text(encoding="utf-8")[:600]]
    return out


def collect(root=None):
    """{category: Counter(name -> cards)}, {(category, name): [card relative paths]}."""
    counts = {c: Counter() for c in CATEGORIES}
    where = defaultdict(list)
    for base, p in summary_cards(root):
        m = NAMES_RE.search(p.read_text(encoding="utf-8"))
        if not m:
            continue
        rel = p.relative_to(base).as_posix() if base == JOURNALING or root is not None else "Conversation/" + p.relative_to(base).as_posix()
        seen = set()
        for line in m.group(1).splitlines():
            mm = LINE_RE.match(line)
            if not mm or mm.group(1).strip() not in CATEGORIES:
                continue
            for item in split_items(mm.group(2)):
                if (mm.group(1).strip(), item) not in seen:
                    seen.add((mm.group(1).strip(), item))
                    counts[mm.group(1).strip()][item] += 1
                    where[(mm.group(1).strip(), item)].append(rel)
    return counts, where


def key(name):
    """Comparison key: annotation removed; case, punctuation and spacing ignored."""
    s = PAREN_RE.sub("", name).lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", s)


def curated(path=CORRECTIONS):
    """{(category, variant): entry} of usable corrections. Confirmed (variant == correct) and rejected
    (confidence "rejected") entries are returned by `marks`."""
    out = {}
    for e in json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []:
        if e["variant"] != e["correct"] and e["confidence"] != "rejected":
            out[(e["category"], e["variant"])] = e
    return out


def marks(path=CORRECTIONS):
    """({(category, name)} confirmed correct as written, {(category, name)} whose suggestion Carlos cleared)."""
    ok, no = set(), set()
    for e in json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []:
        if e["confidence"] == "rejected":
            no.add((e["category"], e["variant"]))
        elif e["variant"] == e["correct"]:
            ok.add((e["category"], e["variant"]))
    return ok, no


def context(path=CONTEXT):
    return {(e["category"], e["name"]): e for e in (json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else [])}


def suggest(counts, entries, confirmed=frozenset(), rejected=frozenset()):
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
    for k in list(result):
        if k in confirmed or k in rejected:
            del result[k]
    return result


def rows(counts, where, sugg, ctx=None, confirmed=frozenset()):
    out = []
    ctx = ctx or {}
    for cat in CATEGORIES:
        for name in counts[cat]:
            corr, conf, basis = sugg.get((cat, name), ("", "", ""))
            if (cat, name) in confirmed:
                basis = "confirmed correct as written (Carlos)"
            c = ctx.get((cat, name), {})
            out.append({"Category": cat, "As Written": name, "Cards": counts[cat][name], "Example Card": where[(cat, name)][0],
                        H: corr if conf == "high" else "", P: corr if conf == "medium" else "",
                        "Refers To (Context Only)": c.get("refers_to", ""), "Move To Category": c.get("move_to", ""),
                        "Note": c.get("note", ""), "Basis": basis})
    has = lambda r: bool(r[H] or r[P])  # noqa: E731
    out.sort(key=lambda r: (CATEGORIES.index(r["Category"]), not has(r), (r[H] or r[P]).lower() if has(r) else "",
                            r["As Written"].lower()))
    return out


AUTO_BASIS_PREFIXES = ("case, spacing", "annotation removed", "82%+ similar", "confirmed correct", "Carlos, ")


def auto_basis(text, known=frozenset()):
    """True for a Basis cell the script wrote itself (so it is not one of Carlos's notes)."""
    return not text.strip() or text.startswith(AUTO_BASIS_PREFIXES) or text in known


def is_context(cat, name, value):
    """A value that only extends the name as written ('Bryan' -> 'Bryan Vanderhoof') or is listed as context."""
    v, n = value.strip().lower(), name.strip().lower()
    return (cat, name) in ALWAYS_CONTEXT or (v != n and v.startswith(n) and len(v) > len(n) and v[len(n)] in " ,")


def import_edits(edited_csv, generated_rows, today="2026-11-30", known_bases=frozenset()):
    """Hand-edited CSV vs the generated rows -> (correction entries, context entries). Pure; nothing is written.
    A Basis cell counts as Carlos's note only when it differs from the generated one and is not text this script
    writes itself (`known_bases`: the curated entries' basis texts)."""
    gen = {(r["Category"], r["As Written"]): r for r in generated_rows}
    entries, ctx = [], []
    for r in edited_csv:
        k = (r["Category"], r["As Written"])
        g = gen.get(k)
        if g is None:
            continue
        new, old = r[H].strip(), g[H].strip()      # a medium suggestion you moved into the High column is accepted
        note = r.get("Basis", "") if r.get("Basis", "") != g["Basis"] and not auto_basis(r.get("Basis", ""), known_bases) else ""
        if new and new != old and is_context(*k, new):
            ctx.append({"category": k[0], "name": k[1], "refers_to": new, "note": note})
        elif new and new != old:
            e = {"category": k[0], "variant": k[1], "correct": new, "confidence": "high", "basis": "Carlos, " + today,
                 "source": "carlos"}
            if note:
                e["note"] = note
            entries.append(e)
            if note:
                ctx.append({"category": k[0], "name": k[1], "refers_to": "", "note": note})
        elif not new and (g[H].strip() or g[P].strip()) and not r[P].strip():
            entries.append({"category": k[0], "variant": k[1], "correct": "", "confidence": "rejected",
                            "basis": "suggestion cleared by Carlos, " + today, "source": "carlos"})
        elif note:
            ctx.append({"category": k[0], "name": k[1], "refers_to": "", "note": note})
    return entries, ctx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help=f"write {OUT.name}")
    ap.add_argument("--import-edits", metavar="CSV", help="read a hand-edited CSV into the two JSON files (use with --apply)")
    args = ap.parse_args()
    counts, where = collect()
    if args.import_edits:
        base = rows(counts, where, suggest(counts, curated(), *marks()), context(), marks()[0])
        with open(args.import_edits, encoding="utf-8", newline="") as f:
            known = {e["basis"] for e in json.loads(CORRECTIONS.read_text(encoding="utf-8"))["entries"]}
            new_entries, new_ctx = import_edits(list(csv.DictReader(f)), base, known_bases=known)
        print(f"edits read: {len(new_entries)} corrections / {len(new_ctx)} context or notes")
        if args.apply:
            data = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
            have = {(e["category"], e["variant"]) for e in new_entries}
            data["entries"] = [e for e in data["entries"] if (e["category"], e["variant"]) not in have] + new_entries
            CORRECTIONS.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            old = context()
            for c in new_ctx:
                old[(c["category"], c["name"])] = {**old.get((c["category"], c["name"]), {}), **{k: v for k, v in c.items() if v}}
            CONTEXT.write_text(json.dumps({"about": "Who a bare name refers to, and notes. Context only: never used to "
                                           "change a name.", "entries": list(old.values())}, indent=1, ensure_ascii=False),
                               encoding="utf-8")
        else:
            print("DRY RUN - nothing written. Re-run with --apply.")
            return
    entries = curated()
    confirmed, rejected = marks()
    sugg = suggest(counts, entries, confirmed, rejected)
    table = rows(counts, where, sugg, context(), confirmed)
    print(f"distinct names {len(table)}: " + ", ".join(f"{c} {len(counts[c])}" for c in CATEGORIES))
    print(f"confirmed as written {len(confirmed)}; suggestions cleared {len(rejected)}; context rows {len(context())}")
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

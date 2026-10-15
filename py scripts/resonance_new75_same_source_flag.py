#!/usr/bin/env python3
"""
resonance_new75_same_source_flag.py

Flags candidate pairs for the 75 new orphan-essay cards whose two cards draw on the same source
(Tagging and Resonance Prep — Spec for Code, Addendum 1, Part 8), so Carlos can see them before
they go through resonance: such a pair would be confirmed trivially and write a redundant
connection note. Report only; nothing is excluded from any file here and no card is modified.

Definition: two cards share a source when any `source-uid:` value on one card's `## Source
Files` lines equals any `source-uid:` value on the other's. Applied to both pair sets: the
existing 334 (phaseB_candidate_pairs_2026-10-03_with-orphan-essays.jsonl, pairs touching the 75)
and the widened 0.50 set (--widened, from resonance_new75_widen_pairs.py).

Cards with no `source-uid` on any line are handled separately: a pair where either card has
none, and whose backticked first-field identifiers (post id or filename; date-shaped values are
ignored) match, is listed as a heuristic candidate only. It is never treated as flagged.

Outputs (Archive Index/):
  resonance_new75_same_source_pairs_<date>.md      table grouped by shared source, counts, rescue analysis
  resonance_new75_same_source_pairs_<date>.jsonl   one row per flagged pair (and heuristic candidates)
  Sanity check: the first Part 6 example pair (Picard's Accent) is expected to be flagged.

Usage (add `--post-merge` once the same-source essay merges are applied):
    python3 resonance_new75_same_source_flag.py --widened "<Archive Index>/phaseB_candidate_pairs_new75_floor050_<date>.jsonl"

Project: Personal Archaeology — resonance batch runs
Status: active
Needs: stdlib only
"""
import argparse
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
PRINT_FILE = AI / "essay_print_orphans_2026-10-03.jsonl"
BASE_PAIRS = AI / "phaseB_candidate_pairs_2026-10-03_with-orphan-essays.jsonl"
SANITY = ("Fiction/Standalone Premises/Explaining Picard's Accent.md",
          "Essays/Media & Pop Culture Criticism/Why Does a Frenchman Sound British? (On Picard's Accent).md")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{2}\.\d{2}\.\d{4}$")


def source_lines(text):
    """-> list of dict(uid, ident (set of backticked non-date tokens), type, scope) from `## Source Files`."""
    m = re.search(r"^## Source Files\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    out = []
    for line in (m.group(1).splitlines() if m else []):
        if not line.startswith("- "):
            continue
        parts = [p.strip() for p in line[2:].split(" | ")]
        uid = re.search(r"source-uid:(\S+)", line)
        toks = {t for t in re.findall(r"`([^`]+)`", parts[0]) if not DATE_RE.match(t)}
        out.append({"uid": uid.group(1) if uid else None, "ident": toks,
                    "type": parts[1] if len(parts) > 1 else None, "scope": parts[2] if len(parts) > 2 else None})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--widened", required=True, help="the widened pairs file from resonance_new75_widen_pairs.py")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--post-merge", action="store_true",
                    help="after the Addendum 6 merges: base pairs naming a card that is no longer live are dropped and the "
                         "334-pair count is not required (the widened set must still contain every remaining base pair)")
    ap.add_argument("--suffix", default="", help="appended to the dated output file names (a same-day rebuild must not overwrite an earlier file)")
    args = ap.parse_args()

    new_paths = set()
    for line in PRINT_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            new_paths.add(f"Essays/{r['target_subfolder']}/{r['filename']}")
    base = {}
    for line in BASE_PAIRS.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["card_a"] in new_paths or r["card_b"] in new_paths:
            base[frozenset((r["card_a"], r["card_b"]))] = r
    wide = {}
    for line in Path(args.widened).read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            wide[frozenset((r["card_a"], r["card_b"]))] = r
    dropped = 0
    if args.post_merge:
        live_base = {k: r for k, r in base.items() if all((paths.CATALOG / c).exists() for c in k)}
        dropped = len(base) - len(live_base)
        print(f"post-merge: {dropped} of the 334 base pairs name a card that is no longer live; {len(live_base)} remain")
        base = live_base
    if len(new_paths) != 75 or (len(base) != 334 and not args.post_merge):
        raise SystemExit(f"STOP: expected 75 cards and 334 base pairs; got {len(new_paths)} / {len(base)}")
    if not set(base) <= set(wide):
        raise SystemExit(f"STOP: the widened set does not contain all base pairs ({len(set(base) - set(wide))} missing)")

    cards = {}
    for p in {c for k in wide for c in k}:
        text = (paths.CATALOG / p).read_text(encoding="utf-8")
        cards[p] = {"title": cardtext.parse_card(text)["title"], "lines": source_lines(text), "category": p.split("/")[0]}
    no_uid_cards = {p for p, c in cards.items() if not any(l["uid"] for l in c["lines"])}
    print(f"cards in play: {len(cards)}; with no source-uid on any line: {len(no_uid_cards)}")

    def uids(p):
        return {l["uid"] for l in cards[p]["lines"] if l["uid"]}

    def detail(p, shared):
        ls = [l for l in cards[p]["lines"] if l["uid"] in shared]
        return {"path": p, "title": cards[p]["title"], "category": cards[p]["category"],
                "scope": sorted({l["scope"] for l in ls if l["scope"]}), "provenance": sorted({l["type"] for l in ls if l["type"]})}

    flagged, heur = [], []
    for k, r in wide.items():
        a, b = r["card_a"], r["card_b"]
        shared = uids(a) & uids(b)
        row = {"card_a": a, "card_b": b, "similarity": r["similarity"], "mutual_nn": r["mutual_nn"],
               "in_base_334": k in base}
        if shared:
            row.update(kind="same-source", shared_source_uids=sorted(shared), a=detail(a, shared), b=detail(b, shared))
            flagged.append(row)
        elif a in no_uid_cards or b in no_uid_cards:
            ia = set().union(*(l["ident"] for l in cards[a]["lines"])) if cards[a]["lines"] else set()
            ib = set().union(*(l["ident"] for l in cards[b]["lines"])) if cards[b]["lines"] else set()
            if ia & ib:
                row.update(kind="heuristic-identifier-match", shared_identifiers=sorted(ia & ib))
                heur.append(row)

    flagged.sort(key=lambda r: (r["shared_source_uids"][0], -r["similarity"]))
    flag_keys = {frozenset((r["card_a"], r["card_b"])) for r in flagged}
    f_base = [r for r in flagged if r["in_base_334"]]
    in_flag = {c for r in flagged for c in (r["card_a"], r["card_b"]) if c in new_paths}

    # sanity check
    sane = frozenset(SANITY) in flag_keys
    sane_note = "flagged" if sane else "NOT flagged"
    if not sane:
        sc = [cards[p]["lines"] for p in SANITY if p in cards]
        sane_note += f" -- source lines: {sc}"

    # pair-less cards (no pair at 0.60), rescued by the widened floor only through same-source pairs
    pairless = [c for c in sorted(new_paths) if not any(c in k for k in base)]
    resc_ok, resc_ss_only, none_left = [], [], []
    for c in pairless:
        mine = [k for k in wide if c in k]
        good = [k for k in mine if k not in flag_keys]
        (resc_ok if good else resc_ss_only if mine else none_left).append(c)

    today = dt.date.today().isoformat()
    L = [f"# Same-source pairs for the 75 — report ({today})", "",
         "**By:** Claude Code (Tagging and Resonance Prep, Addendum 1, Part 8). Report only; nothing excluded from any file; no API call.", "",
         "A pair is flagged when the two cards share a `source-uid`. Carlos decides what happens to them.", "",
         "## Counts", "",
         f"- Flagged among the existing **334**: **{len(f_base)}**",
         f"- Flagged among the widened 0.50 set (**{len(wide)}**): **{len(flagged)}**",
         f"- Cards of the 75 in at least one flagged pair: **{len(in_flag)}**",
         f"- Of the {len(pairless)} pair-less cards (no pair at 0.60): rescued by the widened floor through at least one non-flagged pair **{len(resc_ok)}**; "
         f"rescued **only** through same-source pairs (do not count) **{len(resc_ss_only)}**; still none **{len(none_left)}**"
         + ("".join(f"\n  - only same-source: {c}" for c in resc_ss_only)),
         f"- Sanity check, *Explaining Picard's Accent* / *Why Does a Frenchman Sound British?*: **{sane_note}**",
         f"- Cards in these sets with no `source-uid` on any line: {len(no_uid_cards)}; pairs touching one: "
         f"{sum(1 for k in wide if k & no_uid_cards)}; heuristic identifier matches among them (not excluded): **{len(heur)}**",
         "- Archive-wide, `## Source Files` lines lacking a `source-uid`: 347 of 11,406 (the spec expected about 254; reported, not reconciled).", "",
         "## Flagged pairs, by shared source", ""]
    by_src = defaultdict(list)
    for r in flagged:
        by_src[r["shared_source_uids"][0]].append(r)
    for uid, rows in by_src.items():
        L += [f"### `{uid}` — {len(rows)} pair(s)", "",
              "| Sim | NN | In 334 | Card A | Card B | Scope A / B | Category A / B | Provenance |", "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            a, b = r["a"], r["b"]
            L.append(f"| {r['similarity']} | {'y' if r['mutual_nn'] else 'n'} | {'y' if r['in_base_334'] else 'n'} | "
                     f"{a['title']} (`{a['path']}`) | {b['title']} (`{b['path']}`) | {'/'.join(a['scope'])} / {'/'.join(b['scope'])} | "
                     f"{a['category']} / {b['category']} | {', '.join(sorted(set(a['provenance']) | set(b['provenance'])))} |")
        L.append("")
    L += ["## Heuristic candidates (no source-uid on at least one card; first-field identifier matches)", "",
          "Listed for Carlos only. Not excluded and not counted above.", ""]
    if heur:
        L += ["| Sim | In 334 | Card A | Card B | Shared identifier |", "|---|---|---|---|---|"]
        for r in sorted(heur, key=lambda r: -r["similarity"]):
            L.append(f"| {r['similarity']} | {'y' if r['in_base_334'] else 'n'} | {cards[r['card_a']]['title']} (`{r['card_a']}`) | "
                     f"{cards[r['card_b']]['title']} (`{r['card_b']}`) | {', '.join(r['shared_identifiers'])} |")
    else:
        L.append("None.")
    print("\n".join(L[:14]))
    if args.dry_run:
        print("(dry run — nothing written)")
        return
    (AI / f"resonance_new75_same_source_pairs_{today}{args.suffix}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (AI / f"resonance_new75_same_source_pairs_{today}{args.suffix}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in flagged + heur) + "\n", encoding="utf-8")
    print(f"wrote same-source report and jsonl ({len(flagged)} flagged, {len(heur)} heuristic)")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
writings_merge_write.py

Writings ingestion Step 1 hand-off: the dedup work (Steps 0-1b, adjudication
closed 2026-09-06) found ~72 existing archive cards that have a Writings-archive
file as an *additional* source — a draft, an earlier version, or the manuscript
behind a card currently cited only to a Day One / LiveJournal entry.

This script writes those matches into each card's `## Source Files` section per
the §7a schema (`- <ident> | writings | <scope> | <note>`), citation-only:
it records that the Writings file belongs to the card. The separate question
"is this Writings file a *fuller draft* that should replace the card's Detailed
Description?" is Desktop's per-merge read and happens after this.

Source of truth for the pairs:
    Briefs and Documentation/Writings Steps 0-1 — Results and Adjudication Lists.md
      - LIST B  (all verdicts: every flagged candidate is a confirmed dup,
                 minus the one false positive below)
      - LIST C — 🟢 STRONG (26)  ("treat like confirmed LIST B flags")
      + 6 human-decision items (RESOLVED table) — notes overridden below
      + `_Posts/Titan_bedrock #1` -> Bedrock.md  (held-out file, resolved)

Rules applied:
  * PDF-copy rule (Carlos): every confirmed-dup PDF has a non-PDF sibling in the
    same card cluster -> drop all `.pdf` candidates, don't count them.
  * `.gdoc` placeholders (LIST D) are out of scope -> skipped.
  * The single false positive is rejected (see REJECT).

Usage:
    python3 writings_merge_write.py            # dry run, full report
    python3 writings_merge_write.py --apply    # write the cards

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHAEOLOGY
ADJ = BASE / "Archive" / "Briefs and Documentation" / \
    "Writings Steps 0-1 — Results and Adjudication Lists.md"
IDEAS = BASE / "Archive" / "Catalog"
WRITINGS_ROOT = BASE / "Archive" / "Raw Source Data" / "Writings"
TODAY = "2026-09-07"

# --- the one embedding false positive Carlos rejected (RESOLVED table) --------
REJECT = {
    ("Essays/Self & Psychology/The Boys in the Basement Finally Spoke (On Letting Bryan Go).md",
     "_Submissions/Transcript_Video to Bryan 12-28 (edited).pdf"),
}

# --- 6 human-decision items: note text overrides the generic one -------------
HUMAN_NOTES = {
    "_Writing Class/_Sketches/SKETCH_2022-03-19_monologue.highland":
        "earlier monologue that Single Aisle was based on (Carlos, 2026-09-06)",
    "_Writing Class/_Sketches/SKETCH_2022-03-20_monologue (v2).highland":
        "earlier monologue that Single Aisle was based on (Carlos, 2026-09-06)",
    "Text_Animation about boundaries.docx":
        "earlier prose draft of _Animation_Boundaries.fountain, same animation "
        "script (Code-verified, 2026-09-06)",
    "paladincub/2008-04-08 oscar wilde.abw":
        "Carlos's 2008 blog post that became this essay (Code-verified "
        "paladincub/*.abw -> LJ-essay pattern, 2026-09-06)",
    "RB Exports/E17.docx":
        "earlier version of a piece catalogued here (Carlos, 2026-09-06)",
    "RB Exports/rhymersblock_08_09_25/E17.txt":
        "earlier version of a piece catalogued here (Carlos, 2026-09-06)",
}

# --- pairs not in the parsed lists ------------------------------------------
EXTRA_PAIRS = [
    ("Fiction/Character Studies & Vignettes/Bedrock.md",
     "_Posts/Titan_bedrock #1",
     "earlier, tighter draft of the same piece; shares its opening near-verbatim "
     "with the .highland above (Carlos, 2026-09-06)"),
]

STUB_MARKERS = ("(see Writings adjudication)", "(unresolved)",
                "(see writings adjudication)")


# ---------------------------------------------------------------- doc parsing
def parse_adjudication():
    """-> dict {card_relpath_or_name: [(writings_path, verdict, score)]}"""
    txt = ADJ.read_text(encoding="utf-8")
    pairs = defaultdict(list)

    # LIST B: from its heading to the B-WEAK detail heading
    b = txt.split("### LIST B — embedding-flagged", 1)[1]
    b = b.split("### LIST B-WEAK detail", 1)[0]
    card = None
    hdr = re.compile(r"^\*\*→ `(.+?)`\*\*")
    cand = re.compile(
        r"^- \[[ xX]\]\s+(?:[🟢🟡🔴]\s+)?(STRONG|MOD|WEAK)\s+`([0-9.]+)`\s+`(.+?)`")
    for ln in b.splitlines():
        m = hdr.match(ln)
        if m:
            card = m.group(1)
            continue
        m = cand.match(ln)
        if m and card:
            verdict, score, path = m.group(1), m.group(2), m.group(3)
            pairs[card].append((path, verdict, score))

    # LIST C — 🟢 STRONG block only
    c = txt.split("#### 🟢 STRONG — add to confirmed duplicates", 1)[1]
    c = c.split("#### 🟡 MODERATE", 1)[0]
    crow = re.compile(
        r"^- \[[ xX]\]\s+`([0-9.]+)`\s+`(.+?)`.*?→\s+`(.+?)`\s*$")
    for ln in c.splitlines():
        m = crow.match(ln)
        if m:
            score, path, cardname = m.group(1), m.group(2), m.group(3)
            pairs[cardname].append((path, "C-STRONG", score))

    return pairs


# ------------------------------------------------------------- card resolving
def build_card_index():
    by_rel, by_name = {}, defaultdict(list)
    for p in [_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        rel = str(p.relative_to(IDEAS))
        by_rel[rel] = p
        by_name[p.name].append(rel)
    return by_rel, by_name


def resolve_card(key, by_rel, by_name):
    """key is either a full relpath (LIST B) or a bare filename (LIST C)."""
    if key in by_rel:
        return key, None
    hits = by_name.get(key, [])
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, "no card file with that name"
    return None, f"ambiguous: {hits}"


# ------------------------------------------------------------- section writing
def existing_source_material(text):
    """The card's own prose citation line -> a structured original-source line,
    or None when the source *is* the Writings document we're merging."""
    m = re.search(r"\*\*Source material \(([^)]*)\)", text)
    if not m:
        return None
    inside = m.group(1).strip()
    dm = re.match(r"Day One,\s*([0-9./-]+)", inside, re.I)
    if dm:
        return (f"Day One `{dm.group(1)}`", "dayone", "whole",
                "card's original catalogued citation (see Detailed Description)")
    lm = re.match(r"LiveJournal,\s*([0-9./-]+)", inside, re.I)
    if lm:
        return (f"LiveJournal `{lm.group(1)}`", "livejournal", "whole",
                "card's original catalogued citation (see Detailed Description)")
    return None  # scripted sketch / short play / story / fragment / list


def get_sf_block(text):
    m = re.search(r"^##\s+Source Files\s*\n(.*?)(?=\n##\s|\Z)", text,
                  re.S | re.M)
    return m.group(1) if m else None


def sf_is_stub(block):
    if block is None:
        return True
    body = block.strip()
    if not body:
        return True
    return any(k in body for k in STUB_MARKERS)


def fmt_line(t):
    return f"- {t[0]} | {t[1]} | {t[2]} | {t[3]}\n"


def apply_section(text, section):
    if re.search(r"^##\s+Source Files\s*$", text, re.M):
        out = re.sub(r"^##\s+Source Files\s*\n.*?(?=\n##\s|\Z)",
                     section.rstrip() + "\n", text, count=1,
                     flags=re.S | re.M)
        return re.sub(r"(## Source Files\n(?:-[^\n]*\n)+)\n+(## )", r"\1\n\2", out)
    m = re.search(r"^##\s+(Open Questions|Questions|Five Questions)\s*$",
                  text, re.M)
    if m:
        return text[:m.start()] + section + "\n" + text[m.start():]
    return text.rstrip("\n") + "\n\n" + section


def bump_last_modified(text):
    # header is `Last Modified:` (pre-2026-09-08) or the §7a.1 block's
    # `Card Modified Date:` — bump whichever exists; never inject a second one.
    lines = text.split("\n")
    for i, ln in enumerate(lines[:6]):
        if ln.startswith(("Last Modified:", "Card Modified Date:")):
            lines[i] = ln.split(":", 1)[0] + f": {TODAY}"
            return "\n".join(lines)
    if lines and lines[0].startswith("Category:"):
        lines.insert(1, f"Card Modified Date: {TODAY}")
        return "\n".join(lines)
    return text


# ----------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    pairs = parse_adjudication()
    by_rel, by_name = build_card_index()

    dropped_pdf, rejected, unresolved, missing = [], [], [], []
    plan = {}  # card_relpath -> {"card": Path, "writings": [(path,verdict,score)]}

    def add(card_key, path, verdict, score):
        rel, err = resolve_card(card_key, by_rel, by_name)
        if not err and (rel, path) in REJECT:
            rejected.append((rel, path))
            return
        if path.lower().endswith(".pdf"):
            dropped_pdf.append((card_key, path))
            return
        if path.lower().endswith(".gdoc"):
            return
        if err:
            unresolved.append((card_key, path, err))
            return
        if not (WRITINGS_ROOT / path).exists():
            # keep going but note it
            plan.setdefault(rel, {"card": by_rel[rel], "writings": [],
                                  "warn": []})
            plan[rel]["warn"].append(f"writings file not found: {path}")
        d = plan.setdefault(rel, {"card": by_rel[rel], "writings": [],
                                  "warn": []})
        if path not in [w[0] for w in d["writings"]]:
            d["writings"].append((path, verdict, score))

    for card_key, cands in pairs.items():
        for path, verdict, score in cands:
            add(card_key, path, verdict, score)
    for card_key, path, note in EXTRA_PAIRS:
        add(card_key, path, "resolved", "-")

    # ---- build edits
    edits = []
    for rel, d in sorted(plan.items()):
        p = d["card"]
        text = p.read_text(encoding="utf-8")
        block = get_sf_block(text)
        orig = existing_source_material(text)

        wlines = []
        for path, verdict, score in d["writings"]:
            note = HUMAN_NOTES.get(path)
            if not note:
                if verdict == "resolved":
                    note = "Writings-archive match (Steps 0-1b dedup)"
                elif verdict == "C-STRONG":
                    note = (f"Writings dedup near-miss band, structurally "
                            f"confirmed same document (emb {score})")
                else:
                    note = (f"Writings dedup match (Step 1b {verdict}, "
                            f"emb {score})")
            wlines.append((f"`{path}`", "writings", "whole", note))

        if not sf_is_stub(block):
            # real existing section -> append only new writings paths
            have = block
            new = [w for w in wlines if w[0] not in have]
            if not new:
                continue
            section = "## Source Files\n" + block.strip("\n") + "\n" + \
                "".join(fmt_line(w) for w in new)
            mode = f"appended {len(new)} to existing section"
        else:
            rows = ([orig] if orig else []) + wlines
            section = "## Source Files\n" + "".join(fmt_line(w) for w in rows)
            mode = ("replaced stub" if block is not None else "created section")
            if orig:
                mode += " (+kept original citation)"

        new_text = apply_section(text, section)
        new_text = bump_last_modified(new_text)
        if new_text != text:
            edits.append((rel, mode, len(wlines), d.get("warn", []), new_text, p))

    # ---- report
    print(f"\nADJUDICATION PAIRS: {sum(len(v) for v in pairs.values())} "
          f"candidate rows across {len(pairs)} card keys\n")
    print(f"target cards with >=1 writings source: {len(plan)}")
    print(f"cards that will be edited:             {len(edits)}")
    print(f"PDF candidates dropped (PDF rule):     {len(dropped_pdf)}")
    print(f"false positives rejected:              {len(rejected)}")
    print(f"unresolved card names:                 {len(unresolved)}")
    warns = [(r, w) for r, m, n, ws, t, p in edits for w in ws]
    print(f"warnings (writings file not found):    {len(warns)}")

    print("\n--- EDITS ---")
    for rel, mode, n, ws, _, _ in edits:
        print(f"  [{n:>2} src] {mode:<42} {rel}")
        for w in ws:
            print(f"           ! {w}")

    if rejected:
        print("\n--- REJECTED (false positive) ---")
        for rel, path in rejected:
            print(f"  {rel}\n    x {path}")

    if unresolved:
        print("\n--- UNRESOLVED CARD NAMES ---")
        for k, path, err in unresolved:
            print(f"  {k}  ({err})\n    - {path}")

    if dropped_pdf:
        print("\n--- PDF CANDIDATES DROPPED ---")
        for rel, path in dropped_pdf:
            print(f"  {path:<75} -> {rel}")

    if not args.apply:
        print(f"\nDRY RUN — pass --apply to write {len(edits)} cards.")
        return

    for rel, mode, n, ws, new_text, p in edits:
        p.write_text(new_text, encoding="utf-8")
    print(f"\nWROTE {len(edits)} cards.")


if __name__ == "__main__":
    sys.exit(main())

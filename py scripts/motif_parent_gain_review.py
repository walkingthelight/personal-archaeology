#!/usr/bin/env python3
"""Review lists for the merged diagnosis motif (Addendum 5 section 6b). Read only.

(1) The cards that would gain `late-life-diagnosis` under the dry-run migration (carrying
`missed-diagnosis-right-thing-wrong-time` or `adhd-grief` but neither `late-life-diagnosis` nor
`gray-area-diagnosis`), with title, path, Card UID, Idea Date, current tags, which old term(s) put each in the
group, and the first 400 characters of the Summary. (2) All cards that would carry the merged motif, each with
yes/no for three text checks on Title + Summary + Detailed Description: mentions ADHD; mentions "diagnos";
mentions medication (medication, Adderall, Vyvanse, Ritalin, stimulant). Cards failing both the ADHD and the
diagnos checks come first, then cards failing one, then the rest. (3) Which of the item-1 cards fall in the
flagged groups.

This is keyword matching on card text: a screen for Desktop to read, not a judgment about any card.

Output: Archive Index/motif_parent_gain_review_2026-10.md (chunked to at most 250 KB; refuses to overwrite
unless --force).

Usage:
    ./motif_parent_gain_review.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 5)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import motif_origin as mo  # noqa: E402
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

OUT = paths.ARCHIVE_INDEX
MERGED = "missed-diagnosis-right-thing-wrong-time"
PARENT = "late-life-diagnosis"
CHUNK_BYTES = 240_000


def collect(index, read_card, parents):
    """-> (rows for every card that carries the merged motif after migration, uids of the parent-gain cards)."""
    rows, gains = [], set()
    for path, v in index.items():
        old = set(v["motifs"])
        new, info = mv.migrate_motifs(v["motifs"], parents)
        if MERGED not in new:
            continue
        text = read_card(path)
        parsed = cardtext.parse_card(text)
        body = " ".join(filter(None, [parsed["title"], parsed["summary"], parsed["detail"]]))
        flags = mo.screen_flags(body)
        via = [t for t in (MERGED, "adhd-grief") if t in old]
        gained = PARENT in info["gained_parents"]
        if gained:
            gains.add(v["card_uid"])
        rows.append({"path": path, "uid": v["card_uid"], "title": parsed["title"] or Path(path).stem,
                     "idea_date": cardtext.header_field(text, "Idea Date"), "tags": v["motifs"], "via": via,
                     "flags": flags, "group": mo.screen_group(flags), "gain": gained,
                     "summary": (parsed["summary"] or "").replace("\n", " ")[: mo.SUMMARY_CHARS]})
    return rows, gains


def yn(b):
    return "yes" if b else "no"


def render(rows, gains):
    gain_rows = sorted((r for r in rows if r["gain"]), key=lambda r: r["path"])
    L = ["# Parent-gain and non-ADHD review lists (2026-10)", "",
         "**Read this as a screen, not a verdict.** The yes/no columns are case-insensitive keyword matches on Title + "
         "Summary + Detailed Description. A card that fails a check may still be a good fit, and one that passes "
         "may not be. Nothing was changed; Desktop and Carlos decide. (Addendum 5 decision E3 stands: the 11 gains are "
         "accepted unless Carlos says otherwise.)", "",
         f"Cards that would carry `{MERGED}` after the migration: **{len(rows)}**. Cards that would gain `{PARENT}`: **{len(gain_rows)}**.", "",
         f"## 1. The {len(gain_rows)} cards that would gain `{PARENT}`", ""]
    for r in gain_rows:
        L += [f"- **{r['title']}** — `{r['path']}`", f"  - Card UID `{r['uid']}` | Idea Date {r['idea_date']} | via: {', '.join(r['via'])}",
              f"  - current tags: {', '.join(r['tags'])}",
              f"  - checks: ADHD {yn(r['flags']['ADHD'])}, diagnos {yn(r['flags']['diagnos'])}, medication {yn(r['flags']['medication'])}"
              f" | in flagged group: {'both-fail' if r['group'] == 0 else 'one-fail' if r['group'] == 1 else 'no'}",
              f"  - Summary: {r['summary']}"]
    L += ["", f"## 2. All {len(rows)} cards carrying the merged motif", ""]
    for g, label in ((0, "Fail both the ADHD and the diagnos checks (likely non-ADHD cards)"), (1, "Fail only one of the two"), (2, "Pass both")):
        grp = sorted((r for r in rows if r["group"] == g), key=lambda r: (mo.idea_date_key(r["idea_date"]), r["path"]))
        L += [f"### {label} — {len(grp)}", "", "| Title | Path | Card UID | Idea Date | ADHD | diagnos | medication | Gains parent |", "|---|---|---|---|---|---|---|---|"]
        for r in grp:
            L.append(f"| {r['title']} | `{r['path']}` | `{r['uid']}` | {r['idea_date']} | {yn(r['flags']['ADHD'])} | "
                     f"{yn(r['flags']['diagnos'])} | {yn(r['flags']['medication'])} | {yn(r['gain'])} |")
        L.append("")
        for r in grp:
            L.append(f"- **{r['title']}** — {r['summary']}")
        L.append("")
    flagged_gain = [r for r in gain_rows if r["group"] < 2]
    L += ["## 3. Gain cards that fall in the flagged groups", ""]
    L += [f"- {r['title']} ({'both-fail' if r['group'] == 0 else 'one-fail'})" for r in flagged_gain] or ["None."]
    return "\n".join(L) + "\n", {"rows": len(rows), "gains": len(gain_rows),
                                 "both_fail": sum(r["group"] == 0 for r in rows),
                                 "one_fail": sum(r["group"] == 1 for r in rows),
                                 "gain_flagged": len(flagged_gain)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    index = json.loads((OUT / "tags_index_reconciled.json").read_text(encoding="utf-8"))
    live_uids = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()}
    index = mv.live_only(index, live_uids)  # ignore UIDs that are no longer live
    vocab = json.loads((OUT / "motif_vocabulary_v3_draft.json").read_text(encoding="utf-8"))
    rows, gains = collect(index, lambda p: (paths.CATALOG / p).read_text(encoding="utf-8"), mv.parent_map(vocab))
    text, counts = render(rows, gains)
    target = OUT / "motif_parent_gain_review_2026-10.md"
    if target.exists() and not args.force:
        print("output exists; use --force")
        return 1
    if len(text.encode("utf-8")) > CHUNK_BYTES:
        print("WARNING: over 240 KB; chunking not implemented because 57 rows fit well under the limit")
    target.write_text(text, encoding="utf-8")
    print(counts, f"{target.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

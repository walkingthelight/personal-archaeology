#!/usr/bin/env python3
"""Eponymous-card report (Addendum 7 section 4). Read only.

For every active motif (186) and candidate (10): the cards whose title is, contains, or is close to the motif
name (up to 3, exact first), including the older cards removed by the Addendum 6 merges (read from the merge log,
marked `removed in merge; survivor = <title>`). Per card: title, path, Card UID, Idea Date, match type, whether it
carries the motif, the first 500 characters of the Summary and the first 700 of the Detailed Description. Per motif:
the current definition, confidence, count and carrying-card count. A summary table comes first; motifs with an exact
match whose definition shares no content word with the card's Summary (a cheap drift flag) are listed first.

Title matching only: a screen for Desktop to read, not a judgment about any definition.

Output: Archive Index/motif_eponymous_cards_2026-10.md (chunked at 240 KB; refuses to overwrite unless --force).

Usage:
    ./motif_eponymous_cards.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 7)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import motif_origin as mo  # noqa: E402
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
OUT = AI / "motif_eponymous_cards_2026-10.md"
LOG = AI / "same_source_merge_2026-10"
CHUNK_BYTES = 240_000
MAX_MATCHES = 3
ORDER = {"exact": 0, "contained": 1, "close": 2}


def find_matches(motif_tokens, cards):
    """cards: [{title, ...}] -> up to MAX_MATCHES (card, match type), exact first, then contained, then close."""
    hits = []
    for c in cards:
        t = mo.match_type(motif_tokens, c["tokens"])
        if t:
            hits.append((ORDER[t], c["title"], c, t))
    hits.sort(key=lambda h: (h[0], h[1]))
    return [(c, t) for _o, _title, c, t in hits[:MAX_MATCHES]]


def load_cards(index, plan):
    """Live cards (title from the filename) plus the cards removed by the merges (from the merge log)."""
    cards = []
    uid_by_path = {}
    for line in paths.CARD_UID_INDEX.open(encoding="utf-8"):
        r = json.loads(line)
        uid_by_path[r["path"]] = r["uid"]
    for path in uid_by_path:
        title = Path(path).stem
        cards.append({"title": title, "path": path, "tokens": mo.title_tokens(title), "removed": False, "uid": uid_by_path[path]})
    for n, p in enumerate(plan["pairs"], start=1):
        d = LOG / f"pair_{n:02d}"
        older = next(d.glob("older__*.md"))
        rows = json.loads((d / "index_rows.json").read_text(encoding="utf-8"))["older"]
        cards.append({"title": p["older"]["title"], "path": p["older"]["path"], "tokens": mo.title_tokens(p["older"]["title"]),
                      "removed": True, "survivor_title": p["survivor"]["title"], "uid": p["older"]["card_uid"],
                      "snapshot": older, "tags": (rows.get("tags_index_reconciled") or {}).get("motifs", [])})
    return cards


def card_details(c, motif, index):
    text = c["snapshot"].read_text(encoding="utf-8") if c["removed"] else (paths.CATALOG / c["path"]).read_text(encoding="utf-8")
    p = cardtext.parse_card(text)
    tagged = motif in c["tags"] if c["removed"] else motif in index.get(c["path"], {}).get("motifs", [])
    return {"idea_date": cardtext.header_field(text, "Idea Date"), "summary": (p["summary"] or "").replace("\n", " "),
            "detail": (p["detail"] or "").replace("\n", " "), "tagged": tagged}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if OUT.exists() and not args.force:
        print("output exists; use --force")
        return 1
    index = json.loads((AI / "tags_index_reconciled.json").read_text(encoding="utf-8"))
    vocab = json.loads((AI / "motif_vocabulary_v3_draft.json").read_text(encoding="utf-8"))
    cands = json.loads((AI / "motif_candidates.json").read_text(encoding="utf-8"))
    plan = json.loads((AI / "same_source_merge_plan_2026-10.json").read_text(encoding="utf-8"))
    cards = load_cards(index, plan)
    counts = mv.count_terms(index)
    motifs = [{"term": v["term"], "definition": v["definition"], "confidence": v["confidence"], "kind": "active"} for v in vocab] + \
             [{"term": c["term"], "definition": c["definition"], "confidence": "candidate", "kind": "candidate"} for c in cands]
    results = []
    for m in motifs:
        matches = find_matches(mo.title_tokens(m["term"], drop_parenthetical=False), cards)
        det = [(c, t, card_details(c, m["term"], index)) for c, t in matches]
        exact = [(c, t, d) for c, t, d in det if t == "exact"]
        drift = bool(exact) and not any(mo.shares_content_word(m["definition"], d["summary"]) for _c, _t, d in exact)
        results.append({**m, "carrying": counts[m["term"]], "matches": det, "drift": drift,
                        "best": det[0][1] if det else None})
    exact_ms = [r for r in results if r["best"] == "exact"]
    other_ms = [r for r in results if r["best"] in ("contained", "close")]
    none_ms = [r for r in results if r["best"] is None]
    untagged = sum(1 for r in exact_ms for c, t, d in r["matches"] if t == "exact" and not d["tagged"])
    L = ["# Eponymous cards for every motif (2026-10)", "",
         "Title matching only: a screen for Desktop to read, not a judgment about any definition. Titles and motif terms are lowercased, "
         "stripped of a trailing parenthetical (titles) and punctuation, split on spaces and hyphens, and stopwords dropped. "
         "**exact** = equal token sequences; **contained** = the motif's tokens are a contiguous run in the title; **close** = Jaccard of the token sets >= 0.8. "
         "Cards removed by the Addendum 6 merges are included and marked. The drift flag is a cheap word-overlap check "
         "(no 5+ letter content word, compared by 5-letter stem, shared between the definition and the card's Summary).", "",
         f"- Motifs checked: **{len(results)}** ({sum(r['kind'] == 'active' for r in results)} active, {sum(r['kind'] == 'candidate' for r in results)} candidates)",
         f"- With at least one **exact** match: **{len(exact_ms)}**",
         f"- With a contained or close match only: **{len(other_ms)}**",
         f"- With none: **{len(none_ms)}**",
         f"- Exact-match cards **not tagged** with their own motif: **{untagged}** of {sum(1 for r in exact_ms for _c, t, _d in r['matches'] if t == 'exact')}",
         f"- Exact matches flagged for drift (no shared content word): **{sum(r['drift'] for r in exact_ms)}**", ""]
    sections = []

    def render(r):
        B = [f"### `{r['term']}` ({r['kind']}; confidence {r['confidence']}; count {r['carrying']}; carrying cards {r['carrying']})" + ("  **DRIFT FLAG**" if r["drift"] else ""),
             f"- Definition: {r['definition']}"]
        if not r["matches"]:
            B.append("- No title match.")
        for c, t, d in r["matches"]:
            removed = f" — removed in merge; survivor = {c['survivor_title']}" if c["removed"] else ""
            B += [f"- **{c['title']}** ({t}{removed})", f"  - `{c['path']}` | Card UID `{c['uid']}` | Idea Date {d['idea_date']} | carries this motif: {'yes' if d['tagged'] else 'NO'}",
                  f"  - Summary: {d['summary'][:500]}", f"  - Detail: {d['detail'][:700]}"]
        return "\n".join(B) + "\n"

    for heading, group in (("Exact match, definition shares no content word with the card's Summary (drift flag)", [r for r in exact_ms if r["drift"]]),
                           ("Other exact matches", [r for r in exact_ms if not r["drift"]]),
                           ("Contained or close matches only", other_ms), ("No match", none_ms)):
        sections.append(f"\n## {heading} ({len(group)})\n")
        sections += [render(r) for r in sorted(group, key=lambda r: r["term"])]
    parts, cur = [], "\n".join(L) + "\n"
    for piece in sections:
        if len((cur + piece).encode()) > CHUNK_BYTES:
            parts.append(cur)
            cur = ""
        cur += piece + "\n"
    parts.append(cur)
    names = [OUT.name] + [f"motif_eponymous_cards_2026-10_part{i}.md" for i in range(2, len(parts) + 1)]
    for n, t in zip(names, parts):
        (AI / n).write_text(t, encoding="utf-8")
    print(f"motifs {len(results)}; exact {len(exact_ms)} (drift {sum(r['drift'] for r in exact_ms)}); contained/close only {len(other_ms)}; none {len(none_ms)}; "
          f"exact-match cards not tagged with own motif {untagged}")
    for n in names:
        print(f"{n}: {(AI / n).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

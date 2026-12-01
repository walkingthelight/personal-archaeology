#!/usr/bin/env python3
"""Origin-card lookup for eight motifs whose meaning is uncertain (Addendum 5 section 6).

For each motif: (1) up to 8 carrying cards sorted by Idea Date ascending (unknown last), the earliest
marked (ties said so), with title, folder, Idea Date, Card Created Date, Card UID and the first 400 characters
of the Summary; (2) the first proposer recorded in `tag_candidates_queue.json` and its backups, or "not
recorded"; (3) up to 10 live cards across the Catalog whose title contains a keyword from the motif name
(words of 4+ letters minus the, and, of, not, vs, with; `four-33` also tries 4'33, 4:33, 433), best match
first, with whether each carries the motif. Read only on all cards and indexes.

Output (Archive Index/, chunked to at most 250 KB, refuses to overwrite unless --force):
motif_origin_cards_2026-10.md (+ _part2... if needed) and motif_origin_cards_2026-10_index.md; with `--set b`
(proxy-argument, glasses-in-dreams, inner-hearing-music) the same under `motif_origin_cards_2026-10_b...`.

Usage:
    ./motif_origin_cards.py [--force] [--set a|b]

Project: Personal Archaeology — tagging prep (Addendum 5)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext  # noqa: E402
from pa import motif_origin as mo  # noqa: E402
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

OUT = paths.ARCHIVE_INDEX
MOTIF_SETS = {  # Addendum 5 section 6 (a) and Addendum 7 section 5 (b)
    "a": ["thermostat-theory", "little-charges", "powerleveling", "no-boom-noting-vs-wanting", "no-could-no-try",
          "that-which-you-manifest-lies-in-front-of-you", "four-33-as-active-engagement", "hijacking-the-familiar"],
    "b": ["proxy-argument", "glasses-in-dreams", "inner-hearing-music"]}
MOTIFS = MOTIF_SETS["a"]
CHUNK_BYTES = 240_000
MAX_CARRYING, MAX_TITLE_MATCHES = 8, 10


def card_info(path, uid):
    t = (paths.CATALOG / path).read_text(encoding="utf-8")
    parsed = cardtext.parse_card(t)
    return {"path": path, "title": parsed["title"] or Path(path).stem, "folder": str(Path(path).parent),
            "idea_date": cardtext.header_field(t, "Idea Date"),
            "created": cardtext.header_field(t, "Card Created Date"), "uid": uid,
            "summary": (parsed["summary"] or "").replace("\n", " ")[: mo.SUMMARY_CHARS]}


def proposers(motif):
    """First proposer in the queue and its backups: [(file, proposed_by, date)], earliest date first."""
    hits = []
    for f in sorted(glob.glob(str(OUT / "tag_candidates_queue*.json"))):
        for r in json.loads(Path(f).read_text(encoding="utf-8")).get("motif_candidates", []):
            if r["term"] == motif:
                hits.append((Path(f).name, r["proposed_by"], r.get("date")))
    return sorted(hits, key=lambda h: (h[2] or "", h[0]))


def build(index, titles):
    sections = []
    for motif in MOTIFS:
        carrying = [(p, v["card_uid"]) for p, v in index.items() if motif in v["motifs"]]
        infos = [card_info(p, u) for p, u in carrying]
        ordered, earliest, tie = mo.order_cards(infos)
        L = [f"## `{motif}`", "", f"### 1. Carrying cards ({len(infos)}; up to {MAX_CARRYING} shown, by Idea Date)", ""]
        if not infos:
            L.append("No live card carries this motif.")
        for c in ordered[:MAX_CARRYING]:
            mark = " **EARLIEST**" + (" (tie)" if tie else "") if c["path"] in earliest else ""
            L += [f"- **{c['title']}**{mark}", f"  - path: `{c['folder']}` | Idea Date: {c['idea_date']} | "
                  f"Card Created Date: {c['created']} | Card UID: `{c['uid']}`", f"  - Summary: {c['summary']}"]
        if tie:
            L += ["", f"{len(earliest)} cards share the earliest Idea Date; all are marked."]
        if not earliest and infos:
            L += ["", "No carrying card has a known Idea Date."]
        hits = proposers(motif)
        L += ["", "### 2. Proposer evidence", ""]
        if hits:
            first = hits[0]
            L.append(f"**First proposer:** `{first[1]}` ({first[2]}, in `{first[0]}`)")
            others = sorted({h[1] for h in hits} - {first[1]})
            if others:
                L.append(f"Other proposers recorded: {', '.join(f'`{o}`' for o in others)}")
        else:
            L.append("Not recorded (the term is not in `tag_candidates_queue.json` or its backups).")
        kws = mo.keywords(motif)
        scored = []
        for path, title in titles:
            hit = mo.title_matches(title, kws)
            if hit:
                scored.append((-len(hit), path, title, hit))
        scored.sort()
        carrying_paths = {p for p, _ in carrying}
        L += ["", f"### 3. Keyword title matches (keywords: {', '.join(f'`{k}`' for k in kws)}; "
              f"{len(scored)} matching titles, best {MAX_TITLE_MATCHES} shown)", ""]
        for _n, path, title, hit in scored[:MAX_TITLE_MATCHES]:
            L.append(f"- **{title}** — `{str(Path(path).parent)}` — matches {', '.join(hit)} — "
                     f"{'TAGGED with this motif' if path in carrying_paths else 'not tagged'}")
        L.append("")
        sections.append((motif, len(infos), earliest, hits, "\n".join(L)))
    return sections


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--set", choices=sorted(MOTIF_SETS), default="a", help="which motif list (a: Addendum 5, b: Addendum 7)")
    args = ap.parse_args()
    global MOTIFS
    MOTIFS = MOTIF_SETS[args.set]
    tag = "" if args.set == "a" else "_b"
    index = json.loads((OUT / "tags_index_reconciled.json").read_text(encoding="utf-8"))
    live_uids = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()}
    index = mv.live_only(index, live_uids)  # ignore UIDs that are no longer live
    titles = [(str(p.relative_to(paths.CATALOG)), p.stem) for p in sorted([_p for _p in paths.CATALOG.rglob("*.md") if _p.relative_to(paths.CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]])]
    sections = build(index, titles)
    header = (f"# Origin cards for {len(MOTIFS)} motifs (2026-10{tag})\n\nRead-only report for Desktop and Carlos (Addendum 5 section 6). "
              "**Limits:** `Idea Date` is the date of the underlying source, not when the motif was first tagged, so "
              "\"earliest\" means earliest source, not earliest tagging. The queue records only terms proposed during "
              "the August 2026 tagging pass; motifs created before it have no proposer. Keyword title matches are "
              "string matches on the card title (filename), best match first; short common words (for example `that`, "
              "`which`, `little`) make some lists noisy. Nothing was changed.\n")
    chunks, cur = [], ""
    for *_x, text in sections:
        if cur and len((cur + text).encode("utf-8")) > CHUNK_BYTES:
            chunks.append(cur)
            cur = ""
        cur += text + "\n"
    chunks.append(cur)
    names = [f"motif_origin_cards_2026-10{tag}.md"] + [f"motif_origin_cards_2026-10{tag}_part{i}.md" for i in range(2, len(chunks) + 1)]
    idx_name = f"motif_origin_cards_2026-10{tag}_index.md"
    if not args.force and any((OUT / n).exists() for n in names + [idx_name]):
        print("outputs exist; use --force")
        return 1
    idx = ["# Origin cards index (2026-10)", "", "| Motif | Carrying cards | Earliest by Idea Date | First proposer | File |", "|---|---:|---|---|---|"]
    ci = 0
    for motif, n, earliest, hits, _t in sections:
        chunk_no = next(i for i, c in enumerate(chunks) if f"## `{motif}`" in c)
        idx.append(f"| {motif} | {n} | {', '.join(Path(e).stem for e in earliest) or 'none'} | "
                   f"{Path(hits[0][1]).stem if hits else 'not recorded'} | {names[chunk_no]} |")
    for name, c in zip(names, chunks):
        (OUT / name).write_text(header + "\n" + c, encoding="utf-8")
    (OUT / idx_name).write_text("\n".join(idx) + "\n", encoding="utf-8")
    for n in names + [idx_name]:
        print(f"{n}: {(OUT / n).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

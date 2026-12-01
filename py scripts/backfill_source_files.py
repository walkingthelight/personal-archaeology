#!/usr/bin/env python3
"""
backfill_source_files.py

§7a / §7a.1 full-archive backfill (Excavation Part 3 §7a "Backfill scope",
CONFIRMED Carlos 2026-09-06). Two one-time passes over every card in
Just_The_Ideas/Ideas/:

  1. `## Source Files` — every card without the section gets one.

     PRIMARY: join the card's H1 title to the drafting pipeline's own output
     (`dtc_drafts.json` 2,585 · `essay_drafts.json` 1,053 ·
     `fiction_worthy_summaries.json` 609). Those records carry the exact
     source the draft was written from — a Day One UUID or a LiveJournal
     post/comment id — so the structured line is an exact, verified id, not
     a re-guess from the prose date. (~3,990 of ~4,050 cards resolve this way;
     dtc/dayone keys verify 2448/2448 against dayone_master, dtc/lj 137/137,
     essay post-only 949/949.)

     FALLBACK: cards with no draft record (chat-pitch premises, grab-bag
     collections, a few renamed cards) go through
     `tag_source_resolvability.py`'s `extract_citation()` + `classify()` on
     the prose `**Source material (...)**` / `*Source: ...*` line.

  2. `Last Modified:` header — every card without the line gets one:
       - card already had a `## Source Files` section (the 2026-09-06
         `tag_source_resolvability.py` run) -> `2026-09-06`
       - card gets its section from THIS backfill -> `unknown (pre-2026-09-06)`
         (spec: deriving a structured line from data already in the card /
         pipeline is bookkeeping, not a content edit; no git history, mtime
         unreliable)
     Cards already carrying `Last Modified:` are left untouched.

Nothing in Title / Summary / Detailed Description / Open Questions is touched.

Usage:
    python3 backfill_source_files.py --dry-run
    python3 backfill_source_files.py --dry-run --spot-check 20
    python3 backfill_source_files.py

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tag_source_resolvability as T   # noqa: E402

BASE = T.BASE
IDEAS = T.IDEAS
JTI = T.JTI
REPORT = JTI / "source_files_backfill_report.json"

TODAY = "2026-09-07"
SF_DATE = "2026-09-06"
BACKFILL_DATE = "unknown (pre-2026-09-06)"

DRAFT_SOURCES = [
    (JTI / "dtc_drafts.json", "dtc"),
    (JTI / "essay_drafts.json", "essay"),
    (JTI / "fiction_worthy_summaries.json", "fic"),
]
# lower-confidence: raw parsed batch output keyed by `post_<id>`. Only consulted
# when the authoritative files above have no title match, and only on a unique
# + date-consistent hit. LiveJournal only (post_id is directly in the key).
PARSED_SOURCES = [
    JTI / "essay_draft_parsed.json",
    JTI / "fiction_scoring_parsed.json",
]
PARSED_KEY_RE = re.compile(r"^post_(\d{3,9})$")

H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)
Q_HEADER_RE = re.compile(r"^##\s+(?:Open Questions|Questions|Five Questions)\b",
                         re.M)
SF_HEADER_RE = re.compile(r"^##\s+Source Files\s*$", re.M)
PROSE_DATE_RE = re.compile(r"\*\*Source material \([^)]*?(\d{1,2}\.\d{1,2}\.\d{4})")


def norm_title(s):
    return T.norm_title(s)


# ---------------------------------------------------------------- draft index
def build_draft_index():
    idx = defaultdict(list)
    for path, kind in DRAFT_SOURCES:
        for r in json.loads(path.read_text(encoding="utf-8")):
            title = (r.get("title") or "").strip()
            if not title:
                continue
            if kind == "dtc":
                rec = {"kind": kind, "source": r.get("source"),
                       "pid": r.get("key"), "cid": None, "date": r.get("date")}
            else:
                rec = {"kind": kind, "source": "livejournal",
                       "pid": r.get("post_id"), "cid": r.get("comment_id"),
                       "date": r.get("date")}
            idx[norm_title(title)].append(rec)
    return idx


def build_parsed_index():
    """{norm_title: set(post_id)} from the raw parsed batch output."""
    idx = defaultdict(set)
    for path in PARSED_SOURCES:
        if not path.exists():
            continue
        for k, v in json.loads(path.read_text(encoding="utf-8")).get(
                "parsed", {}).items():
            m = PARSED_KEY_RE.match(k)
            t = (v.get("title") or "").strip()
            if m and t:
                idx[norm_title(t)].add(int(m.group(1)))
    return idx


def resolve_from_draft(rec, corpora):
    """rec -> (ident, prov, scope, note) using the pipeline's own source id."""
    lj_ids, _, do_uuids, _, _ = corpora
    src = (rec.get("source") or "").lower()
    if src == "dayone":
        u = str(rec["pid"] or "").upper()
        ok = u in do_uuids
        return (f"Day One `{u}`", "dayone", "whole",
                "resolved — drafting-pipeline source, UUID present in dayone_master"
                if ok else
                f"drafting-pipeline source; UUID {u} not in dayone_master — verify")
    # livejournal
    pid, cid = rec.get("pid"), rec.get("cid")
    extra = rec.get("extra_comments") or []
    if extra:
        ok = str(pid) in lj_ids
        clist = ", ".join(f"`{c}`" for c in extra)
        return (f"LiveJournal post `{pid}` (+ author comments {clist})",
                "livejournal", "whole",
                "resolved — drafting-pipeline source (post + Carlos's own "
                "comment thread on it); post_id "
                + ("present in the export" if ok else f"{pid} not in the export"))
    if cid:
        note = ("resolved — drafting-pipeline source (LiveJournal comment; "
                "comment bodies aren't in posts-json, so the id is unverified "
                "but pipeline-authoritative)")
        return (f"LiveJournal comment `{cid}` on post `{pid}`", "livejournal",
                "whole", note)
    ok = str(pid) in lj_ids
    return (f"LiveJournal post `{pid}`", "livejournal", "whole",
            "resolved — drafting-pipeline source, post_id present in the export"
            if ok else
            f"drafting-pipeline source; post_id {pid} not in the export — verify")


def prose_iso(card_text):
    """The card's own MM.DD.YYYY prose date as ISO, or None."""
    m = PROSE_DATE_RE.search(card_text)
    if not m:
        return None
    mo, d, y = m.group(1).split(".")
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"


def pick_rec(recs, card_text):
    """Collision: >1 draft record for this title.
    - all share one LiveJournal post_id (post + its own comment thread, the
      common 'Carlos continues in the comments' shape) -> merge into one line
    - else disambiguate by the card's own prose MM.DD.YYYY date
    """
    uniq = {(r["source"], str(r["pid"]), str(r["cid"])): r for r in recs}
    recs = list(uniq.values())
    if len(recs) == 1:
        return recs[0], "unique"

    srcs = {r["source"] for r in recs}
    pids = {str(r["pid"]) for r in recs}
    if srcs == {"livejournal"} and len(pids) == 1:
        cids = sorted({str(r["cid"]) for r in recs if r["cid"]}, key=int)
        base = dict(recs[0])
        base["cid"] = None
        base["extra_comments"] = cids
        return base, "post+comments"

    iso = prose_iso(card_text)
    if iso:
        hit = [r for r in recs if (r.get("date") or "")[:10] == iso]
        if len(hit) == 1:
            return hit[0], "date-picked"
    return None, "ambiguous"


# ---------------------------------------------------------------- card helpers
def has_last_modified(text):
    # `Last Modified:` was superseded by the §7a.1 date block 2026-09-08
    # (`add_provenance_dates.py`). Recognise either so a stray re-run of this
    # completed pass cannot re-inject the old header.
    return any(l.startswith(("Last Modified:", "Card Modified Date:"))
               for l in text.split("\n")[:6])


def add_last_modified(text, date):
    lines = text.split("\n")
    if lines and lines[0].startswith("Category:"):
        lines.insert(1, f"Last Modified: {date}")
        return "\n".join(lines)
    # no Category header -> put both on top so structure stays regular
    return f"Category: unknown\nLast Modified: {date}\n\n" + text.lstrip("\n")


def insert_source_files(text, section):
    m = Q_HEADER_RE.search(text)
    if m:
        head = text[:m.start()].rstrip("\n")
        return head + "\n\n" + section.rstrip("\n") + "\n\n" + text[m.start():]
    return text.rstrip("\n") + "\n\n" + section.rstrip("\n") + "\n"


# ---------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--spot-check", type=int, default=0)
    args = ap.parse_args()

    print("loading corpora + draft index ...")
    lj_ids, lj_bydate = T.load_lj()
    do_uuids, do_bydate = T.load_dayone()
    vlog_bydate = T.load_vlog_dates()
    corpora = (lj_ids, lj_bydate, do_uuids, do_bydate, vlog_bydate)
    didx = build_draft_index()
    pidx = build_parsed_index()
    print(f"  LiveJournal {len(lj_ids)}  Day One {len(do_uuids)}  "
          f"draft titles {len(didx)}  parsed titles {len(pidx)}")

    cards = sorted([_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]])
    print(f"cards: {len(cards)}")

    method = Counter()
    prov = Counter()
    bucket = Counter()          # fallback buckets only
    lm_dates = Counter()
    sf_added = lm_added = 0
    fallback_ambiguous, fallback_broken, fallback_nocite = [], [], []
    collide_unresolved = []
    per_card, spot = [], []

    for p in cards:
        rel = str(p.relative_to(IDEAS))
        text = p.read_text(encoding="utf-8", errors="replace")
        orig = text
        had_sf = bool(SF_HEADER_RE.search(text))

        if not had_sf:
            m = H1_RE.search(text)
            key = norm_title(m.group(1)) if m else None
            recs = didx.get(key, []) if key else []
            line = None
            how = None

            if recs:
                rec, why = pick_rec(recs, text)
                if rec:
                    ident, pr, sc, note = resolve_from_draft(rec, corpora)
                    line = (ident, pr, sc, note)
                    how = f"draft:{why}"
                    prov[pr] += 1
                else:
                    collide_unresolved.append({"card": rel,
                                               "records": len(recs)})

            if line is None and key in pidx:
                pids = {pid for pid in pidx[key] if str(pid) in lj_ids}
                iso = prose_iso(text)
                dated = {pid for pid in pids
                         if iso and pid in lj_bydate.get(iso, [])}
                chosen = note2 = None
                if len(dated) == 1:
                    chosen, note2 = next(iter(dated)), "date-consistent"
                elif len(pids) == 1:
                    chosen, note2 = next(iter(pids)), "unique title match"
                if chosen:
                    line = (f"LiveJournal post `{chosen}`", "livejournal",
                            "whole", f"resolved — parsed batch record "
                            f"({note2}, post_id present in the export)")
                    how = "parsed:" + ("date-picked" if note2 == "date-consistent"
                                       else "unique")
                    prov["livejournal"] += 1

            if line is None:
                citation, sfblk = T.extract_citation(text)
                b, ident, pr, note = T.classify(citation, sfblk, corpora)
                line = (ident, pr, "whole", note)
                how = f"prose:{b}"
                bucket[b] += 1
                prov[pr] += 1
                rec_c = {"card": rel, "bucket": b,
                         "line": f"{ident} | {pr} | whole | {note}",
                         "citation": citation[:200]}
                if b == "date-ambiguous":
                    fallback_ambiguous.append(rec_c)
                elif b == "broken-citation":
                    fallback_broken.append(rec_c)
                elif b == "no-citation":
                    fallback_nocite.append(rec_c)

            method[how] += 1
            section = T.build_lines([line])
            text = insert_source_files(text, section)
            sf_added += 1
            r = {"card": rel, "how": how,
                 "line": f"{line[0]} | {line[1]} | {line[2]} | {line[3]}"}
            per_card.append(r)
            if len(spot) < args.spot_check and how.startswith("draft"):
                spot.append(r)

        if not has_last_modified(text):
            date = SF_DATE if had_sf else BACKFILL_DATE
            text = add_last_modified(text, date)
            lm_added += 1
            lm_dates[date] += 1

        if text != orig:
            p.write_text(text, encoding="utf-8") if not args.dry_run else None

    # --------------------------------------------------------------- report
    print("\n" + "=" * 66)
    print(f"`## Source Files` added:  {sf_added}")
    print(f"`Last Modified` added:    {lm_added}   {dict(lm_dates)}")
    print("=" * 66)
    print("\nRESOLUTION METHOD:")
    for k, n in method.most_common():
        print(f"  {k:<26} {n}")
    print("\nPROVENANCE:")
    for k, n in prov.most_common():
        print(f"  {k:<14} {n}")
    print("\nFALLBACK BUCKETS (prose-line cards only):")
    for b in ["exact-id", "exact-date-unique", "named-file", "date-ambiguous",
              "broken-citation", "no-citation"]:
        if bucket.get(b):
            print(f"  {b:<20} {bucket[b]}")

    print(f"\n--- fallback date-ambiguous ({len(fallback_ambiguous)}) ---")
    for r in fallback_ambiguous[:40]:
        print(f"  {r['card']}\n      {r['line']}")
    if len(fallback_ambiguous) > 40:
        print(f"  ... +{len(fallback_ambiguous) - 40} (report)")
    print(f"\n--- fallback broken-citation ({len(fallback_broken)}) ---")
    for r in fallback_broken:
        print(f"  {r['card']}\n      {r['line']}")
    print(f"\n--- fallback no-citation ({len(fallback_nocite)}) ---")
    for r in fallback_nocite:
        print(f"  {r['card']}  <- {r['citation'][:80]!r}")
    print(f"\n--- collision, unresolved ({len(collide_unresolved)}) ---")
    for r in collide_unresolved:
        print(f"  {r['card']}  ({r['records']} draft records, no date match)")

    if spot:
        print(f"\n--- spot-check draft-resolved ({len(spot)}) ---")
        for r in spot:
            print(f"  {r['card']}\n      {r['how']}  ->  {r['line']}")

    report = {"sf_added": sf_added, "lm_added": lm_added,
              "lm_dates": dict(lm_dates), "method": dict(method),
              "provenance": dict(prov), "fallback_buckets": dict(bucket),
              "fallback_date_ambiguous": fallback_ambiguous,
              "fallback_broken_citation": fallback_broken,
              "fallback_no_citation": fallback_nocite,
              "collision_unresolved": collide_unresolved,
              "per_card": per_card}

    if args.dry_run:
        print("\nDRY RUN — nothing written.")
        return
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"\nWROTE cards. report -> {REPORT}")


if __name__ == "__main__":
    sys.exit(main())

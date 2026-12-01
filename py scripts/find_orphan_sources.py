#!/usr/bin/env python3
"""
find_orphan_sources.py

The reverse of tag_source_resolvability.py. That script asked "does every
card have a findable source?" This asks: **which triaged / drafted source
entries have no card in the live archive?** -- raw material judged worth
developing that fell through a crack between triage and the live archive.

Inputs (the "was judged worth something" lists):
  essay_drafts.json           1,053  full essay drafts (LJ)
  dtc_drafts.json             2,585  Day One + LJ vignette/fiction drafts
  fiction_worthy_summaries.json  609  fiction-worthy scored+described (LJ)
  essay_worthy_summaries.json  1,869  essay-worthy SCORED (upstream of drafting)

A source entry "has a card" if any of:
  - a live card's H1 title matches its title  (exact -> normalized -> difflib >=0.90)
  - its title is a story_idea_inventory.md bullet
  - its source id (post_id / comment_id / Day One key) appears in one of the
    exclusion-audit covered_ids maps, or in a card's `## Source Files` line

Explained-away (reported, not counted as a real gap):
  - dedup_deletions.json + _batch2  (166 cards deliberately removed 2026-08-29)
  - essay_draft_pending.json (559 flagged) / dtc_pending.json (6 errored)

Everything left is a genuine orphan: drafted or scored-worthy, not printed,
not deduped, not flagged.

Usage:
    python3 find_orphan_sources.py
    python3 find_orphan_sources.py --report   # also writes orphan_sources_report.json

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import difflib
import json
import re
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
INV = JTI / "story_idea_inventory.md"
TM = BASE / "Excavation Tools" / "treasure_map"
OUT = JTI / "orphan_sources_report.json"

H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)


def norm(s):
    s = re.sub(r"[“”\"]", "", s or "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def src_id(r):
    """A stable source key for a draft/score record."""
    if r.get("comment_id"):
        return f"c{r['comment_id']}"
    for k in ("post_id", "key"):
        if r.get(k) not in (None, ""):
            return str(r[k])
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    # ---- live-archive identity sets
    h1_norm = {}
    for p in [_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        m = H1_RE.search(p.read_text(encoding="utf-8", errors="replace"))
        if m:
            h1_norm.setdefault(norm(m.group(1)), str(p.relative_to(IDEAS)))
    h1_keys = list(h1_norm)

    inv_norm = set()
    for line in INV.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*-\s+\*\*(.+?)\*\*", line)
        if m and not m.group(1).strip().endswith(":"):
            inv_norm.add(norm(m.group(1)))

    # source-id -> card, from the exclusion-audit covered_ids maps + the new
    # ## Source Files sections
    covered_ids = {}
    for f, key in [("essay_draft_exclusion_audit.json", "covered_ids_from_essay_files"),
                   ("fiction_scoring_exclusion_audit.json", "covered_ids_from_fiction_files")]:
        d = load(JTI / f)
        for sid, paths in d.get(key, {}).items():
            covered_ids[str(sid)] = paths[0] if isinstance(paths, list) else paths
    try:
        for line in (JTI / "source_resolvability_report.json").read_text().splitlines():
            pass
        srr = load(JTI / "source_resolvability_report.json")
        for rec in srr.get("per_card", []):
            for sl in rec.get("source_lines", []):
                m = re.search(r"post `(\d+)`|`([0-9A-Fa-f]{32})`", sl)
                if m:
                    covered_ids[m.group(1) or m.group(2).lower()] = rec["card_path"]
    except FileNotFoundError:
        pass

    # ---- explained-away
    deleted = set(load(JTI / "dedup_deletions.json"))
    deleted |= set(load(JTI / "dedup_deletions_batch2.json"))
    deleted_norm = {norm(Path(x).stem) for x in deleted}

    flagged_ids = set()
    for r in load(JTI / "essay_draft_pending.json"):
        flagged_ids.add(src_id(r))
    for r in load(JTI / "dtc_pending.json"):
        flagged_ids.add(src_id(r))

    # ---- the lists to check
    ed = load(JTI / "essay_drafts.json")
    dd_recs = load(JTI / "dtc_drafts.json")
    fw = load(JTI / "fiction_worthy_summaries.json")
    lists = {
        # POSITIVE-JUDGMENT queues -- "judged worth drafting"
        "essay_draft_population": (load(JTI / "essay_draft_population.json"),
                                   "summary", "essay drafting queue (passed scoring)"),
        "essay_worthy_scored": (load(TM / "essay_worthy_summaries.json"),
                                "suggested_title", "scored essay-worthy (upstream of the queue)"),
        # sanity -- everything actually drafted should be 0 orphans
        "essay_drafts": (ed, "title", "actually drafted -- sanity check"),
        "dtc_drafts": (dd_recs, "title", "actually drafted -- sanity check"),
        "fiction_worthy": (fw, "title", "judged fiction-worthy + drafted"),
    }
    # every source id that reached a draft (all drafts became cards -- see the
    # essay_drafts/fiction_worthy 0-orphan result), so "drafted" == "has a card"
    drafted_ids = set()
    for recs in (ed, dd_recs, fw):
        for r in recs:
            s = src_id(r)
            if s:
                drafted_ids.add(s)

    def has_card(rec, title_field):
        sid = src_id(rec)
        if sid and sid in drafted_ids:
            return "drafted"
        if sid and (sid in covered_ids or sid.lower() in covered_ids):
            return "source-id"
        t = rec.get(title_field) or ""
        nt = norm(t)
        if nt and (nt in h1_norm or nt in inv_norm):
            return "title"
        if nt:
            close = difflib.get_close_matches(nt, h1_keys, n=1, cutoff=0.90)
            if close:
                return "fuzzy-title"
        return None

    results = {}
    for name, (recs, tf, desc) in lists.items():
        matched = defaultdict(int)
        orphans, explained = [], []
        seen_ids = set()
        seen_titles = set()
        for r in recs:
            sid = src_id(r)
            if sid and sid in seen_ids:
                continue
            seen_ids.add(sid)
            how = has_card(r, tf)
            if how:
                matched[how] += 1
                continue
            title = r.get("suggested_title") or r.get("title") or ""
            entry = {"title": title, "source_id": sid,
                     "post_id": r.get("post_id"),
                     "date": (r.get("date") or "")[:10],
                     "score": r.get("composite"),
                     "summary": (r.get("summary") or r.get("excerpt") or "")[:280]}
            if sid in flagged_ids:
                entry["reason"] = "flagged/pending (held during drafting)"
                explained.append(entry)
            elif norm(title) in deleted_norm:
                entry["reason"] = "dedup-deleted 2026-08-29"
                explained.append(entry)
            else:
                orphans.append(entry)
        # de-duplicate orphans by normalized title (comment threads score each
        # comment separately -> many rows, one idea)
        uniq, tseen = [], set()
        for o in sorted(orphans, key=lambda x: -(x["score"] or 0)):
            k = norm(o["title"])
            if k and k in tseen:
                continue
            tseen.add(k)
            uniq.append(o)
        results[name] = {
            "description": desc,
            "records": len(recs), "unique_source_ids": len(seen_ids),
            "matched": dict(matched),
            "explained_away": len(explained),
            "orphan_rows": len(orphans),
            "orphan_ideas": len(uniq),
            "orphan_list": uniq, "explained_list": explained[:50],
        }

    # ---- report
    print("=" * 74)
    print("ORPHAN SOURCES — entries judged worth drafting with no card in the archive")
    print("=" * 74)
    for name, r in results.items():
        print(f"\n## {name}  — {r['description']}")
        print(f"   {r['records']} records / {r['unique_source_ids']} unique sources")
        print(f"   matched to a card: {sum(r['matched'].values())}  {r['matched']}")
        print(f"   explained away:    {r['explained_away']}  (flagged/pending or dedup-deleted)")
        print(f"   >>> ORPHANS:       {r['orphan_rows']} rows -> {r['orphan_ideas']} distinct ideas")
        for o in r["orphan_list"][:30]:
            sc = f" [score {o['score']}]" if o.get("score") else ""
            print(f"        [{o['date']}] {o['title']}{sc}")
        if r["orphan_ideas"] > 30:
            print(f"        ... and {r['orphan_ideas'] - 30} more (see --report)")

    if args.report:
        OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nFull lists -> {OUT}")


if __name__ == "__main__":
    main()

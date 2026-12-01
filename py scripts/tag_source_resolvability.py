#!/usr/bin/env python3
"""
tag_source_resolvability.py

Source Resolvability Tagging (Part 2 of `Resonance Registry + Source
Resolvability — Spec for Code.md`). For every card in the pre-Batch-API
population (the ~601 story_idea_inventory.md titles with no record in
essay_drafts.json / fiction_worthy_summaries.json / dtc_drafts.json /
essay_worthy_summaries.json), determine whether its raw source can be
mechanically retrieved for a future source-comparison redraft, and record
that determination on the card via the §7a `## Source Files` schema.

Buckets (Excavation Part 3 §7a spec, table in Part 2 of the Code spec):
  exact-id            cites an LJ post_id or a Day One UUID/index that exists
  exact-date-unique   cites a date; exactly one raw entry matches
  date-ambiguous      cites a date; >1 raw entry matches            -> LISTED, not decided
  broken-citation     cites a date/ID that matches ZERO raw entries -> LISTED, not decided
  writings-matched    already resolved by the Writings dedup work (72 merge
                      targets + 26 near-miss STRONG = 73 archive cards)
  no-citation         no date, ID, or retrievable anchor at all
  named-file          NEW bucket, not in the spec: the card names a specific
                      source file (a vlog FinalVideo_/timestamp .txt, a GKeep
                      export_, a Day One hash .txt, a Writings filename) that
                      isn't an LJ id or Day One UUID but IS a concrete
                      retrievable anchor. The spec's six buckets assumed the
                      601 were mostly LJ/Day One; ~40% are vlog/OhLife/GKeep/
                      Writings, so this bucket is reported separately rather
                      than force-fit into exact-id or no-citation.

Resolution corpora (complete): LiveJournal export posts-json/ (6,062),
dayone_master.json (6,878). OhLife: one-entry-per-day by design (the service
emailed one prompt/day), and the local mbox is known-incomplete, so an
OhLife date is classed exact-date-unique WITHOUT broken-citation detection.
Vlog transcripts are date+time named and can be >1/day, so a vlog date with
no time is date-ambiguous unless the corpus shows exactly one.

WRITES to cards: adds/replaces a `## Source Files` section on every resolved
601 card. Does NOT touch Title/Summary/Detailed Description, so embeddings
and tags stay valid. `date-ambiguous` / `broken-citation` are recorded AND
listed for a human — never auto-resolved.

Usage:
    python3 tag_source_resolvability.py --dry-run
    python3 tag_source_resolvability.py --dry-run --spot-check 10
    python3 tag_source_resolvability.py

Project: Personal Archaeology — Phase A support
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import difflib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
RAW = paths.RAW_SOURCE_DATA
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
INV = JTI / "story_idea_inventory.md"

DRAFT_FILES = [
    (JTI / "essay_drafts.json", "title"),
    (JTI / "dtc_drafts.json", "title"),
    (JTI / "fiction_worthy_summaries.json", "title"),
    (BASE / "treasure_map" / "essay_worthy_summaries.json", "title"),
]

REPORT_PATH = JTI / "source_resolvability_report.json"

H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)
MONTHS = {m.lower(): i for i, m in enumerate(
    ["", "January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"])}
MONTHS.update({m.lower(): i for i, m in enumerate(
    ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
     "Oct", "Nov", "Dec"])})


# ------------------------------------------------------------------ helpers
def norm_title(s):
    s = re.sub(r"[“”\"]", "", s.strip())
    s = re.sub(r"[^a-z0-9]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def parse_date_any(s):
    """Return an ISO date string (YYYY-MM-DD) for the first recognizable
    date in s, or None. Handles: MM.DD.YYYY, YYYY-MM-DD, 'Month D, YYYY',
    'Mon D, YYYY'. A bare 'Month YYYY' or 'YYYY' returns None (too vague)."""
    s = s.strip()
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", s)   # MM.DD.YYYY
    if m:
        mo, d, y = m.groups()
        return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
    m = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b", s)
    if m and m.group(1).lower() in MONTHS:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    return None


# ------------------------------------------------------------------ population
def compute_601():
    inv_titles = set()
    for line in INV.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*-\s+\*\*(.+?)\*\*", line)
        if not m:
            continue
        t = m.group(1).strip()
        if (t.endswith(":") or re.search(r"\d+ new file", t)
                or re.search(r"\bbacklog\b|CLEARED|^Held as |^Premise category|"
                             r"^Story-idea category", t)):
            continue
        inv_titles.add(t)
    drafted = set()
    for path, key in DRAFT_FILES:
        for r in load_json(path):
            if r.get(key):
                drafted.add(r[key].strip())
    return sorted(inv_titles - drafted)


def title_index():
    exact, norm, stem = defaultdict(list), defaultdict(list), defaultdict(list)
    for p in [_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        rel = str(p.relative_to(IDEAS))
        m = H1_RE.search(p.read_text(encoding="utf-8", errors="replace"))
        if m:
            exact[m.group(1).strip()].append(rel)
            norm[norm_title(m.group(1))].append(rel)
        stem[norm_title(p.stem)].append(rel)
    return dict(exact), dict(norm), dict(stem)


def resolve_card(title, exact_idx, norm_idx, stem_idx, norm_keys):
    if title in exact_idx:
        return exact_idx[title]
    for cand in (title, "The " + title, re.sub(r"^The\s+", "", title)):
        n = norm_title(cand)
        if n in norm_idx:
            return norm_idx[n]
        if n in stem_idx:
            return stem_idx[n]
    close = difflib.get_close_matches(norm_title(title), norm_keys, n=1, cutoff=0.88)
    if close and len(norm_idx[close[0]]) == 1:
        return norm_idx[close[0]]
    return []


def writings_matched_cards():
    cards = set()
    for line in (JTI / "writings_step1_dedup_flags.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("likely_duplicate"):
            cards.add(r["top_matches"][0]["archive_key"])
    for line in (JTI / "writings_step1b_overlap_flags.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["band"] == "near_miss" and r["overall_verdict"] == "STRONG":
            cards.add(r["matches"][0]["archive_key"])
    return cards


# ------------------------------------------------------------------ resolution corpora
def load_lj():
    ids, bydate = set(), defaultdict(list)
    pj = RAW / "LiveJournal" / "export" / "posts-json"
    for f in pj.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, list):
            d = d[0] if d and isinstance(d[0], dict) else {}
        post = d.get("post", d) if isinstance(d, dict) else {}
        if not isinstance(post, dict):
            post = {}
        pid = str(post.get("id") or f.stem)
        ids.add(pid)
        dt = str(post.get("date") or "")[:10]
        if re.match(r"\d{4}-\d{2}-\d{2}", dt):
            bydate[dt].append(pid)
    return ids, dict(bydate)


def load_dayone():
    uuids, bydate = set(), defaultdict(list)
    for e in load_json(JTI / "dayone_master.json"):
        u = (e.get("uuid") or "").upper()
        if u:
            uuids.add(u)
        dt = (e.get("date") or "")[:10]
        if re.match(r"\d{4}-\d{2}-\d{2}", dt):
            bydate[dt].append(u or dt)
    return uuids, dict(bydate)


def load_vlog_dates():
    bydate = defaultdict(list)
    root = RAW / "Vlog Transcripts"
    for f in root.rglob("*.txt"):
        m = re.match(r"(\d{4})[.\-](\d{2})[.\-](\d{2})", f.stem)
        if m:
            bydate[f"{m.group(1)}-{m.group(2)}-{m.group(3)}"].append(f.name)
    return dict(bydate)


# ------------------------------------------------------------------ citation extraction
NAMED_FILE_RE = re.compile(
    r"(FinalVideo_[\d.]+(?:\(\d+\))?\.txt"
    r"|export_\d+(?:\(\d+\))?\.txt"
    r"|IMG_\d+(?:\(\d+\))?\.txt"
    r"|[0-9a-f]{32}(?:\(\d+\))?\.txt"
    r"|\d{4}\.\d{2}\.\d{2}\s+\d{4}\.txt"
    r"|`[^`]+\.html`"
    r"|[^\s`\"]+\.(?:highland|fountain|docx?|rtf|abw|md|html))",
    re.I,
)
LJ_ID_RE = re.compile(
    r"(?:LiveJournal\s+post|LJ\s+post|post[_ ]?id|post)\s*[`'\"]?\s*(\d{3,8})"
    r"|`(\d{4,8})`",   # bare backtick-wrapped id, the archive's LJ-post convention
    re.I)
# a 32-hex token cited AS an id -- NOT one that's part of a <hash>.txt filename
DO_UUID_RE = re.compile(r"(?<![\w./])([0-9A-Fa-f]{32})(?![\w.])")
DO_IDX_RE = re.compile(r"Day\s*One\s*(?:JSON\s*)?(?:entry\s*)?\[(\d+)\]", re.I)


def extract_citation(text):
    """Return (raw_citation_string, source_files_block_or_None).

    Handles both the parenthetical form `**Source material (X):**` AND the
    prose forms the drafting pipeline actually used most:
        **Source material:** a LiveJournal post (2005-06-27, `431606`).
        **Source:** Conversation, July 19, 2026.
        <br>*Source: LiveJournal post `1418273` (...), October 27, 2009.*
    (the prose form was missed in the first pass -- see
    recover_bold_source_lines.py, 2026-09-07.)
    """
    sf = None
    m = re.search(r"^##\s+Source Files\s*\n(.+?)(?:\n##\s|\Z)", text, re.S | re.M)
    if m:
        sf = m.group(1).strip()
    m = re.search(r"\*\*Source material\s*\(([^)]*)\)", text)
    if m:
        return m.group(1).strip(), sf
    # prose forms: grab the whole source line (classify() reads ids/dates out of it)
    for rx in (r"(?:<br>\s*)?\*\*Source material\b:?\*?\*?[^\n]*",
               r"(?:<br>\s*)?\*\*Source:\*\*[^\n]*",
               r"(?:<br>\s*)?\*Source:[^\n]*"):
        m = re.search(rx, text)
        if m:
            return re.sub(r"[*`]", "", m.group(0)).strip(), sf
    m = re.search(r"^##\s+Source\s*\n(.+?)(?:\n##\s|\Z)", text, re.S | re.M)
    if m:
        return m.group(1).strip(), sf
    return (sf or ""), sf


VAGUE_DATE_RE = re.compile(
    r"^(journal|dictated note|voice-dictated|note|idea|fantasy|short story|"
    r"scripted|fully drafted|mock|animation|list of ideas)\b", re.I)


def classify(citation, sf, corpora):
    lj_ids, lj_bydate, do_uuids, do_bydate, vlog_bydate = corpora
    c = citation or ""
    prov_hint = c.lower()
    named = NAMED_FILE_RE.findall(c) + (NAMED_FILE_RE.findall(sf) if sf else [])
    named = [n for n in dict.fromkeys(named)]

    # 1. explicit LJ post id (named "post ...", or the bare `NNNNNN` convention)
    m = LJ_ID_RE.search(c) or (LJ_ID_RE.search(sf) if sf else None)
    if m:
        pid = m.group(1) or m.group(2)
        ok = pid in lj_ids
        return ("exact-id" if ok else "broken-citation",
                f"LiveJournal post `{pid}`", "livejournal",
                "resolved — post_id present in export" if ok
                else f"post_id {pid} not found in the LiveJournal export")

    # 2. explicit Day One JSON export index
    m = DO_IDX_RE.search(c)
    if m:
        d = parse_date_any(c)
        return ("named-file", f"Day One JSON entry [{m.group(1)}]"
                + (f", {d}" if d else ""), "dayone",
                "cites a Day One export index; retrievable from the export")

    # 3. a concrete named source file (vlog / gkeep / hash .txt / writings) --
    #    checked BEFORE bare-UUID so <hash>.txt reads as a file, not a Day One id
    if named:
        prov = "vlog"
        note = ("names a specific source file; the file is NOT confirmed "
                "present in Raw_Source_Data/ under this name by this pass — a "
                "redraft batch must first locate it (FinalVideo_/hash names are "
                "an old scheme; content likely lives in the vlog corpus by date)")
        if any(x.lower().endswith((".highland", ".fountain", ".abw")) or
               "docx" in x.lower() or x.lower().endswith((".doc", ".rtf", ".md"))
               for x in named):
            prov = "writings"
        elif any(x.lower().startswith("export_") for x in named):
            prov = "gkeep"
        elif any(re.match(r"[0-9a-f]{32}", x.lower()) for x in named):
            prov = "unknown"   # hash .txt -- could be Day One export or a
            note += " [32-hex .txt: Day One export or transcription hash, unverified]"
        elif any(x.lower().startswith("finalvideo_") for x in named):
            prov = "vlog"
        return ("named-file", "; ".join(f"`{x}`" for x in named), prov, note)

    # 3b. a bare 32-hex token cited as an id (not a filename)
    m = DO_UUID_RE.search(c) or (DO_UUID_RE.search(sf) if sf else None)
    if m and "livejournal" not in prov_hint:
        u = m.group(1).upper()
        ok = u in do_uuids
        return ("exact-id" if ok else "broken-citation",
                f"Day One `{u}`", "dayone",
                "resolved — UUID present in dayone_master" if ok
                else f"32-hex id {u} not in dayone_master (may be a "
                "transcription-file hash, not a Day One UUID — needs a look)")

    # 4. provenance + date
    d = parse_date_any(c)
    if d:
        if "livejournal" in prov_hint or re.search(r"\blj\b", prov_hint):
            hits = lj_bydate.get(d, [])
            if len(hits) == 1:
                return ("exact-date-unique", f"LiveJournal {d}", "livejournal",
                        f"resolved — single LiveJournal post on {d} (`{hits[0]}`)")
            if len(hits) == 0:
                return ("broken-citation", f"LiveJournal {d}", "livejournal",
                        f"no LiveJournal post dated {d} in the export")
            return ("date-ambiguous", f"LiveJournal {d}", "livejournal",
                    f"{len(hits)} LiveJournal posts on {d} — needs a human pick")
        if "day one" in prov_hint or "dayone" in prov_hint:
            hits = do_bydate.get(d, [])
            if len(hits) == 1:
                return ("exact-date-unique", f"Day One {d}", "dayone",
                        f"resolved — single Day One entry on {d}")
            if len(hits) == 0:
                return ("broken-citation", f"Day One {d}", "dayone",
                        f"no Day One entry dated {d} in dayone_master")
            return ("date-ambiguous", f"Day One {d}", "dayone",
                    f"{len(hits)} Day One entries on {d} — needs a human pick")
        if "ohlife" in prov_hint:
            return ("exact-date-unique", f"OhLife {d}", "ohlife",
                    "OhLife is one-entry-per-day by design; date resolves "
                    "uniquely (local mbox is incomplete, not verified against it)")
        if "vlog" in prov_hint or "video" in prov_hint or "transcript" in prov_hint:
            hits = vlog_bydate.get(d, [])
            if len(hits) == 1:
                return ("exact-date-unique", f"vlog {d}", "vlog",
                        f"resolved — single vlog transcript on {d} (`{hits[0]}`)")
            if len(hits) > 1:
                return ("date-ambiguous", f"vlog {d}", "vlog",
                        f"{len(hits)} vlog transcripts on {d} — needs a human pick")
        # a date, no explicit provenance -- try LiveJournal (pre-2012 is
        # almost always LJ in this archive), then Day One
        for cand_prov, table in (("livejournal", lj_bydate), ("dayone", do_bydate)):
            hits = table.get(d, [])
            if len(hits) == 1:
                return ("exact-date-unique", f"{cand_prov} {d}", cand_prov,
                        f"resolved — single {cand_prov} entry on {d} "
                        f"(provenance inferred, verify)")
        return ("no-citation", d, "unknown",
                f"cites {d} but no matching LiveJournal or Day One entry, and "
                "no explicit provenance — needs a human look")

    # 5. nothing usable
    return ("no-citation", "(unresolved)", "unknown",
            f"no date, ID, or retrievable anchor" +
            (f" — card citation reads: \"{c[:120]}\"" if c else
             " — card has no Source material / Source line at all"))


# ------------------------------------------------------------------ card write
BUCKET_RANK = {"exact-id": 0, "exact-date-unique": 1, "named-file": 2,
               "writings-matched": 1, "date-ambiguous": 3, "broken-citation": 3,
               "no-citation": 4}


def classify_one_source(src_text, corpora):
    """Classify a single existing `## Source Files` entry (comma/`|`-free
    fragment) into (bucket, ident, provenance, note)."""
    return classify(src_text, src_text, corpora)


def split_existing_sf(block):
    """The 127 legacy sections join sources with ', ' or '; ' on one line.
    Each source is a filename, `LiveJournal post `NNN` (YYYY-MM-DD)`, or
    `Day One JSON entry [NNN], YYYY-MM-DD` -- so split on ', '/'; ' EXCEPT
    when the comma is the one inside 'entry [NNN], YYYY-MM-DD'."""
    parts = []
    for line in block.splitlines():
        line = line.strip().lstrip("-").strip()
        if not line:
            continue
        parts.extend(re.split(r"[;,]\s+(?!\d{4}-\d{2}-\d{2}\b)", line))
    return [p.strip() for p in parts if p.strip()]


def build_lines(sources):
    """sources: list of (ident, prov, scope, note)."""
    return "## Source Files\n" + "".join(
        f"- {i} | {p} | {s} | {n}\n" for (i, p, s, n) in sources)


def build_section(ident, prov, note, scope="whole"):
    return build_lines([(ident, prov, scope, note)])


def apply_section(text, section):
    """Replace an existing ## Source Files section, else insert it just
    before ## Open Questions / ## Questions, else append."""
    if re.search(r"^##\s+Source Files\s*$", text, re.M):
        return re.sub(r"^##\s+Source Files\s*\n.*?(?=\n##\s|\Z)",
                      section.rstrip() + "\n", text, count=1, flags=re.S | re.M)
    m = re.search(r"^##\s+(Open Questions|Questions)\s*$", text, re.M)
    if m:
        return text[:m.start()] + section + "\n" + text[m.start():]
    return text.rstrip("\n") + "\n\n" + section


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--spot-check", type=int, default=0)
    args = ap.parse_args()

    titles = compute_601()
    print(f"Step 2.0 — pre-Batch-API population recount: {len(titles)} titles "
          f"(spec said 601)")
    if abs(len(titles) - 601) > 5:
        print("  !! materially different from 601 — review before proceeding")

    exact_idx, norm_idx, stem_idx = title_index()
    norm_keys = list(norm_idx)
    wm = writings_matched_cards()
    print(f"writings-matched archive cards available: {len(wm)}")

    print("loading resolution corpora ...")
    lj_ids, lj_bydate = load_lj()
    do_uuids, do_bydate = load_dayone()
    vlog_bydate = load_vlog_dates()
    corpora = (lj_ids, lj_bydate, do_uuids, do_bydate, vlog_bydate)
    print(f"  LiveJournal posts: {len(lj_ids)}   Day One entries: {len(do_uuids)}   "
          f"vlog dates: {len(vlog_bydate)}")

    buckets = Counter()
    no_h1, ambiguous, broken = [], [], []
    per_card = []
    edits = []

    for t in titles:
        paths = resolve_card(t, exact_idx, norm_idx, stem_idx, norm_keys)
        if not paths:
            no_h1.append(t)
            continue
        rel = paths[0]
        p = IDEAS / rel
        text = p.read_text(encoding="utf-8", errors="replace")

        existing = re.search(r"^##\s+Source Files\s*\n(.+?)(?:\n##\s|\Z)",
                             text, re.S | re.M)
        wm_note = ("matched to a Writings source by the Steps 0–1b dedup work — "
                   "see `Writings Steps 0-1 — Results and Adjudication Lists.md`")

        lines = []          # (ident, prov, scope, note) per source
        source_buckets = []
        if existing:
            # §7a conversion + tagging for a legacy `## Source Files` card:
            # keep EVERY existing source, reformat to the | schema, classify each
            for frag in split_existing_sf(existing.group(1)):
                b, i, pr, n = classify_one_source(frag, corpora)
                lines.append((i, pr, "whole", n))
                source_buckets.append(b)
        if rel in wm:
            lines.append(("(see Writings adjudication)", "writings", "whole", wm_note))
            source_buckets.append("writings-matched")
        if not lines:
            citation, sf = extract_citation(text)
            b, i, pr, n = classify(citation, sf, corpora)
            lines.append((i, pr, "whole", n))
            source_buckets.append(b)

        # card's overall bucket = best-resolvable among its sources
        bucket = min(source_buckets, key=lambda b: BUCKET_RANK.get(b, 5))
        buckets[bucket] += 1
        rec = {"title": t, "card_path": rel, "bucket": bucket,
               "source_buckets": source_buckets,
               "source_lines": [f"{i} | {pr} | {sc} | {nt}" for i, pr, sc, nt in lines]}
        per_card.append(rec)
        if "date-ambiguous" in source_buckets:
            ambiguous.append(rec)
        if "broken-citation" in source_buckets:
            broken.append(rec)

        new_text = apply_section(text, build_lines(lines))
        if new_text != text:
            edits.append((p, new_text))

    # ---- report
    print("\n" + "=" * 70)
    print("BUCKET BREAKDOWN  (this is the real eligible-population number)")
    print("=" * 70)
    for b in ["exact-id", "exact-date-unique", "named-file", "writings-matched",
              "date-ambiguous", "broken-citation", "no-citation"]:
        print(f"  {b:<20} {buckets.get(b, 0)}")
    print(f"  {'(no H1 match)':<20} {len(no_h1)}   [title in inventory, no card file]")
    print(f"  {'TOTAL':<20} {sum(buckets.values()) + len(no_h1)}")

    print(f"\n--- date-ambiguous ({len(ambiguous)}) — HUMAN PICK, not decided here ---")
    for r in ambiguous:
        print(f"  {r['card_path']}")
        for sl in r["source_lines"]:
            if "date-ambiguous" in sl or "ambiguous" in sl:
                print(f"      {sl}")
    print(f"\n--- broken-citation ({len(broken)}) — data-integrity, needs a look ---")
    for r in broken:
        print(f"  {r['card_path']}")
        for sl in r["source_lines"]:
            if "broken" in sl or "not found" in sl or "not in " in sl:
                print(f"      {sl}")
    print(f"\n--- no H1 match ({len(no_h1)}) — inventory title with no card file ---")
    for t in no_h1:
        print(f"  {t}")

    if args.spot_check:
        import random
        edu = [r for r in per_card if r["bucket"] == "exact-date-unique"]
        print(f"\n--- spot-check {args.spot_check} exact-date-unique ---")
        for r in random.sample(edu, min(args.spot_check, len(edu))):
            print(f"  {r['card_path']}")
            for sl in r["source_lines"]:
                print(f"      {sl}")

    report = {
        "population_count": len(titles),
        "bucket_breakdown": dict(buckets),
        "no_h1_match": no_h1,
        "date_ambiguous": ambiguous,
        "broken_citation": broken,
        "per_card": per_card,
    }

    if args.dry_run:
        print(f"\nDRY RUN — would write ## Source Files to {len(edits)} cards, "
              f"nothing written.")
        return

    for p, new_text in edits:
        p.write_text(new_text, encoding="utf-8")
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(f"\nWrote ## Source Files to {len(edits)} cards.")
    print(f"Report -> {REPORT_PATH}")


if __name__ == "__main__":
    main()

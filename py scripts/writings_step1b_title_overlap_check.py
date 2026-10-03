#!/usr/bin/env python3
"""
writings_step1b_title_overlap_check.py

Writings excavation, Step 1b: the title / proper-noun / quoted-phrase overlap
check that Excavation Part 3 §7 calls for and that writings_step1_dedup_check.py
does not do. Purpose is twofold:

  1. CORROBORATE the embedding flags from Step 1 (writings_step1_dedup_flags.jsonl)
     with a second, revision-resistant signal, so the ones with strong structural
     agreement can be batch-confirmed with a skim instead of a full read.
  2. CATCH same-document matches the 0.75 embedding threshold missed -- run the
     same structural check against the near-miss band (default 0.68-0.75) and
     surface anything that scores structurally "strong".

This is mechanical only -- no model call. Three dependency-free signals, each
computed between a Writings candidate's extracted text and a live archive card:

  quote_containment
      The archive cards quote verbatim fragments of their source material
      inside "## Detailed Description" (e.g. "moon boy crescent", "a green
      glass love"). Extract every quoted span of >= MIN_QUOTE_WORDS words from
      the card, normalise, and measure what fraction appear as a substring of
      the (normalised) candidate text. A card that quotes 8 phrases from its
      source, 6 of which are in this candidate, is almost certainly the same
      document -- this survives heavy revision far better than embedding
      cosine does.

  title_score
      difflib ratio of the candidate's cleaned filename stem (date prefixes,
      SKETCH_/PLAY_/version tags stripped) against the card's H1 title AND
      against any quoted title in the card's "Source material (...)" line
      (cards frequently cite the source's own title there, sometimes the
      literal original filename -- e.g. Two Men in Seattle's card cites
      '"PLAY - Two Men In Seattle"').

  shared_proper_nouns
      Distinctive capitalised tokens (character names, places) that appear in
      the card's Detailed Description AND in the candidate text, minus a
      common-word / month / sentence-starter stoplist. A corroborator, weak
      on its own (a "Titan" essay and a "Titan" vignette share the name
      without being the same piece).

Verdict per candidate (STRONG / MODERATE / WEAK) combines the three -- see
classify(). Thresholds are deliberately visible constants at the top; the
script also prints the score distribution so they can be re-tuned against
real output rather than trusted blind.

Reads:
  writings_step0_5_candidates.jsonl        (candidate text)
  writings_step1_dedup_flags.jsonl         (embedding results + top_matches)
  <archive card files under Just_The_Ideas/Ideas/>

Writes:
  writings_step1b_overlap_flags.jsonl      (one row per candidate assessed)
  writings_step1b_report.md                (human-readable, grouped)

Usage:
    python3 writings_step1b_title_overlap_check.py --dry-run
    python3 writings_step1b_title_overlap_check.py
    python3 writings_step1b_title_overlap_check.py --near-miss-low 0.65

Project: Personal Archaeology — Writings/Vlog extraction
Status: done
Needs: stdlib only
"""

import argparse
import collections
import difflib
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
BATCHING_DIR = BASE / "Archive Index"
CARD_ROOT = BASE / "Catalog"

CANDIDATES_PATH = BATCHING_DIR / "writings_step0_5_candidates.jsonl"
DEDUP_FLAGS_PATH = BATCHING_DIR / "writings_step1_dedup_flags.jsonl"
OUT_FLAGS_PATH = BATCHING_DIR / "writings_step1b_overlap_flags.jsonl"
OUT_REPORT_PATH = BATCHING_DIR / "writings_step1b_report.md"

FLAG_THRESHOLD = 0.75          # what Step 1 called likely_duplicate
NEAR_MISS_LOW_DEFAULT = 0.68   # bottom of the "did the threshold miss this?" band
MIN_QUOTE_WORDS = 4            # shorter quoted spans are too noisy to trust
TOP_MATCHES_TO_CHECK = 3       # check candidate against its top-N embedding matches

# --- verdict thresholds (tunable; see classify() and the printed distribution) --
STRONG_CONTAINMENT = 0.50     # >= half the card's quotes found verbatim
STRONG_CONTAINMENT_MIN_QUOTES = 3
STRONG_TITLE = 0.90
MIX_CONTAINMENT = 0.34
MIX_TITLE = 0.60
STRONG_TITLE_WITH_NOUNS = 0.70
STRONG_MIN_NOUNS = 2
MOD_TITLE = 0.55
MOD_CONTAINMENT = 0.25
MOD_NOUNS = 3

_QUOTE_RE = re.compile(r"[“\"]([^“”\"]{3,240})[”\"]")
_SOURCE_LINE_RE = re.compile(r"\*\*Source material\s*\(([^)]*)\)", re.I)
_CAP_TOKEN_RE = re.compile(r"\b([A-Z][A-Za-z][A-Za-z'-]+)\b")
_DATE_PREFIX_RE = re.compile(r"^\s*\d{4}[-._ ]?\d{0,2}[-._ ]?\d{0,2}[-._ ]*")
_PREFIX_RE = re.compile(
    r"^(?:_?SKETCH_|_?SCRIPT_|_?PLAY[ _-]+|_?IDEA_|_?FANTASY_|SATIRE_|PARODY_|"
    r"Essay_|Text_|Transcript_|Outspoken_|Outspoken |_Submitted [A-Za-z]+ |"
    r"_?Medium_|Post_|_)+",
    re.I,
)
_VERSION_SUFFIX_RE = re.compile(
    r"(?:[ _-]*\(?\bv(?:er(?:sion)?)?\.?\s*\d+\)?"
    r"|[ _-]*\(\d+\)"
    r"|[ _-]*revised?[ _-].*"
    r"|[ _-]*\bcopy\b"
    r"|[ _-]*\d{2}[-_]\d{2}[-_]\d{2,4}"
    r"|\s*\(v\d+\))+\s*$",
    re.I,
)

STOP_CAPS = {
    "The", "This", "That", "These", "Those", "There", "Then", "They", "Their",
    "Them", "His", "Her", "Its", "Our", "Your", "My", "Man", "Men", "Woman",
    "Women", "Both", "Because", "Source", "Writer", "Writers", "Structural",
    "Detailed", "Summary", "Open", "Questions", "Connection", "Setup", "Turning",
    "Rising", "Second", "First", "Third", "Fourth", "Fifth", "Point", "Note",
    "Notes", "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December", "Monday",
    "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
    "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Jan", "Feb", "Mar",
    "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec",
    "When", "While", "What", "Who", "Whom", "Whose", "Where", "Why", "How",
    "And", "But", "Or", "So", "If", "As", "At", "In", "On", "Of", "To", "For",
    "It", "He", "She", "We", "You", "One", "Two", "Three", "Al", "An", "A",
    "Wi", "Fi", "QR", "TV", "US", "USA", "OK", "LiveJournal", "Day", "Google",
    "Drive", "Highland", "Fountain", "PDF", "AbiWord", "Larry",  # keep? Larry is a real char -> remove from stop
}
STOP_CAPS.discard("Larry")


def norm_text(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[‘’“”]", "'", s)
    s = re.sub(r"[^a-z0-9']+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_title(s: str) -> str:
    s = s.strip().strip('"“”')
    s = _DATE_PREFIX_RE.sub("", s)
    s = _PREFIX_RE.sub("", s)
    s = _VERSION_SUFFIX_RE.sub("", s)
    s = re.sub(r"\.(highland|fountain|docx?|rtf|pdf|abw|txt)$", "", s, flags=re.I)
    s = re.sub(r"[^A-Za-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def load_jsonl(path):
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def read_card(archive_key: str):
    path = CARD_ROOT / archive_key
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    h1 = ""
    m = re.search(r"^#\s+(.+)$", text, re.M)
    if m:
        h1 = m.group(1).strip()
    # Detailed Description section only (that's where quotes + proper nouns live)
    dd = text
    m = re.search(r"##\s+Detailed Description\s*(.+?)(?:\n##\s|\Z)", text, re.S)
    if m:
        dd = m.group(1)
    quotes = []
    for q in _QUOTE_RE.findall(dd):
        if len(q.split()) >= MIN_QUOTE_WORDS:
            quotes.append(norm_text(q))
    quotes = [q for q in {q for q in quotes} if q]
    # candidate titles: H1 + any quoted string in the Source material (...) line
    titles = set()
    if h1:
        titles.add(norm_title(h1))
    ms = _SOURCE_LINE_RE.search(dd)
    if ms:
        for q in re.findall(r"[“\"]([^“”\"]{2,120})[”\"]", ms.group(1)):
            titles.add(norm_title(q))
    titles = {t for t in titles if t}
    # distinctive proper nouns in the Detailed Description
    caps = collections.Counter(
        t for t in _CAP_TOKEN_RE.findall(dd) if t not in STOP_CAPS
    )
    proper = {t.lower() for t, _ in caps.items()}
    return {"h1": h1, "quotes": quotes, "titles": titles, "proper": proper}


def score_pair(cand_stem_norm: str, cand_norm_text: str, cand_cap_lower: set, card):
    # quote containment
    q = card["quotes"]
    hits = [x for x in q if x and x in cand_norm_text]
    containment = (len(hits) / len(q)) if q else 0.0
    # title score
    title_score = 0.0
    best_title = ""
    for t in card["titles"]:
        r = difflib.SequenceMatcher(None, cand_stem_norm, t).ratio()
        # also a token-subset bonus: cand stem fully contained in title or vice versa
        cs, ts = set(cand_stem_norm.split()), set(t.split())
        if cs and ts:
            jacc = len(cs & ts) / len(cs | ts)
            r = max(r, jacc)
        if r > title_score:
            title_score, best_title = r, t
    # shared proper nouns
    shared = sorted(card["proper"] & cand_cap_lower)
    return {
        "quote_containment": round(containment, 3),
        "quotes_in_card": len(q),
        "quotes_matched": len(hits),
        "title_score": round(title_score, 3),
        "best_title_match": best_title,
        "shared_proper_nouns": shared,
        "shared_proper_noun_count": len(shared),
    }


def classify(s):
    c = s["quote_containment"]
    nq = s["quotes_in_card"]
    t = s["title_score"]
    n = s["shared_proper_noun_count"]
    if (c >= STRONG_CONTAINMENT and nq >= STRONG_CONTAINMENT_MIN_QUOTES) \
       or t >= STRONG_TITLE \
       or (c >= MIX_CONTAINMENT and t >= MIX_TITLE) \
       or (t >= STRONG_TITLE_WITH_NOUNS and n >= STRONG_MIN_NOUNS):
        return "STRONG"
    if t >= MOD_TITLE or c >= MOD_CONTAINMENT or n >= MOD_NOUNS:
        return "MODERATE"
    return "WEAK"


def assess(candidates_by_path, flag_rows, near_low, near_high):
    results = []
    for row in flag_rows:
        rp = row["relative_path"]
        cand = candidates_by_path.get(rp)
        if not cand:
            continue
        best = row["best_match_similarity"]
        if best >= FLAG_THRESHOLD:
            band = "flagged"
        elif near_low <= best < near_high:
            band = "near_miss"
        else:
            continue
        stem = Path(rp).name
        stem_norm = norm_title(stem)
        cand_norm = norm_text(cand["text"])
        cand_caps = {m.lower() for m in _CAP_TOKEN_RE.findall(cand["text"])
                     if m not in STOP_CAPS}
        per_match = []
        for m in row["top_matches"][:TOP_MATCHES_TO_CHECK]:
            card = read_card(m["archive_key"])
            if not card:
                continue
            sc = score_pair(stem_norm, cand_norm, cand_caps, card)
            sc["archive_key"] = m["archive_key"]
            sc["embedding_similarity"] = m["similarity"]
            sc["verdict"] = classify(sc)
            per_match.append(sc)
        if not per_match:
            continue
        order = {"STRONG": 0, "MODERATE": 1, "WEAK": 2}
        per_match.sort(key=lambda x: (order[x["verdict"]],
                                      -(x["quote_containment"] + x["title_score"])))
        results.append({
            "relative_path": rp,
            "band": band,
            "best_embedding_similarity": best,
            "overall_verdict": per_match[0]["verdict"],
            "matches": per_match,
        })
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--near-miss-low", type=float, default=NEAR_MISS_LOW_DEFAULT,
                    help=f"bottom of the near-miss band (default {NEAR_MISS_LOW_DEFAULT})")
    ap.add_argument("--dry-run", action="store_true",
                    help="print summary + distribution, write nothing")
    args = ap.parse_args()

    for p in (CANDIDATES_PATH, DEDUP_FLAGS_PATH):
        if not p.exists():
            raise SystemExit(f"missing input: {p}")
    if not CARD_ROOT.exists():
        raise SystemExit(f"card root not found: {CARD_ROOT}")

    candidates_by_path = {r["relative_path"]: r for r in load_jsonl(CANDIDATES_PATH)}
    flag_rows = load_jsonl(DEDUP_FLAGS_PATH)

    results = assess(candidates_by_path, flag_rows,
                     args.near_miss_low, FLAG_THRESHOLD)

    flagged = [r for r in results if r["band"] == "flagged"]
    near = [r for r in results if r["band"] == "near_miss"]

    def dist(rows, label):
        c = collections.Counter(r["overall_verdict"] for r in rows)
        print(f"\n{label} ({len(rows)}):")
        for v in ("STRONG", "MODERATE", "WEAK"):
            print(f"  {v:<9} {c.get(v, 0)}")

    print("=" * 70)
    print("Step 1b — title / proper-noun / quoted-phrase overlap check")
    print("=" * 70)
    dist(flagged, "Embedding-flagged candidates (LIST B)")
    dist(near, f"Near-miss band {args.near_miss_low:.2f}-{FLAG_THRESHOLD:.2f} (LIST C)")

    strong_flagged = [r for r in flagged if r["overall_verdict"] == "STRONG"]
    weak_flagged = [r for r in flagged if r["overall_verdict"] == "WEAK"]
    strong_near = [r for r in near if r["overall_verdict"] == "STRONG"]

    print(f"\n>>> {len(strong_flagged)}/{len(flagged)} flagged candidates are "
          f"structurally corroborated (STRONG) -> skim-confirm")
    print(f">>> {len(weak_flagged)}/{len(flagged)} flagged candidates have NO "
          f"structural corroboration (WEAK) -> need a real read")
    print(f">>> {len(strong_near)} near-miss candidates score STRONG -> "
          f"likely same-document matches the 0.75 cut missed")

    if args.dry_run:
        print("\nDRY RUN — nothing written.")
        return

    BATCHING_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_FLAGS_PATH.open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    write_report(flagged, near, args.near_miss_low)
    print(f"\nWrote {len(results)} rows -> {OUT_FLAGS_PATH}")
    print(f"Wrote report          -> {OUT_REPORT_PATH}")


def _fmt_match(m):
    pn = ", ".join(m["shared_proper_nouns"][:8])
    return (f"    [{m['verdict']}] emb {m['embedding_similarity']:.3f} · "
            f"quotes {m['quotes_matched']}/{m['quotes_in_card']} "
            f"(cont {m['quote_containment']:.2f}) · "
            f"title {m['title_score']:.2f} "
            f"(“{m['best_title_match']}”) · "
            f"proper [{pn}]\n"
            f"      -> {m['archive_key']}")


def write_report(flagged, near, near_low):
    L = []
    L.append("# Writings Step 1b — Overlap Check Results")
    L.append("")
    L.append("**Generated by:** `writings_step1b_title_overlap_check.py` (Code, 2026-09-06)")
    L.append("")
    L.append("Second, revision-resistant signal to corroborate Step 1's embedding "
             "flags. Three sub-signals per candidate↔card pair: verbatim "
             "**quoted-phrase containment** (fraction of the card's quoted source "
             "fragments found in the candidate text), **title similarity** "
             "(cleaned filename stem vs. the card's H1 and any cited source "
             "title), and **shared proper nouns**. Verdict combines them.")
    L.append("")
    L.append("- **STRONG** — structural agreement; treat as confirmed same-document "
             "with a skim, don't full-read.")
    L.append("- **MODERATE** — one signal fired; a quick look settles it.")
    L.append("- **WEAK** — embedding flagged it but nothing structural agrees; "
             "these are the real manual-review pile (coincidental theme match, "
             "or a same-document draft diverged past recognition).")
    L.append("")

    order = {"STRONG": 0, "MODERATE": 1, "WEAK": 2}
    for title, rows in (("LIST B — embedding-flagged (≥0.75)", flagged),
                        (f"LIST C — near-miss band {near_low:.2f}–0.75", near)):
        rows = sorted(rows, key=lambda r: (order[r["overall_verdict"]],
                                           -r["best_embedding_similarity"]))
        L.append("---")
        L.append("")
        L.append(f"## {title}")
        c = collections.Counter(r["overall_verdict"] for r in rows)
        L.append("")
        L.append(f"**{c.get('STRONG',0)} STRONG · {c.get('MODERATE',0)} MODERATE · "
                 f"{c.get('WEAK',0)} WEAK** (of {len(rows)})")
        for v in ("STRONG", "MODERATE", "WEAK"):
            grp = [r for r in rows if r["overall_verdict"] == v]
            if not grp:
                continue
            L.append("")
            L.append(f"### {v} ({len(grp)})")
            for r in grp:
                L.append("")
                L.append(f"- **`{r['relative_path']}`**")
                for m in r["matches"]:
                    L.append(_fmt_match(m))
        L.append("")
    OUT_REPORT_PATH.write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Audits the OpenAI-based proofreading/structuring pass that was run over
vlog transcripts, by diffing each `_Proofread/<year>/P_*.txt` file (still at
`projects in work/Just_The_Ideas/Sources/vlog transcripts/_Proofread/` — not
moved) against its pre-proofreading original in `Current Transcriptions/`,
now staged under `projects in work/ProseClean/Raw Sources/` alongside the
older `Old/` folder, as input material for the prose_clean-based re-do of
the 18 files this audit flagged as severely truncated.

This mirrors the anti-fabrication auditing approach built for `prose_clean`
(`full_similarity_scan.py`) — a difflib word-level similarity ratio plus a
length-weighted risk score, so long+heavily-changed files surface as highest
priority rather than short files where a low ratio is mostly noise.

`Current Transcriptions` supersedes the earlier `Old/` folder as the
baseline — `Old` only covered 5 year-months and, on inspection, contained at
least one severely truncated file (a ~220-word capture of what turned out to
be a ~3,600-word recording) that produced a spurious "16x expansion" false
positive. `Current Transcriptions` covers all years 2021-2025 that
`_Proofread` does. `Old/` is kept alongside for reference but no longer used
by this script.

Filename quirks handled: `Current Transcriptions` mixes dotted ("14.30") and
non-dotted ("1430") time formats inconsistently across and even within a
single year, and a few files use a dashed date ("2022-09-16") instead of
dotted ("2022.09.16"). ~73 (date, time) keys have more than one candidate
file on one or both sides — these are NOT assumed to be duplicates of each
other (a real bug: two distinct short recordings can share a timestamp, as
found with "2023.11.28 1733.txt" vs "...1733 musical by choice.txt", one
5,402 words and unrelated in content to the other's 145). Resolved instead
by actual content-similarity-based greedy assignment across every candidate
pair at that key — see `content_similarity()`.

Usage:
    ./vlog_proofread_diff_audit.py

Project: ProseClean
Status: paused
Needs: stdlib only
"""

import difflib
import json
import math
import re
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

PROSECLEAN_DIR = paths.WORKING_FOLDER / "projects in work" / "ProseClean"
BASELINE_DIR = PROSECLEAN_DIR / "Raw Sources" / "Current Transcriptions"
PROOFREAD_DIR = paths.RAW_SOURCE_DATA / "Vlog Transcripts" / "vlog transcripts" / "_Proofread"
OUT_DIR = PROSECLEAN_DIR

# A small number of baseline files were found (against the old `Old/`
# baseline) to be contaminated with a leaked processing instruction instead
# of real content. Kept as a safety check in case `Current Transcriptions`
# has any of the same contamination.
LEAKED_INSTRUCTION = "Add newlines between each paragraph with logical breaks."
CORRUPTED_BASELINE_WORD_THRESHOLD = 5

DATE_RE = re.compile(r"(\d{4})[.\-](\d{2})[.\-](\d{2})")
TIME_DOT_RE = re.compile(r"(\d{2})\.(\d{2})(?!\d)")
TIME_NODOT_RE = re.compile(r"\b(\d{4})\b")


def parse_key(filename, strip_prefix=None):
    name = filename
    if strip_prefix and name.startswith(strip_prefix):
        name = name[len(strip_prefix):]
    date_m = DATE_RE.search(name)
    if not date_m:
        return None, None
    date = ".".join(date_m.groups())
    rest = name[date_m.end():]
    dot_m = TIME_DOT_RE.search(rest)
    if dot_m:
        return date, dot_m.group(1) + dot_m.group(2)
    nodot_m = TIME_NODOT_RE.search(rest)
    if nodot_m:
        return date, nodot_m.group(1)
    return date, None


def word_tokenize(text):
    return text.split()


def diff_stats(old_text, new_text):
    old_words = word_tokenize(old_text)
    new_words = word_tokenize(new_text)
    ratio = difflib.SequenceMatcher(None, old_words, new_words).ratio()
    old_wc = len(old_words)
    new_wc = len(new_words)
    change_pct = (1 - ratio) * 100
    risk = (1 - ratio) * math.log2(max(old_wc, 2))
    size_ratio = (new_wc / old_wc) if old_wc else None
    return {
        "similarity_ratio": round(ratio, 4),
        "change_pct": round(change_pct, 2),
        "old_word_count": old_wc,
        "new_word_count": new_wc,
        "size_ratio": round(size_ratio, 3) if size_ratio is not None else None,
        "risk_score": round(risk, 3),
    }


def content_similarity(path_a, path_b):
    text_a = path_a.read_text(encoding="utf-8", errors="replace")
    text_b = path_b.read_text(encoding="utf-8", errors="replace")
    return difflib.SequenceMatcher(None, word_tokenize(text_a), word_tokenize(text_b)).ratio()


def main():
    # Build candidate lists WITHOUT collapsing duplicates yet — a same-minute
    # timestamp can legitimately hold two distinct short recordings (e.g. a
    # plain "1733.txt" and a separately-named "1733 musical by choice.txt"
    # both existing for real), and collapsing by "pick the longer one" before
    # matching caused a real bug: a 145-word recording got discarded in favor
    # of an unrelated 5,402-word recording that happened to share a timestamp.
    baseline_candidates = defaultdict(list)
    for path in BASELINE_DIR.glob("*/*.txt"):
        date, time_key = parse_key(path.name)
        if date is None:
            continue
        baseline_candidates[(date, time_key)].append(path)

    proofread_candidates = defaultdict(list)
    for path in PROOFREAD_DIR.glob("*/*.txt"):
        date, time_key = parse_key(path.name, strip_prefix="P_")
        if date is None:
            continue
        proofread_candidates[(date, time_key)].append(path)

    matched = []
    fallback_matches = []
    disambiguation_notes = []
    used_baseline_paths = set()
    used_proof_paths = set()

    # Pass 1: every (date, time) key present on both sides. Singleton-vs-
    # singleton is a direct pair; anything with >1 candidate on either side
    # is disambiguated by actual content similarity (greedy: best match
    # first, each path usable at most once), not by name or length.
    all_keys = set(baseline_candidates) | set(proofread_candidates)
    for key in all_keys:
        base_list = baseline_candidates.get(key, [])
        proof_list = proofread_candidates.get(key, [])
        if not base_list or not proof_list:
            continue
        if len(base_list) == 1 and len(proof_list) == 1:
            matched.append((base_list[0], proof_list[0]))
            used_baseline_paths.add(base_list[0])
            used_proof_paths.add(proof_list[0])
            continue

        # Ambiguous key: score every base x proof pair, assign greedily.
        pairs = []
        for b in base_list:
            for p in proof_list:
                pairs.append((content_similarity(b, p), b, p))
        pairs.sort(key=lambda t: t[0], reverse=True)
        used_b, used_p = set(), set()
        chosen = []
        for score, b, p in pairs:
            if b in used_b or p in used_p:
                continue
            used_b.add(b)
            used_p.add(p)
            chosen.append((b, p, score))
        for b, p, score in chosen:
            matched.append((b, p))
            used_baseline_paths.add(b)
            used_proof_paths.add(p)
        disambiguation_notes.append({
            "key": key,
            "baseline_candidates": [b.name for b in base_list],
            "proofread_candidates": [p.name for p in proof_list],
            "chosen_pairs": [{"baseline": b.name, "proofread": p.name, "similarity": round(s, 4)} for b, p, s in chosen],
        })

    # Pass 2: fallback — leftover baseline/proofread files sharing only a
    # date (not a matching time key), when exactly one of each remains
    # unmatched for that date (handles inconsistently-renamed "Short Cuts"-
    # style special files where the time itself doesn't line up).
    leftover_baseline_by_date = defaultdict(list)
    for key, paths in baseline_candidates.items():
        for p in paths:
            if p not in used_baseline_paths:
                leftover_baseline_by_date[key[0]].append(p)
    leftover_proof_by_date = defaultdict(list)
    for key, paths in proofread_candidates.items():
        for p in paths:
            if p not in used_proof_paths:
                leftover_proof_by_date[key[0]].append(p)

    for date, base_list in leftover_baseline_by_date.items():
        proof_list = leftover_proof_by_date.get(date, [])
        if len(base_list) == 1 and len(proof_list) == 1:
            fallback_matches.append((base_list[0], proof_list[0]))
            used_baseline_paths.add(base_list[0])
            used_proof_paths.add(proof_list[0])

    unmatched_baseline = [p for paths in baseline_candidates.values() for p in paths if p not in used_baseline_paths]
    unmatched_proof = [p for paths in proofread_candidates.values() for p in paths if p not in used_proof_paths]

    results = []
    for base_path, proof_path in matched + fallback_matches:
        old_text = base_path.read_text(encoding="utf-8", errors="replace")
        new_text = proof_path.read_text(encoding="utf-8", errors="replace")
        stats = diff_stats(old_text, new_text)
        stats["baseline_file"] = str(base_path.relative_to(BASELINE_DIR.parent))
        stats["proofread_file"] = str(proof_path.relative_to(PROOFREAD_DIR.parent))
        stats["is_fallback_match"] = (base_path, proof_path) in fallback_matches

        real_content = old_text.replace(LEAKED_INSTRUCTION, "").strip()
        stats["baseline_corrupted"] = (
            LEAKED_INSTRUCTION in old_text
            and len(real_content.split()) < CORRUPTED_BASELINE_WORD_THRESHOLD
        )
        results.append(stats)

    clean_results = [r for r in results if not r["baseline_corrupted"]]
    corrupted_results = [r for r in results if r["baseline_corrupted"]]
    clean_results.sort(key=lambda r: r["risk_score"], reverse=True)
    all_results = clean_results + corrupted_results

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "diff_results.json").write_text(
        json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "unmatched.json").write_text(
        json.dumps(
            {
                "unmatched_baseline": [str(p.relative_to(BASELINE_DIR.parent)) for p in unmatched_baseline],
                "unmatched_proofread": [str(p.relative_to(PROOFREAD_DIR.parent)) for p in unmatched_proof],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (OUT_DIR / "baseline_dedup_notes.json").write_text(
        json.dumps(disambiguation_notes, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    print(f"Baseline files found (Current Transcriptions): {sum(len(v) for v in baseline_candidates.values())}")
    print(f"  distinct (date,time) keys: {len(baseline_candidates)}  (ambiguous keys needing content-based disambiguation: {len(disambiguation_notes)})")
    print(f"Proofread files found: {sum(len(v) for v in proofread_candidates.values())}")
    print(f"Matched pairs (exact): {len(matched)}")
    print(f"Matched pairs (fallback, same-date single-leftover): {len(fallback_matches)}")
    print(f"Total matched: {len(all_results)}")
    print(f"  of which corrupted-baseline (excluded from ranking): {len(corrupted_results)}")
    print(f"Unmatched baseline (no proofread counterpart found): {len(unmatched_baseline)}")
    print(f"Unmatched proofread (no baseline — can't audit): {len(unmatched_proof)}")
    print()

    if clean_results:
        change_pcts = sorted(r["change_pct"] for r in clean_results)
        n = len(change_pcts)
        print(f"change_pct (clean comparisons only) — min: {change_pcts[0]:.1f}  median: {change_pcts[n//2]:.1f}  "
              f"mean: {sum(change_pcts)/n:.1f}  max: {change_pcts[-1]:.1f}")
        print()
        print("Top 20 highest-risk (most changed, weighted by length):")
        for r in clean_results[:20]:
            print(f"  risk={r['risk_score']:6.2f}  change={r['change_pct']:5.1f}%  "
                  f"words={r['old_word_count']:>5}->{r['new_word_count']:<5}  {r['proofread_file']}")

    if corrupted_results:
        print()
        print("Excluded as corrupted-baseline:")
        for r in corrupted_results:
            print(f"  {r['baseline_file']}  (old_words={r['old_word_count']}, would-be change={r['change_pct']:.1f}%)")

    print(f"\nWrote {OUT_DIR / 'diff_results.json'}")
    print(f"Wrote {OUT_DIR / 'unmatched.json'}")
    print(f"Wrote {OUT_DIR / 'baseline_dedup_notes.json'}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Journaling Extraction Requirement 3 (clean text, sentence units, paragraph units, content hash) on the validated vlog transcripts: a 35-file pilot sample or all 1,105. Dry run by default.

Reads `Raw Source Data/Vlog Transcripts/Validated Transcripts/` (never writes to it), runs `pa.journal_units.extract()` on every transcript, and prints a report: corpus-wide counts
(paragraph_basis split, moved paragraph boundaries, `<unk>` replacements, eligibility flag totals, `lyrics_possible` entries), the pilot sample by category (sample scope), distributions
under `source` vs `derived_4s`, a stability check (a second independent run must be byte-identical) and an offset round-trip verification over every chosen file. No API calls.

`--apply` writes JSONL sidecars (overwritten each run; they are derived and cheap to rebuild) to `Archive Index/vlog_extraction_pilot/` (scope sample) or
`Archive Index/vlog_extraction_full/` (scope full):
  entries.jsonl     per-entry totals: source_uid, content_hash, unit/paragraph counts, paragraph_basis, flags, moved_boundaries, ...
  units.jsonl       sentence units: source_uid, offset id `source-uid:rawstart-rawend`, index, text, clean + raw offsets, eligibility flags, segmenter_version
  paragraphs.jsonl  paragraph units: same id convention, basis, offsets, unit_range, flags (`boundary_moved`)
  sample.jsonl      (sample scope only) which files were picked and why
source_uid comes from `source_uid_index.jsonl` by SHA-256 of the raw bytes (null, with flag `no_source_uid`, if the hash is not in the index).

Usage:
    python3 "py scripts/vlog_extraction_pilot.py"                      # dry run on the 35-file sample
    python3 "py scripts/vlog_extraction_pilot.py" --scope full         # dry run on all transcripts
    python3 "py scripts/vlog_extraction_pilot.py" --scope full --apply # write the sidecars

Project: Personal Archaeology — Extraction (Journaling, Requirement 3)
Status: active
Needs: stdlib only
"""
import argparse
import hashlib
import json
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import journal_units as ju  # noqa: E402
from pa import paths  # noqa: E402

DATA_DIR = paths.VLOG_EXTRACTION_PILOT
FULL_DIR = paths.VLOG_EXTRACTION_FULL
SIDECARS = ("entries.jsonl", "units.jsonl", "paragraphs.jsonl", "sample.jsonl")

# Files chosen by hand for a property no rule can express (artifacts, odd breaks); everything else is picked by rule.
FIXED = {
    "2024/2024_08/2024.08.17 2116.txt": ("single_line", "unproofread longer Current version, one sentence per paragraph"),
    "2023/2023_10/2023.10.15 walk and talk #1.txt": ("single_line", "unproofread longer Current version, no timestamp in name"),
    "2025/2025_01/2025.01.04 1848 Current.txt": ("suffix", "' Current' suffix; unproofread, normally paragraphed"),
    "2022/2022_05/2022.05.22 1213 Clean.txt": ("suffix", "' Clean' suffix; three [lyrics abridged] markers, all-caps sung lyrics"),
    "2024/2024_08/2024.08.15 2149 Clean.txt": ("suffix", "' Clean' suffix; two [inaudible: ...] markers"),
    "2023/2023_11/2023.11.28 1733 Clean.txt": ("suffix", "' Clean' suffix; [Computer turned off.] annotation, line breaks inside paragraphs"),
    "2022/2022_08/2022.08.14 0232 Clean.txt": ("mixed", "mixed (54% single-sentence paragraphs), ' Clean' suffix, parenthetical aside"),
    "2024/2024_03/P_2024.03.15 0844.txt": ("mixed", "mixed (86% single-sentence paragraphs)"),
    "2025/2025_12/2025.12.24 0015.txt": ("mixed", "mixed (99% single-sentence paragraphs, long)"),
    "2026/2026_04/2026.04.11 1413.txt": ("single_paragraph", "tiny note: one paragraph, one word"),
    "2024/2024_07/P_2024.07.14 0335.txt": ("single_paragraph", "tiny note: one paragraph, eight words"),
    "2022/2022_01/P_2022.01.11 1402.txt": ("single_paragraph", "one unbroken block of 128 words, no breaks (`no_paragraph_breaks`)"),
    "2023/2023_07/P_2023.07.30 0001 late night ramble.txt": ("zero_zero_zero_one", "'0001' no-timestamp filename"),
    "2025/2025_11/P_2025.11.00 0001.txt": ("unknown_day", "'2025.11.00' unknown-day filename; paragraph break falls mid-sentence"),
    "2025/2025_10/P_2025.10.10 2244.txt": ("edge", "four `<unk>` tokens (Whisper stand-in for '&': D<unk>D)"),
    "2023/2023_11/P_2023.11.14 0438.txt": ("edge", "source paragraph breaks fall mid-sentence after 'Mr.' (three times)"),
    "2024/2024_03/P_2024.03.14 1012 Talk with Bryan.txt": ("long", "longest transcript (13,685 words), Bryan call"),
    "2024/2024_05/P_2024.05.28 1600 Therapy.txt": ("long", "therapy entry, 11,643 words; paragraph breaks mid-sentence"),
}


CURRENT13 = [  # the 13 longer unproofread Current versions kept in the 2026-10-14 validation
    "2022/2022_04/2022.04.17 22.33 Current.txt", "2023/2023_05/2023.05.21 2359 Current.txt", "2023/2023_10/2023.10.15 walk and talk #1.txt",
    "2024/2024_04/2024.04.27 1944 Current.txt", "2024/2024_08/2024.08.17 2116.txt", "2024/2024_09/2024.09.12 0828.txt", "2024/2024_10/2024.10.17 0916.txt",
    "2025/2025_01/2025.01.04 1848 Current.txt", "2025/2025_03/2025.03.02 0944 Current.txt", "2025/2025_03/2025.03.06 2208.txt",
    "2025/2025_09/2025.09.25 1606 Current.txt", "2025/2025_11/2025.11.03 2107 Current.txt", "2025/2025_11/2025.11.19 2011.txt",
]


def rel_paths():
    return sorted(f.relative_to(paths.VLOG_VALIDATED).as_posix() for f in paths.VLOG_VALIDATED.rglob("*.txt") if not any(part.startswith("_archived") for part in f.parts))


def load_uids():
    """sha256 of raw bytes -> [source-uid, ...] for vlog rows of source_uid_index.jsonl."""
    by_hash = defaultdict(list)
    if paths.SOURCE_UID_INDEX.exists():
        for line in paths.SOURCE_UID_INDEX.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r.get("corpus") == "vlog" and r.get("status") != "missing":
                by_hash[r["content_hash"]].append(r["uid"])
    return by_hash


def measure_all(rels, uids, **params):
    """Extract every transcript once -> {rel: (raw_sha256, source_uid or None, result)}. Raw is read as bytes and decoded utf-8, never written."""
    out = {}
    for rel in rels:
        b = (paths.VLOG_VALIDATED / rel).read_bytes()
        sha = hashlib.sha256(b).hexdigest()
        cands = uids.get(sha, [])
        uid = cands[0] if len(cands) == 1 else None
        out[rel] = (sha, uid, ju.extract(b.decode("utf-8"), id_prefix=uid, filename=rel.rsplit("/", 1)[-1], **params), len(cands))
    return out


def pick_sample(meas):
    """Deterministic pilot sample -> [(rel, category, reason)]. Rules first, then the hand-picked FIXED files."""
    picked = {rel: FIXED[rel] for rel in FIXED if rel in meas}
    tot = {rel: m[2]["totals"] for rel, m in meas.items()}
    name = lambda rel: rel.rsplit("/", 1)[-1]  # noqa: E731

    spl = sorted((rel for rel, t in tot.items() if "sentence_per_line" in t["flags"] and rel[:4] >= "2025" and rel >= "2025/2025_12" and rel not in picked),
                 key=lambda r: (tot[r]["word_count"], r))
    for q in (0.08, 0.3, 0.55, 0.8, 0.97):
        rel = spl[min(len(spl) - 1, int(q * len(spl)))]
        picked.setdefault(rel, ("single_line", f"every paragraph a single sentence; word-count quantile {q} of the Dec 2025 to 2026 single-line files"))

    normal = sorted((rel for rel, t in tot.items() if t["paragraph_basis"] == "source" and t["source_paragraph_count"] >= 2 and name(rel).startswith("P_")
                     and not re.search(r" (Clean|Current)\.txt$", rel) and " 0001" not in rel and ".00 " not in rel and rel not in picked),
                    key=lambda r: (tot[r]["word_count"], r))
    for q in (0.0, 0.05, 0.12, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.88, 0.95):
        rel = normal[min(len(normal) - 1, int(q * len(normal)))]
        picked.setdefault(rel, ("normal", f"normally paragraphed P_ file; word-count quantile {q} of {len(normal)} eligible files"))
    return [(rel, cat, why) for rel, (cat, why) in sorted(picked.items())]


def build_rows(rel, meas_row):
    sha, uid, result, n_cands = meas_row
    t, flags = dict(result["totals"]), list(result["totals"]["flags"])
    if n_cands != 1:
        flags.append("no_source_uid" if not n_cands else "ambiguous_source_uid")
    t.update({"source_uid": uid, "raw_sha256": sha, "file": f"Vlog Transcripts/Validated Transcripts/{rel}", "flags": flags})
    entry = {k: t[k] for k in ("source_uid", "content_hash", "raw_sha256", "file", "unit_count", "eligible_unit_count", "paragraph_count", "source_paragraph_count",
                               "raw_paragraph_count", "paragraph_basis", "single_sentence_paragraph_fraction", "flags", "artifacts_removed", "replacements",
                               "moved_boundaries", "moved_boundary_count", "lyrics_possible_basis", "raw_char_count", "cleaned_char_count", "cleaned_equals_raw", "word_count",
                               "segmenter_version", "params")}
    units = [{"source_uid": uid, "content_hash": result["content_hash"], **u} for u in result["units"]]
    paras = [{"source_uid": uid, "content_hash": result["content_hash"], **p} for p in result["paragraphs"]]
    return entry, units, paras


def dumps(rows):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def dist(vals):
    if not vals:
        return "n=0"
    v = sorted(vals)
    q = lambda p: v[min(len(v) - 1, int(p * len(v)))]  # noqa: E731
    return f"n={len(v)} min={v[0]} p25={q(.25)} median={q(.5)} p75={q(.75)} p90={q(.9)} max={v[-1]} mean={statistics.mean(v):.1f}"


def marked(result, para):
    """A paragraph's text with ' | ' between sentence units, for eyeballing splits."""
    us = [u for u in result["units"] if u["source_paragraph_index"] == para]
    return " | ".join(u["text"].replace("\n", "⏎") for u in us)


def elig_counts(units):
    return {"units": len(units), "eligible": sum(u["eligible"] for u in units), "too_short": sum(u["filters"]["too_short"] for u in units),
            "too_long": sum(u["filters"]["too_long"] for u in units), "duplicate": sum(u["filters"]["duplicate_of"] is not None for u in units),
            "short_and_duplicate": sum(u["filters"]["too_short"] and u["filters"]["duplicate_of"] is not None for u in units)}


def main(apply, show_splits, scope):
    rels = rel_paths()
    uids = load_uids()
    print(f"Validated transcripts on disk: {len(rels)} (expected 1105); scope: {scope}; segmenter {ju.SEGMENTER_VERSION}")
    meas = measure_all(rels, uids)
    rows_all = {rel: build_rows(rel, meas[rel]) for rel in rels}
    tot_all = {rel: m[2]["totals"] for rel, m in meas.items()}

    print("\n== Corpus-wide (all transcripts) ==")
    print(f"entries {len(rels)}; units {sum(t['unit_count'] for t in tot_all.values())}; paragraphs {sum(t['paragraph_count'] for t in tot_all.values())}; "
          f"source uid found for {sum(m[1] is not None for m in meas.values())} of {len(rels)}")
    print(f"paragraph_basis: {dict(Counter(t['paragraph_basis'] for t in tot_all.values()))}   (derived_4s expected about 100)")
    print(f"flags: {dict(Counter(f for r in rows_all.values() for f in r[0]['flags']))}")
    cur13 = [r for r in CURRENT13 if r in tot_all]
    print(f"13 unproofread Current versions ({len(cur13)} found) -> basis: {dict(Counter(tot_all[r]['paragraph_basis'] for r in cur13))}")
    edits = Counter(e["kind"] for m in meas.values() for e in m[2]["edits"])
    print(f"edits applied: {dict(edits)}; files with edits: {sum(1 for m in meas.values() if m[2]['edits'])}")
    unk_files = [r for r in rels if any(e['kind'] == 'unk_to_ampersand' for e in meas[r][2]['edits'])]
    print(f"`<unk>` -> `&`: {edits.get('unk_to_ampersand', 0)} replacements in {len(unk_files)} files; `<unk>` left in any cleaned text: {sum(m[2]['cleaned'].count(ju.UNK) for m in meas.values())}")
    mv = [(r, t["moved_boundary_count"]) for r, t in tot_all.items() if t["moved_boundary_count"]]
    print(f"moved paragraph boundaries: {sum(n for _, n in mv)} in {len(mv)} files; by reason {dict(Counter(b['reason'] for t in tot_all.values() for b in t['moved_boundaries']))}")
    print(f"paragraphs before/after moves: raw {sum(t['raw_paragraph_count'] for t in tot_all.values())}, aligned {sum(t['source_paragraph_count'] for t in tot_all.values())}")
    ly = [r for r in rels if "lyrics_possible" in rows_all[r][0]["flags"]]
    print(f"lyrics_possible entries: {len(ly)}")
    for r in ly:
        print(f"   {r}")
    br = [m for r in rels for m in ju.BRACKET_RE.findall(meas[r][2]["cleaned"])]
    print(f"other bracketed text left in place: {Counter(br).most_common(5)}")
    allu = [u for r in rels for u in rows_all[r][1]]
    print(f"eligibility (all units; flags, nothing deleted): {elig_counts(allu)}")
    multi = [t["single_sentence_paragraph_fraction"] for t in tot_all.values() if t["source_paragraph_count"] >= 2]
    print("derive-threshold sensitivity (>= 2 aligned paragraphs, share of single-sentence paragraphs >= x): "
          + ", ".join(f"{th}: {sum(f >= th for f in multi)}" for th in (0.3, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0)))

    sample = pick_sample(meas) if scope == "sample" else [(r, "all", "full run") for r in rels]
    chosen = [r for r, _, _ in sample]
    if scope == "sample":
        print(f"\n== Pilot sample: {len(sample)} files ==")
        print("category counts (primary category per file):", dict(Counter(c for _, c, _ in sample)))
        for rel, cat, why in sample:
            t = tot_all[rel]
            print(f"  [{cat:16}] {rel}  ({t['word_count']}w, {t['source_paragraph_count']}p, basis {t['paragraph_basis']}) - {why}")

    # stability: a second independent run from fresh reads of the chosen files
    second_meas = measure_all(chosen, uids)
    same = all(dumps([rows_all[r][0]]) == dumps([build_rows(r, second_meas[r])[0]]) and dumps(rows_all[r][1]) == dumps(build_rows(r, second_meas[r])[1])
               and dumps(rows_all[r][2]) == dumps(build_rows(r, second_meas[r])[2]) for r in chosen)
    problems = {}
    for rel in chosen:
        pr = ju.verify((paths.VLOG_VALIDATED / rel).read_text(encoding="utf-8"), meas[rel][2])
        if pr:
            problems[rel] = pr

    entries = [rows_all[r][0] for r in chosen]
    units = [u for r in chosen for u in rows_all[r][1]]
    paras = [p for r in chosen for p in rows_all[r][2]]
    print(f"\n== Totals ({scope}) ==")
    print(f"entries {len(entries)}  units {len(units)}  paragraphs {len(paras)}  with source_uid {sum(e['source_uid'] is not None for e in entries)}")
    print(f"cleaned text identical to raw: {sum(e['cleaned_equals_raw'] for e in entries)} of {len(entries)}")
    print(f"basis: {dict(Counter(e['paragraph_basis'] for e in entries))}; flags: {dict(Counter(f for e in entries for f in e['flags']))}")
    if scope == "sample":
        print("\nPer category:")
        for cat in sorted({c for _, c, _ in sample}):
            es = [rows_all[r][0] for r, c, _ in sample if c == cat]
            print(f"  {cat:18} files {len(es):2}  units {sum(e['unit_count'] for e in es):6}  eligible {sum(e['eligible_unit_count'] for e in es):6}  paragraphs {sum(e['paragraph_count'] for e in es):5}  basis {dict(Counter(e['paragraph_basis'] for e in es))}")

    n = max(len(units), 1)
    c = elig_counts(units)
    print(f"\n== Eligibility flags ({scope}; every unit stays in the sidecar) ==")
    print(f"exact_substring failures {sum(not u['filters']['exact_substring'] for u in units)}; unit text differs from raw slice (edit inside the unit) {sum(not u['filters']['raw_exact'] for u in units)}")
    print(f"too short (< {ju.MIN_WORDS} words) {c['too_short']} ({100*c['too_short']/n:.1f}%); later duplicate {c['duplicate']} ({100*c['duplicate']/n:.1f}%), of which also too short {c['short_and_duplicate']}; "
          f"too long (> {ju.MAX_WORDS} words, informational) {c['too_long']}; eligible {c['eligible']} ({100*c['eligible']/n:.1f}%)")
    print(f"entries with 0 eligible units: {[e['file'].rsplit('/', 1)[-1] for e in entries if e['eligible_unit_count'] == 0]}")
    print(f"most frequent too-short units: {Counter(u['text'].lower() for u in units if u['filters']['too_short']).most_common(8)}")
    print(f"most frequent duplicates: {Counter(u['text'].lower() for u in units if u['filters']['duplicate_of'] and not u['filters']['too_short']).most_common(5)}")
    print(f"units whose text contains a paragraph break (merged across a moved boundary): {sum(1 for u in units if chr(10) * 2 in u['text'] or (chr(10) in u['text'] and u['raw_end'] - u['raw_start'] != len(u['text'])))}")

    print("\n== Distributions: source vs derived_4s ==")
    for basis in ("source", "derived_4s"):
        es = [e for e in entries if e["paragraph_basis"] == basis]
        ps = [p for p in paras if p["basis"] == basis]
        print(f"{basis}: {len(es)} entries; units/entry {dist([e['unit_count'] for e in es])}")
        print(f"   paragraph_count/entry {dist([e['paragraph_count'] for e in es])}")
        print(f"   units/paragraph {dist([p['unit_count'] for p in ps])}")
    d4 = [e for e in entries if e["paragraph_basis"] == "derived_4s"]
    print(f"derived_4s: aligned source paragraphs {sum(e['source_paragraph_count'] for e in d4)} -> derived paragraphs {sum(e['paragraph_count'] for e in d4)}; "
          f"groups of 1-3 units: {sum(1 for p in paras if p['basis'] == 'derived_4s' and p['unit_count'] < 4)} (one trailing group per entry at most)")

    print("\n== Stability and verification ==")
    print(f"two independent runs byte-identical (entries, units, paragraphs, ids, hashes): {same}")
    print(f"offset round-trip / id verification problems over {len(chosen)} files: {len(problems)} files" + (f" {dict(list(problems.items())[:3])}" if problems else ""))
    ids = [u["id"] for u in units]
    pids = [p["id"] for p in paras]
    print(f"unit ids unique: {len(ids) == len(set(ids))} ({len(ids)}); paragraph ids unique: {len(pids) == len(set(pids))} ({len(pids)}); every record carries segmenter_version: "
          f"{all(u['segmenter_version'] == ju.SEGMENTER_VERSION for u in units) and all(p['segmenter_version'] == ju.SEGMENTER_VERSION for p in paras)}")
    nouid = [e["file"] for e in entries if e["source_uid"] is None]
    print(f"entries without a single source_uid: {nouid}")

    if show_splits:
        rnd = random.Random(7)
        print(f"\n== {show_splits} random paragraphs with unit boundaries marked ' | ' ==")
        pool = [(rel, pi) for rel in chosen for pi in range(tot_all[rel]["source_paragraph_count"]) if marked(meas[rel][2], pi).count(" | ") >= 1]
        for rel, pi in rnd.sample(pool, min(show_splits, len(pool))):
            print(f"-- {rel} para {pi}\n   {marked(meas[rel][2], pi)[:900]}")

    out_dir = DATA_DIR if scope == "sample" else FULL_DIR
    if not apply:
        print(f"\nDRY RUN - nothing written. Re-run with --apply to write the sidecars to {out_dir}.")
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    out = {"entries.jsonl": entries, "units.jsonl": units, "paragraphs.jsonl": paras,
           "sample.jsonl": [{"file": f"Vlog Transcripts/Validated Transcripts/{r}", "category": c, "reason": w, "source_uid": rows_all[r][0]["source_uid"]} for r, c, w in sample]}
    if scope != "sample":
        del out["sample.jsonl"]
    for fn, rows in out.items():
        (out_dir / fn).write_text(dumps(rows), encoding="utf-8")
        print(f"wrote {out_dir / fn} ({len(rows)} rows)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the sidecars (default: dry run)")
    ap.add_argument("--scope", choices=("sample", "full"), default="sample", help="sample: the 35-file pilot (default); full: all validated transcripts")
    ap.add_argument("--show-splits", type=int, default=0, metavar="N", help="print N random sample paragraphs with unit boundaries marked")
    a = ap.parse_args()
    main(a.apply, a.show_splits, a.scope)

#!/usr/bin/env python3
"""
vlog_validated_rekey.py

Re-keys the vlog Step 0/Step 1 files from the deleted `vlog transcripts/...` tree to the
validated set in `Raw Source Data/Vlog Transcripts/Validated Transcripts/` (1,105
transcripts, 2026-10-14 validation), and reports filename problems. Never touches Raw.

Inputs: Validated Transcripts/YYYY/YYYY_MM/*.txt, the pre-re-mint source UID index
(newest `source_uid_index.pre-remint-*.jsonl.bak`; its vlog rows give each unchanged
file's old path via its SHA-256), vlog_step0_candidates.jsonl,
vlog_step1_embeddings.jsonl, vlog_step1_dedup_flags.jsonl, phaseB_embeddings.jsonl.

What it does, per validated file:
  - SHA-256 matches an old vlog UID  -> unchanged: candidate text and embedding are
    reused and the path is re-pointed; the dedup flag row is reused likewise.
  - no match (the 13 longer Current versions) -> new text read from disk, embedded with
    Ollama (qwen3-embedding:4b), dedup flag recomputed against the live archive
    (same cap, top-3 and 0.75 threshold as vlog_step1_dedup_check.py).
  Old rows with no validated file (the 3 lyrics-only exclusions, plus the 13 replaced
  originals) are dropped.
Also reports, without renaming anything: files carrying a ` Clean` / ` Current` filename
suffix, files lacking the `P_` prefix, and the unknown-day (`.00`) files.

Output: the dry run prints counts that must reconcile to the validated total. `--apply`
backs up the three files (`*.pre-validated-<date>.bak`) and rewrites them keyed by the
path relative to `Raw Source Data/Vlog Transcripts/`. The source UID index and lineage
are handled by mint_source_uids.py, not here. Embedding needs Ollama running.

Usage:
    python3 vlog_validated_rekey.py            # dry run: report only
    python3 vlog_validated_rekey.py --apply

Project: Personal Archaeology — Writings/Vlog extraction
Status: active
Needs: pip: numpy; Ollama (qwen3-embedding:4b)
"""

import argparse
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))      # sibling scripts
from pa import paths  # noqa: E402
import mint_source_uids as msu  # noqa: E402
import vlog_step1_dedup_check as dedup  # noqa: E402

VLOG_ROOT = paths.RAW_SOURCE_DATA / "Vlog Transcripts"
VALIDATED = VLOG_ROOT / "Validated Transcripts"
AI = paths.ARCHIVE_INDEX
CANDIDATES = AI / "vlog_step0_candidates.jsonl"
EMBEDDINGS = AI / "vlog_step1_embeddings.jsonl"
FLAGS = AI / "vlog_step1_dedup_flags.jsonl"
EXPECTED_TOTAL = 1105
SUFFIX_RE = re.compile(r" (Clean|Current)\.txt$")
OLD_PREFIX = "Vlog Transcripts/"  # index locators carry this; step files do not


def sha256_file(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def old_index_path():
    """The index as it was before the vlog re-mint (its vlog rows carry the old
    `vlog transcripts/...` paths the step files are keyed on); falls back to the live
    index if mint_source_uids.py has not been applied yet."""
    baks = sorted(AI.glob("source_uid_index.pre-remint-*.jsonl.bak"))
    return baks[-1] if baks else msu.OUT_PATH


def transcripts():
    return sorted(
        f for f in VALIDATED.rglob("*.txt")
        if f.name not in msu.VLOG_EXCLUDED_NAMES and "_archived" not in f.parts[-2]
    )


def main(apply):
    files = transcripts()
    print(f"Validated transcripts on disk: {len(files)} (expected {EXPECTED_TOTAL})")

    old_index = [r for r in msu.load_jsonl(old_index_path()) if r["corpus"] == "vlog"]
    by_hash = {}
    for r in old_index:
        by_hash.setdefault(r["content_hash"], []).append(r)

    unchanged, replaced = {}, []  # new path rel -> old step path ; list of new files
    used_old = set()
    for f in files:
        rel = str(f.relative_to(VLOG_ROOT))
        hit = by_hash.get(sha256_file(f))
        if hit:
            old_rel = hit[0]["locators"][0]
            assert old_rel.startswith(OLD_PREFIX)
            unchanged[rel] = old_rel[len(OLD_PREFIX):]
            used_old.add(hit[0]["uid"])
        else:
            replaced.append((rel, f))

    gone = [r for r in old_index if r["uid"] not in used_old]
    excluded = [r for r in gone
                if msu.vlog_key(Path(r["locators"][0]).name) in msu.VLOG_EXCLUDED_KEYS]
    replaced_old = [r for r in gone if r not in excluded]

    cands = {r["relative_path"]: r for r in dedup.load_jsonl(CANDIDATES)}
    embs = {r["relative_path"]: r for r in dedup.load_jsonl(EMBEDDINGS)}
    flags = {r["relative_path"]: r for r in dedup.load_jsonl(FLAGS)}
    print(f"Old step rows: candidates {len(cands)}, embeddings {len(embs)}, flags {len(flags)}; "
          f"old vlog UIDs {len(old_index)}")

    miss = [o for o in unchanged.values() if o not in cands or o not in embs or o not in flags]
    print(f"\nUnchanged (hash matches an old UID): {len(unchanged)}  -> reuse text, embedding, flag")
    print(f"  reuse gaps (old row missing in a step file): {len(miss)}")
    print(f"Replaced by the longer Current version: {len(replaced)}  -> re-read, re-embed, re-flag")
    print(f"Old UIDs with no validated file: {len(gone)} = {len(excluded)} excluded "
          f"(lyrics only) + {len(replaced_old)} replaced originals")
    for r in excluded:
        print(f"  excluded: {r['locators'][0]}")
    for r in replaced_old:
        print(f"  replaced original: {r['locators'][0]}")
    for rel, _ in replaced:
        print(f"  new Current file : {rel}")
    total = len(unchanged) + len(replaced)
    ok = total == EXPECTED_TOTAL == len(files) and len(old_index) == len(unchanged) + len(gone)
    print(f"\nReconcile: {len(unchanged)} unchanged + {len(replaced)} replaced = {total}; "
          f"old {len(old_index)} = {len(unchanged)} kept + {len(excluded)} excluded + "
          f"{len(replaced_old)} replaced -> {'OK' if ok else 'MISMATCH'}")

    # New rows for the replaced files: text, embedding, flag.
    new_cands, new_embs, new_flags = {}, {}, {}
    a_rows = dedup.load_jsonl(dedup.ARCHIVE_EMBEDDINGS_PATH)
    a_keys = [r["key"] for r in a_rows]
    a = np.array([r["embedding"] for r in a_rows], dtype=np.float32)
    a /= np.where((n := np.linalg.norm(a, axis=1, keepdims=True)) == 0, 1.0, n)
    for rel, f in replaced:
        text = msu_decode(f)
        new_cands[rel] = {"relative_path": rel, "size_bytes": f.stat().st_size,
                          "word_count": len(text.split()), "text": text}
        vec = dedup.embed_batch([text[:dedup.MAX_CHARS]])[0]
        new_embs[rel] = {"relative_path": rel, "dim": len(vec), "embedding": vec}
        v = np.array(vec, dtype=np.float32)
        v /= np.linalg.norm(v) or 1.0
        sim = a @ v
        top = np.argsort(-sim)[:dedup.TOP_N_MATCHES]
        matches = [{"archive_key": a_keys[j], "similarity": round(float(sim[j]), 4)} for j in top]
        best = matches[0]["similarity"]
        new_flags[rel] = {"relative_path": rel, "best_match_similarity": best,
                          "likely_duplicate": best >= dedup.DEFAULT_THRESHOLD, "top_matches": matches}

    print("\nDedup flags for the replaced files (old -> new):")
    for rel, _ in replaced:
        nf = new_flags[rel]
        old_key = next((r["locators"][0][len(OLD_PREFIX):] for r in replaced_old
                        if msu.vlog_key(Path(r["locators"][0]).name) == msu.vlog_key(Path(rel).name)), None)
        of = flags.get(old_key)
        print(f"  {Path(rel).name}: old {of['best_match_similarity'] if of else 'n/a'}"
              f"{' FLAGGED' if of and of['likely_duplicate'] else ''} -> new {nf['best_match_similarity']}"
              f"{' FLAGGED' if nf['likely_duplicate'] else ''}  ({nf['top_matches'][0]['archive_key']})")

    rows_c = [{**cands[o], "relative_path": n} for n, o in unchanged.items()] + list(new_cands.values())
    rows_e = [{**embs[o], "relative_path": n} for n, o in unchanged.items()] + list(new_embs.values())
    rows_f = [{**flags[o], "relative_path": n} for n, o in unchanged.items()] + list(new_flags.values())
    rows_f.sort(key=lambda r: r["best_match_similarity"], reverse=True)
    n_flag = sum(1 for r in rows_f if r["likely_duplicate"])
    print(f"\nNew files would hold: candidates {len(rows_c)}, embeddings {len(rows_e)}, "
          f"flags {len(rows_f)} ({n_flag} likely_duplicate; the brief expects 18)")

    # Report only: names
    suffixed = [f for f in files if SUFFIX_RE.search(f.name)]
    no_p = [f for f in files if not f.name.startswith("P_")]
    unknown_day = [f for f in files if re.search(r"\.00 ", f.name)]
    print(f"\nFilename report (nothing renamed):")
    print(f"  {len(suffixed)} with a ' Clean' / ' Current' suffix "
          f"({Counter(SUFFIX_RE.search(f.name)[1] for f in suffixed)})")
    for f in suffixed:
        print(f"    {f.relative_to(VALIDATED)}")
    print(f"  {len(no_p)} lacking the 'P_' prefix "
          f"({sum(1 for f in no_p if SUFFIX_RE.search(f.name))} of them also suffixed; "
          f"{sum(1 for f in no_p if str(f.relative_to(VLOG_ROOT)) in {r for r, _ in replaced})} are the replaced Current files)")
    for f in no_p:
        print(f"    {f.relative_to(VALIDATED)}")
    print(f"  {len(unknown_day)} with unknown day '00': {[f.name for f in unknown_day]}")

    if not apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    if not ok or miss:
        raise SystemExit("Counts do not reconcile; refusing to write.")
    stamp = date.today().isoformat()
    for p, rows in ((CANDIDATES, rows_c), (EMBEDDINGS, rows_e), (FLAGS, rows_f)):
        shutil.copy2(p, p.with_name(f"{p.stem}.pre-validated-{stamp}{p.suffix}.bak"))
        with p.open("w", encoding="utf-8") as out:
            for r in rows:
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"Wrote {len(rows)} rows to {p.name} (backup kept)")


def msu_decode(f):
    raw = f.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    main(ap.parse_args().apply)

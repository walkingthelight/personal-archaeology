#!/usr/bin/env python3
"""
vlog_step0_inventory_extract.py

Vlog Transcripts excavation, Steps 0+0.5 combined: inventory the full
Vlog Transcripts corpus and extract plain text in one pass.

Why 0 and 0.5 merge here, unlike Writings: vlog transcripts arrived as a
single consistent format (plain .txt, one file per recording, named
YYYY.MM.DD HHMM.txt) already extracted from audio via local Whisper --
there's no format diversity to triage and no conversion step needed.
Splitting inventory from extraction the way Writings needed to would just
be two passes over the same trivial read.

Walks the ENTIRE Vlog Transcripts folder recursively -- not a single year
subfolder. This corrects the actual root cause found during the
2026-08-31 second-review audit: the 2026-07-10 session's "50 new 2026
vlog transcripts" pass only ever saw a `2026/` subfolder -- every path it
touched was under `.../vlog transcripts/2026/...`, and the session's own
words ("50 new 2026 vlog transcripts (clearly unprocessed)... let me
start with the 2026 transcripts") read as encountering the whole corpus
that existed at the time, not a deliberate scope decision. Today's real
corpus (729 files per the last count, evidently grown since to include
other years) needs a fresh, full walk.

Every .txt file is read directly (utf-8, falling back to latin-1 on a
decode failure, matching the same defensive pattern used for Writings'
.highland/.fountain handling). Anything that ISN'T .txt is flagged, not
assumed benign -- .DS_Store and similar system files are skipped
outright; any other unexpected extension goes to its own out-of-scope
file rather than being silently forced through as if it were a
transcript.

No duplicate pre-filtering happens here against the ~13-15 vlog-derived
cards already known to exist from the 2026-07-10 pass -- that's Step 1's
job, and it's designed to catch that overlap automatically via the live
archive's embeddings, per the "Step 1 is universal" design decision.
This script's only job is get everything into clean, extracted text.

Output:
  vlog_step0_candidates.jsonl        -- every .txt file, with extracted text
  vlog_step0_out_of_scope.jsonl      -- any non-.txt file found (for the record)
  vlog_step0_extraction_failed.jsonl -- any .txt producing empty/whitespace-
                                         only text after extraction (e.g. a
                                         corrupted or placeholder transcript)

Idempotent: skips any relative_path already present in candidates or
failures, safe to re-run.

Usage:
    python3 vlog_step0_inventory_extract.py --dry-run
    python3 vlog_step0_inventory_extract.py
    python3 vlog_step0_inventory_extract.py --limit 10 --dry-run   # smoke test

Project: Personal Archaeology — Writings/Vlog extraction
Status: blocked (waits on the 18 pending Vlog dedup flags)
Needs: stdlib only
"""

import argparse
import json
import os
from pathlib import Path

SOURCE_ROOT = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Raw Source Data/Vlog Transcripts"
)
BATCHING_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Archive Index"
)
CANDIDATES_PATH = BATCHING_DIR / "vlog_step0_candidates.jsonl"
OUT_OF_SCOPE_PATH = BATCHING_DIR / "vlog_step0_out_of_scope.jsonl"
FAILED_PATH = BATCHING_DIR / "vlog_step0_extraction_failed.jsonl"

SKIP_FILENAMES = {".DS_Store"}
EXPECTED_EXT = ".txt"

# .txt files that live in this corpus but are pipeline bookkeeping artifacts,
# not transcripts (hash lists / dedup logs from the _Proofread pass). Routed to
# out_of_scope, not candidates. Added 2026-08-31 after the full-folder walk
# turned up the _Proofread/ subtree.
ARTIFACT_FILENAMES = {
    "duplicate_files.txt",
    "duplicate_hashes.txt",
    "proofread_hashes.txt",
}


def load_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_existing_paths(*paths):
    done = set()
    for path in paths:
        for row in load_jsonl(path):
            done.add(row["relative_path"])
    return done


def extract_text(full_path: Path) -> str:
    raw = full_path.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def walk_source():
    """Returns (txt_files, out_of_scope_files), each a list of
    (relative_path, full_path, size_bytes)."""
    txt_files, out_of_scope = [], []
    for dirpath, dirnames, filenames in os.walk(SOURCE_ROOT):
        for filename in sorted(filenames):
            if filename in SKIP_FILENAMES:
                continue
            full_path = Path(dirpath) / filename
            rel_path = str(full_path.relative_to(SOURCE_ROOT))
            try:
                size = full_path.stat().st_size
            except OSError:
                size = None
            if filename in ARTIFACT_FILENAMES:
                out_of_scope.append((rel_path, full_path, size))
            elif full_path.suffix.lower() == EXPECTED_EXT:
                txt_files.append((rel_path, full_path, size))
            else:
                out_of_scope.append((rel_path, full_path, size))
    return txt_files, out_of_scope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=None,
        help="only process the first N not-yet-attempted files (smoke testing)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="report what would be attempted without extracting or writing output",
    )
    args = parser.parse_args()

    if not SOURCE_ROOT.exists():
        raise SystemExit(f"Source root not found: {SOURCE_ROOT}")

    txt_files, out_of_scope = walk_source()

    already_done = load_existing_paths(CANDIDATES_PATH, FAILED_PATH)
    todo = [f for f in txt_files if f[0] not in already_done]

    print(f"Walked: {SOURCE_ROOT}")
    print(f"Total .txt files found: {len(txt_files)} "
          f"({len(already_done)} already attempted, {len(todo)} remaining)")
    print(f"Non-.txt files (out of scope): {len(out_of_scope)}")
    if out_of_scope:
        print("  Sample:")
        for rel, _, _ in out_of_scope[:10]:
            print(f"    ! {rel}")

    if args.limit is not None:
        todo = todo[: args.limit]
        print(f"\n--limit applied: processing {len(todo)} this run.")

    if args.dry_run:
        print("\nDRY RUN -- would extract:")
        for rel, _, _ in todo[:20]:
            print(f"  + {rel}")
        if len(todo) > 20:
            print(f"  ... and {len(todo) - 20} more")
        print("\nNo output written.")
        return

    BATCHING_DIR.mkdir(parents=True, exist_ok=True)

    already_out_of_scope = {r["relative_path"] for r in load_jsonl(OUT_OF_SCOPE_PATH)}
    with OUT_OF_SCOPE_PATH.open("a", encoding="utf-8") as f:
        for rel, full_path, size in out_of_scope:
            if rel not in already_out_of_scope:
                f.write(json.dumps({"relative_path": rel, "size_bytes": size}, ensure_ascii=False) + "\n")

    extracted, failed = 0, 0
    with CANDIDATES_PATH.open("a", encoding="utf-8") as cand_out, \
         FAILED_PATH.open("a", encoding="utf-8") as fail_out:
        for i, (rel, full_path, size) in enumerate(todo, 1):
            try:
                text = extract_text(full_path)
                word_count = len(text.split())
                if word_count == 0:
                    raise RuntimeError("file read but produced no text (empty transcript)")
                cand_out.write(json.dumps({
                    "relative_path": rel,
                    "size_bytes": size,
                    "word_count": word_count,
                    "text": text,
                }, ensure_ascii=False) + "\n")
                extracted += 1
            except Exception as e:
                fail_out.write(json.dumps({
                    "relative_path": rel,
                    "error": str(e),
                }, ensure_ascii=False) + "\n")
                failed += 1
            print(f"  {i}/{len(todo)}  extracted={extracted}  failed={failed}", end="\r")

    print()
    print(f"\n{'=' * 70}")
    print(f"Extracted: {extracted}  ->  {CANDIDATES_PATH}")
    print(f"Failed:    {failed}  ->  {FAILED_PATH}")
    print(f"Out of scope (non-.txt): {len(out_of_scope)}  ->  {OUT_OF_SCOPE_PATH}")
    if failed:
        print(f"\n{failed} file(s) need a manual look before Step 1 -- see {FAILED_PATH.name}.")
    print("\nNext: vlog_step1_dedup_check.py, which embeds every successful")
    print("candidate and checks it against the live archive before anything gets drafted.")


if __name__ == "__main__":
    main()

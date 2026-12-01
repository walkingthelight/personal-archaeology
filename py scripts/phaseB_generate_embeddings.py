#!/usr/bin/env python3
"""
phaseB_generate_embeddings.py

Phase B, step 1: generate one embedding vector per live JTI catalog card,
via a local Ollama server running qwen3-embedding:4b (see Finalized
JTI_Batch_Drafting_Pipeline_Brief.md sec6b.4's 2026-08-29 addendum for the
model-selection rationale, and the Project Log's 2026-08-29 "Ollama +
qwen3-embedding:4b setup" entry for confirmation the server/model are
installed and working).

Reads every .md file under Catalog/Essays/ and Catalog/Fiction/ directly --
not from essay_drafts.json/fiction_worthy_summaries.json/dtc_drafts.json --
so this naturally covers the whole live archive regardless of which
pipeline (or none -- OhLife/GKeep/Mailbox/hand-written cards) a given card
came from, using each card's own file path as its stable join key (same
convention tags_index.json already uses: "Category/Subfolder/Filename.md").

Per card, embeds Title + Summary + Detailed Description -- deliberately
excluding Open Questions, since those are exploratory/unresolved material
rather than the descriptive content the sec6a.1 resonance rubric cares
about ("shared specific mechanism"), and can run to a third or more of a
card's total text. Falls back to the whole body (minus markdown header
markers) for older/nonstandard cards that don't have those exact headers --
this project's changelog documents known format drift (e.g. "## Questions"
instead of "## Open Questions" on a few pre-existing files).

Talks to Ollama's local /api/embed endpoint directly via urllib (stdlib) --
no new Python dependency beyond the already-installed numpy, which isn't
even needed here (only the second script, phaseB_find_candidates.py, does
the similarity math). Batches requests (default 8 cards/call) since Ollama
accepts a list under "input" -- cuts HTTP round-trips roughly 8x versus one
call per card without expecting any real compute speedup (the local model
still processes them one at a time; this only saves overhead).

Idempotent and resumable: the output is a JSONL file, one line per card,
appended to as each batch completes (not held in memory and written once
at the end), so an interrupted run loses at most one in-flight batch. On
every run, cards whose key already has a line in the output file are
skipped -- safe to re-run after an interruption, and safe to re-run
periodically as new cards get printed (Phase A / future ingestion).

Usage:
    python3 phaseB_generate_embeddings.py --dry-run
    python3 phaseB_generate_embeddings.py
    python3 phaseB_generate_embeddings.py --limit 20 --dry-run   # smoke test

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: Ollama (qwen3-embedding:4b)
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

IDEAS_ROOT = paths.CATALOG
OUTPUT_PATH = paths.EMBEDDINGS
OLLAMA_URL = "http://127.0.0.1:11434/api/embed"
MODEL = "qwen3-embedding:4b"
MAX_CHARS = 8000  # generous safety cap; typical cards run far under this
BATCH_SIZE_DEFAULT = 8

# Filenames that are known-junk placeholders, not real cards -- see the
# root-level ZZ_DUPLICATE_*.md files noted during the 2026-08-22 archive move.
SKIP_PREFIXES = ("ZZ_DUPLICATE_",)


def discover_cards():
    """Walk Catalog/Essays, Fiction, Odds and Ends and Conversation for real catalog cards.
    Returns a list of (key, path) -- key is the path relative to Catalog/,
    matching tags_index.json's join-key convention."""
    cards = []
    for top in ("Essays", "Fiction", "Odds and Ends", "Conversation"):
        top_dir = IDEAS_ROOT / top
        if not top_dir.exists():
            continue
        for path in sorted(top_dir.rglob("*.md")):
            if path.name.startswith(SKIP_PREFIXES):
                continue
            if "Card Type: Summary" in path.read_text(encoding="utf-8")[:600]:      # a Summary card is not an idea card
                continue
            key = str(path.relative_to(IDEAS_ROOT))
            cards.append((key, path))
    return cards


def extract_text(content: str) -> str:
    """Pull Title + Summary + Detailed Description out of a card's content.
    Falls back to the whole body (headers stripped) if those specific
    sections aren't found, so older/nonstandard cards still get embedded
    rather than skipped."""
    # Drop the leading "Category: ..." line, if present.
    body = re.sub(r"^Category:.*\n+", "", content, count=1)

    title_match = re.search(r"^#\s+(.+)$", body, re.M)
    title = title_match.group(1).strip() if title_match else ""

    summary_match = re.search(
        r"^##\s*Summary\s*\n(.*?)(?=\n##\s|\Z)", body, re.S | re.M
    )
    detail_match = re.search(
        r"^##\s*Detailed Description\s*\n(.*?)(?=\n##\s|\Z)", body, re.S | re.M
    )

    if summary_match or detail_match:
        parts = [title]
        if summary_match:
            parts.append(summary_match.group(1).strip())
        if detail_match:
            parts.append(detail_match.group(1).strip())
        text = "\n\n".join(p for p in parts if p)
    else:
        # Fallback: whole body, markdown header markers stripped.
        text = re.sub(r"^#{1,6}\s+", "", body, flags=re.M).strip()

    return text[:MAX_CHARS]


def load_existing_keys():
    if not OUTPUT_PATH.exists():
        return set()
    keys = set()
    with OUTPUT_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                keys.add(json.loads(line)["key"])
            except (json.JSONDecodeError, KeyError):
                continue
    return keys


def embed_batch(texts, retries=3):
    """Call Ollama's local /api/embed with a batch of texts. Returns a list
    of embedding vectors in the same order. Raises on repeated failure."""
    payload = json.dumps({"model": MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=payload, headers={"Content-Type": "application/json"}
    )
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            embeddings = data.get("embeddings")
            if not embeddings or len(embeddings) != len(texts):
                raise ValueError(
                    f"expected {len(texts)} embeddings, got "
                    f"{len(embeddings) if embeddings else 0}"
                )
            return embeddings
        except (urllib.error.URLError, ValueError, json.JSONDecodeError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(2 * attempt)
    raise RuntimeError(f"embed_batch failed after {retries} attempts: {last_err}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--batch-size", type=int, default=BATCH_SIZE_DEFAULT,
        help=f"cards per Ollama call (default {BATCH_SIZE_DEFAULT})",
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="only process the first N not-yet-embedded cards (for smoke testing)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="report what would be embedded without calling Ollama or writing output",
    )
    args = parser.parse_args()

    if not IDEAS_ROOT.exists():
        sys.exit(f"Ideas root not found: {IDEAS_ROOT}")

    all_cards = discover_cards()
    existing_keys = load_existing_keys()
    todo = [(k, p) for k, p in all_cards if k not in existing_keys]

    print(f"Discovered {len(all_cards)} live catalog cards under Catalog/Essays, Catalog/Fiction and Catalog/Odds and Ends.")
    print(f"Already embedded (skipping): {len(existing_keys & {k for k, _ in all_cards})}")
    print(f"Remaining to embed: {len(todo)}")

    if args.limit is not None:
        todo = todo[: args.limit]
        print(f"--limit applied: processing {len(todo)} cards this run.")

    if not todo:
        print("Nothing to do.")
        return

    if args.dry_run:
        print("\nDRY RUN -- would embed:")
        for k, _ in todo[:20]:
            print(f"  + {k}")
        if len(todo) > 20:
            print(f"  ... and {len(todo) - 20} more")
        return

    embedded, errors = 0, []
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()

    with OUTPUT_PATH.open("a", encoding="utf-8") as out:
        for i in range(0, len(todo), args.batch_size):
            batch = todo[i : i + args.batch_size]
            texts, metas = [], []
            for key, path in batch:
                try:
                    content = path.read_text(encoding="utf-8", errors="replace")
                except OSError as e:
                    errors.append(f"{key}: read error: {e}")
                    continue
                text = extract_text(content)
                if not text.strip():
                    errors.append(f"{key}: no extractable text, skipped")
                    continue
                texts.append(text)
                metas.append((key, path))

            if not texts:
                continue

            try:
                vectors = embed_batch(texts)
            except RuntimeError as e:
                for key, _ in metas:
                    errors.append(f"{key}: {e}")
                continue

            for (key, path), vector in zip(metas, vectors):
                # category/subfolder derived from the key itself, e.g.
                # "Essays/Self & Psychology/Foo.md"
                parts = key.split("/")
                category = parts[0] if parts else ""
                subfolder = parts[1] if len(parts) > 2 else ""
                record = {
                    "key": key,
                    "category": category,
                    "subfolder": subfolder,
                    "filename": path.name,
                    "dim": len(vector),
                    "embedding": vector,
                }
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                embedded += 1

            out.flush()
            elapsed = time.time() - start
            rate = embedded / elapsed if elapsed > 0 else 0
            print(
                f"  {embedded}/{len(todo)} embedded "
                f"({rate:.1f}/sec, {elapsed:.0f}s elapsed)",
                end="\r",
            )

    print()  # move past the \r progress line
    print(f"\n{'=' * 70}")
    print(f"Embedded: {embedded}")
    print(f"Errors: {len(errors)}")
    for e in errors[:20]:
        print(f"  ! {e}")
    if len(errors) > 20:
        print(f"  ... and {len(errors) - 20} more")
    print(f"\nOutput: {OUTPUT_PATH}")
    print("Re-run this script anytime new cards are printed -- already-embedded keys are skipped.")


if __name__ == "__main__":
    main()

#!/usr/bin/python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' treasuremap_dayone fetch` (pa/passes/treasuremap_dayone.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/treasuremap_dayone_fetch_results.py.
"""Stage 3 of the Day One treasure-map pipeline.

Polls the batch created by treasuremap_dayone_submit_batch.py until it ends,
parses the plain-text ===ENTRY:<uuid>=== output, and validates that every
requested entry actually produced a block (anti-truncation check). Simpler
than the LiveJournal version — one block expected per call, no POST/COMMENT
distinction, no context-only case.

Usage:
    ./treasuremap_dayone_fetch_results.py             # poll until done, then parse
    ./treasuremap_dayone_fetch_results.py --no-wait   # check status once, exit if not ended
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/treasure_map/dayone"
)
STATE_PATH = OUT_DIR / "dayone_batch_state.json"
MANIFEST_PATH = OUT_DIR / "dayone_manifest.json"
PARSED_PATH = OUT_DIR / "dayone_parsed.json"

KNOWN_LABELS = [
    "character-concept",
    "premise",
    "story-idea",
    "vignette",
    "essay-worthy",
    "poetry-lyrics",
]
LABEL_RE = {label: re.compile(re.escape(label), re.IGNORECASE) for label in KNOWN_LABELS}

# Strict: requires the literal "classification:" keyword. Preferred whenever
# present, because it's immune to a "false start" preamble the model
# sometimes writes before the real, properly-formatted block (e.g. a bare
# label guess, or a visible self-correction like "Wait, I need to follow
# format properly") — since search() finds "classification:" wherever it
# actually occurs, a leading false start with no such literal keyword is
# skipped over entirely rather than contaminating the capture.
STRICT_RE = re.compile(
    r"classification:\s*(.+?)\s*\n"
    r"(?:excerpt:\s*(.+?)\s*\n)?"
    r"rationale:\s*(.+?)\Z",
    re.DOTALL,
)
# Lenient fallback for the rarer case where "classification:" never appears
# at all (header AND keyword both dropped) — treats the first line as the
# label content.
LENIENT_RE = re.compile(
    r"(?:===ENTRY:[0-9A-Fa-f\-]+===\s*\n)?"
    r"(.+?)\s*\n"
    r"(?:excerpt:\s*(.+?)\s*\n)?"
    r"rationale:\s*(.+?)\Z",
    re.DOTALL,
)


def extract_labels(raw):
    """Given whatever noisy text sits where the label list should be, pull
    out known label strings by substring search rather than trusting comma/
    line structure — far more robust against the garbage patterns observed
    in practice (stray placeholder text, leaked reasoning, wrong-keyword
    annotations) than splitting on commas ever was."""
    if raw.strip().lower() == "none":
        return []
    found = [label for label in KNOWN_LABELS if LABEL_RE[label].search(raw)]
    if found:
        return found
    # Nothing recognized — fall back to a naive split so at least *something*
    # is recorded for manual inspection, rather than silently returning [].
    return [part.strip() for part in raw.split(",") if part.strip()]


def parse_response_text(text):
    """Every Day One call scores exactly one, already-known entry — unlike
    LiveJournal's bundled multi-block calls, there's no ambiguity about which
    entry a block belongs to, so the ===ENTRY:...=== header carries no real
    information and is frequently dropped by the model. Returns the single
    parsed block, or None if nothing matched at all."""
    text = text.strip()
    m = STRICT_RE.search(text)
    if not m:
        m = LENIENT_RE.search(text)
    if not m:
        return None
    classification_raw, excerpt_raw, rationale_raw = m.groups()
    excerpt = excerpt_raw.strip().strip('"') if excerpt_raw else None
    return {
        "classification": extract_labels(classification_raw),
        "excerpt": excerpt,
        "rationale": rationale_raw.strip(),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--poll-interval", type=int, default=60)
    ap.add_argument("--no-wait", action="store_true")
    args = ap.parse_args()

    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    client = anthropic.Anthropic()
    batch_id = state["batch_id"]

    while True:
        batch = client.messages.batches.retrieve(batch_id)
        print(f"status: {batch.processing_status} — {batch.request_counts}")
        if batch.processing_status == "ended":
            break
        if args.no_wait:
            print("not ended yet; exiting (--no-wait)")
            return
        time.sleep(args.poll_interval)

    parsed = {}
    errors = []
    for result in client.messages.batches.results(batch_id):
        custom_id = result.custom_id
        if result.result.type != "succeeded":
            errors.append({"custom_id": custom_id, "type": result.result.type})
            continue
        text = "".join(b.text for b in result.result.message.content if b.type == "text")
        parsed[custom_id] = parse_response_text(text)

    requested_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
    missing = [cid for cid in requested_ids if parsed.get(cid) is None and cid not in {e["custom_id"] for e in errors}]

    print(f"Succeeded calls: {len(parsed)}")
    print(f"Errored calls: {len(errors)}")
    print(f"Missing blocks: {len(missing)}")
    if missing:
        print("First few missing custom_ids:", missing[:5])

    out = {"parsed": parsed, "errors": errors, "missing": missing}
    PARSED_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {PARSED_PATH}")


if __name__ == "__main__":
    main()

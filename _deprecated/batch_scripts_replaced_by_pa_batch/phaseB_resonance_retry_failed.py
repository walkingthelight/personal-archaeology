#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — replaced by the shared batch runner: `python3 'py scripts/pa_batch.py' resonance_production retry` (pa/passes/resonance_production.py; runner in pa/batch/).
# Verified byte-identical to this script's output by the golden tests in tests/ (see CHANGELOG.md for the few deliberate differences). Moved from: py scripts/phaseB_resonance_retry_failed.py.
"""
phaseB_resonance_retry_failed.py

Retry pass for the production Resonance-by-API batch. The full 550-request
Batch run (phaseB_resonance_submit_batch.py) completed cleanly at the
platform level, but 57 of the largest units (1 hard max_tokens error + 56
flagged with real cards_considered mismatches beyond the benign 1-card
self-report slip) needed more budget than the original sizing formula gave
them -- confirmed directly: the one hard error's output_tokens (13,350)
exactly equalled its assigned max_tokens (13,350), proving it was cut off
mid-generation, not a coincidence. All 57 are the largest members of their
respective unit types (giant_subcluster_small_medium, tier2_secondary_
cluster, giant_residual_theme_batch, tag_motif_cluster) -- a systematic
under-sizing for big clusters, not random noise.

Same pattern as this project's established retry scripts (e.g.
treasuremap_retry_failed.py): re-sends each affected custom_id as an
individual real-time (non-batch) call with a much larger max_tokens,
streaming (required at this size to avoid HTTP timeouts), then merges
clean results back into resonance_parsed.json in place.

Usage:
    python3 phaseB_resonance_retry_failed.py --dry-run
    python3 phaseB_resonance_retry_failed.py
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).parent))
from phaseB_resonance_build_requests import build_request, SHAPE_A_TYPES, SHAPE_B_TYPES  # noqa: E402
from phaseB_resonance_fetch_results import parse_shape_a, parse_shape_b  # noqa: E402

JTI = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Archive Index"
)
CANDIDATES_PATH = JTI / "phaseB_candidates.jsonl"
MANIFEST_PATH = JTI / "resonance_manifest.json"
PARSED_PATH = JTI / "resonance_parsed.json"

RETRY_MAX_TOKENS = 64000
CALL_TIMEOUT_SECONDS = 600
MAX_WORKERS = 6


def load_units_by_id():
    units = {}
    with CANDIDATES_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                u = json.loads(line)
                units[u["unit_id"]] = u
    return units


def compute_retry_ids(parsed):
    retry_ids = set(e["custom_id"] for e in parsed["errors"])
    retry_ids |= set(parsed["flagged"].keys())
    return retry_ids


def call_direct(client, request):
    params = dict(request["params"])
    params["max_tokens"] = RETRY_MAX_TOKENS
    try:
        with client.with_options(timeout=CALL_TIMEOUT_SECONDS).messages.stream(**params) as stream:
            response = stream.get_final_message()
    except anthropic.APITimeoutError:
        raise RuntimeError(f"Call timed out after {CALL_TIMEOUT_SECONDS}s")

    if response.stop_reason == "max_tokens":
        raise RuntimeError(f"Still hit max_tokens even at {RETRY_MAX_TOKENS} "
                            f"(usage={response.usage}) -- needs manual review")

    text_blocks = [b.text for b in response.content if b.type == "text"]
    if not text_blocks:
        raise RuntimeError(f"No text block in response (stop_reason={response.stop_reason})")
    return "\n".join(text_blocks).strip(), response.usage


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="report what would be retried, call no API")
    args = parser.parse_args()

    for p in (CANDIDATES_PATH, MANIFEST_PATH, PARSED_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    t0 = time.time()

    units_by_id = load_units_by_id()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    parsed_data = json.loads(PARSED_PATH.read_text(encoding="utf-8"))

    retry_ids = compute_retry_ids(parsed_data)
    print(f"Retrying {len(retry_ids)} units (1 hard error + {len(retry_ids) - len(parsed_data['errors'])} flagged)")

    retry_units = [units_by_id[uid] for uid in sorted(retry_ids) if uid in units_by_id]
    missing = retry_ids - set(u["unit_id"] for u in retry_units)
    if missing:
        print(f"  WARNING: {len(missing)} retry id(s) not found in current candidates file: {missing}")

    by_type = {}
    for u in retry_units:
        by_type.setdefault(u["unit_type"], []).append(u["size"])
    for t, sizes in by_type.items():
        print(f"  {t}: {len(sizes)} units, sizes {min(sizes)}-{max(sizes)}")

    if args.dry_run:
        print(f"\n[dry-run] would call {len(retry_units)} units directly at max_tokens={RETRY_MAX_TOKENS}, "
              f"write no files")
        return

    client = anthropic.Anthropic()

    def run_job(unit):
        request = build_request(unit)
        text, usage = call_direct(client, request)
        return unit, text, usage

    results = {}
    errors = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(run_job, u): u for u in retry_units}
        completed = 0
        for future in as_completed(futures):
            unit = futures[future]
            completed += 1
            prefix = f"[{completed}/{len(retry_units)}] {unit['unit_id']} (size={unit['size']})"
            try:
                _, text, usage = future.result()
            except RuntimeError as e:
                print(f"{prefix}: ERROR -- {e}")
                errors.append({"custom_id": unit["unit_id"], "type": "retry_failed", "error": str(e)})
                continue

            if unit["unit_type"] in SHAPE_A_TYPES:
                links, completion, problems, notes = parse_shape_a(text, unit["size"])
                record = {"unit_type": unit["unit_type"], "links": links, "completion": completion, "notes": notes}
            else:
                record, problems = parse_shape_b(text)
                record["unit_type"] = unit["unit_type"]
                record["members"] = unit["members"]

            status = "CLEAN" if not problems else f"still flagged: {problems}"
            print(f"{prefix}: {status}  (in={usage.input_tokens} out={usage.output_tokens})")
            results[unit["unit_id"]] = {"record": record, "problems": problems}

    # ---- merge back into resonance_parsed.json -----------------------------
    resolved = 0
    still_flagged = 0
    still_errored = 0

    for uid, outcome in results.items():
        parsed_data["parsed"][uid] = outcome["record"]
        parsed_data["flagged"].pop(uid, None)
        parsed_data["errors"] = [e for e in parsed_data["errors"] if e["custom_id"] != uid]
        if outcome["problems"]:
            parsed_data["flagged"][uid] = {"problems": outcome["problems"], "raw_text": "(see retry)"}
            still_flagged += 1
        else:
            resolved += 1

    for e in errors:
        still_errored += 1
        parsed_data["errors"].append(e)

    runtime = time.time() - t0
    print(f"\n{'=' * 70}")
    print(f"Resolved clean: {resolved}")
    print(f"Still flagged after retry: {still_flagged}")
    print(f"Still errored after retry: {still_errored}")
    print(f"Runtime: {runtime:.1f}s")

    PARSED_PATH.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Updated {PARSED_PATH}")


if __name__ == "__main__":
    main()

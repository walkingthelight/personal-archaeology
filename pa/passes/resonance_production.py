"""Resonance-by-API production pass: each review unit (a cluster of cards, or one pre-identified pair) is
sent as one call, and the answer parsed by the unit's shape (see pa/passes/resonance.py for the rules):
Shape A — a list of found `===LINK===`s plus a completion count; Shape B — one confirm/reject verdict.

Two real truncation checks: (1) `stop_reason == "max_tokens"` is an error, not a parse; (2) for Shape A,
the completion block's `links_confirmed` must equal the actual number of ===LINK=== blocks. The model's
`cards_considered` self-count is NOT a truncation signal (proven: it miscounts on big clusters even at
64,000 max_tokens) and only produces an informational note.

Request-building (the prompt) stays in py scripts/phaseB_resonance_build_requests.py, which `retry`
also uses to rebuild each unit's request from the candidates file.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec
from pa.passes.resonance import SHAPE_A_TYPES, SHAPE_B_TYPES, parse_shape_a, parse_shape_b

SPEC = PassSpec(name="resonance", data_dir=paths.ARCHIVE_INDEX, poll_interval=60)

CANDIDATES_PATH = paths.ARCHIVE_INDEX / "phaseB_candidates.jsonl"
RETRY_MAX_TOKENS = 64000
CALL_TIMEOUT_SECONDS = 600
MAX_WORKERS = 6


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("parsed", {})
        acc.setdefault("flagged", {})
        acc.setdefault("errors", [])
        unit_info = manifest.get(custom_id)
        if unit_info is None:
            acc["errors"].append({"custom_id": custom_id, "type": "not_in_manifest"})
            return
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "type": result_type})
            return
        if message.stop_reason == "max_tokens":
            acc["errors"].append({"custom_id": custom_id, "type": "max_tokens_truncated",
                                  "usage": {"input_tokens": message.usage.input_tokens,
                                            "output_tokens": message.usage.output_tokens}})
            return

        text = runner.message_text(message)
        unit_type = unit_info["unit_type"]
        if unit_type in SHAPE_A_TYPES:
            links, completion, problems, notes = parse_shape_a(text, unit_info["size"])
            record = {"unit_type": unit_type, "links": links, "completion": completion, "notes": notes}
        elif unit_type in SHAPE_B_TYPES:
            record, problems = parse_shape_b(text)
            record["unit_type"] = unit_type
            record["members"] = unit_info["members"]
        else:
            acc["errors"].append({"custom_id": custom_id, "type": f"unknown_unit_type:{unit_type}"})
            return

        acc["parsed"][custom_id] = record
        if problems:
            acc["flagged"][custom_id] = {"problems": problems, "raw_text": text}

    def finish(acc, manifest, state, out):
        parsed, flagged, errors = acc.get("parsed", {}), acc.get("flagged", {}), acc.get("errors", [])
        requested_ids = runner.requested_ids(manifest, state)
        responded_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
        missing = sorted(requested_ids - responded_ids)

        out(f"\nSucceeded + parsed: {len(parsed)}")
        out(f"Parsed but flagged with problems: {len(flagged)}")
        out(f"Errored/truncated calls: {len(errors)}")
        out(f"Missing entirely (no response at all): {len(missing)}")
        if missing:
            out(f"First few missing: {missing[:10]}")
        if errors:
            out("First few errors:")
            for e in errors[:5]:
                out(f"  {e}")
        if flagged:
            out("First few flagged:")
            for cid, info in list(flagged.items())[:5]:
                out(f"  {cid}: {info['problems']}")

        total_links_confirmed = sum(len(r["links"]) for r in parsed.values() if r.get("unit_type") in SHAPE_A_TYPES)
        total_shape_b_confirms = sum(1 for r in parsed.values() if r.get("verdict") == "confirm")
        zero_link_units = sum(1 for r in parsed.values() if r.get("unit_type") in SHAPE_A_TYPES and len(r["links"]) == 0)
        shape_a_unit_count = sum(1 for r in parsed.values() if r.get("unit_type") in SHAPE_A_TYPES)

        out(f"\nShape A links confirmed (raw, across {shape_a_unit_count} parsed units): {total_links_confirmed}")
        out(f"Shape A units with zero confirmed links: {zero_link_units} / {shape_a_unit_count}")
        out(f"Shape B pairs confirmed: {total_shape_b_confirms}")

        result = {
            "parsed": parsed,
            "flagged": flagged,
            "errors": errors,
            "missing": missing,
            "summary": {
                "total_links_confirmed_shape_a": total_links_confirmed,
                "shape_b_confirms": total_shape_b_confirms,
                "shape_a_zero_link_units": zero_link_units,
                "shape_a_unit_count": shape_a_unit_count,
            },
        }
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"\nWrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)


def _load_units_by_id(candidates_path):
    units = {}
    with candidates_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                u = json.loads(line)
                units[u["unit_id"]] = u
    return units


def _call_direct(client, request):
    import anthropic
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


def retry(spec=SPEC, custom_ids=None, client=None, out=print, dry_run=False, max_workers=MAX_WORKERS,
          build_request=None, candidates_path=CANDIDATES_PATH):
    """Re-run every errored or flagged unit directly (streaming, 64,000 max_tokens) with the unit's request
    rebuilt from the candidates file, and merge the results into the parsed file. SPENDS API CREDITS
    (unless dry_run). `custom_ids` is accepted for CLI symmetry; the targets are read from the file."""
    if build_request is None:
        sys.path.insert(0, str(paths.REPO_ROOT / "py scripts"))
        from phaseB_resonance_build_requests import build_request  # the prompt stays in its own script

    for p in (candidates_path, spec.manifest_path, spec.parsed_path):
        if not p.exists():
            hint = ""
            if p == candidates_path:
                hint = (" (this is the review-UNIT file; the original was overwritten 2026-09-22 and cannot be rebuilt"
                        " mechanically. Pass the unit file explicitly, e.g. Archive Index/phaseB_new_review_units_*.json."
                        " phaseB_find_candidates.py writes PAIRS, not units)")
            raise SystemExit(f"Required input not found: {p}{hint}")

    t0 = time.time()
    units_by_id = _load_units_by_id(candidates_path)
    parsed_data = json.loads(spec.parsed_path.read_text(encoding="utf-8"))

    retry_ids = set(e["custom_id"] for e in parsed_data["errors"])
    retry_ids |= set(parsed_data["flagged"].keys())
    out(f"Retrying {len(retry_ids)} units (1 hard error + {len(retry_ids) - len(parsed_data['errors'])} flagged)")

    retry_units = [units_by_id[uid] for uid in sorted(retry_ids) if uid in units_by_id]
    missing = retry_ids - set(u["unit_id"] for u in retry_units)
    if missing:
        out(f"  WARNING: {len(missing)} retry id(s) not found in current candidates file: {missing}")

    by_type = {}
    for u in retry_units:
        by_type.setdefault(u["unit_type"], []).append(u["size"])
    for t, sizes in by_type.items():
        out(f"  {t}: {len(sizes)} units, sizes {min(sizes)}-{max(sizes)}")

    if dry_run:
        out(f"\n[dry-run] would call {len(retry_units)} units directly at max_tokens={RETRY_MAX_TOKENS}, "
            f"write no files")
        return None

    client = runner._client(client)

    def run_job(unit):
        request = build_request(unit)
        text, usage = _call_direct(client, request)
        return unit, text, usage

    results = {}
    errors = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(run_job, u): u for u in retry_units}
        completed = 0
        for future in as_completed(futures):
            unit = futures[future]
            completed += 1
            prefix = f"[{completed}/{len(retry_units)}] {unit['unit_id']} (size={unit['size']})"
            try:
                _, text, usage = future.result()
            except RuntimeError as e:
                out(f"{prefix}: ERROR -- {e}")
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
            out(f"{prefix}: {status}  (in={usage.input_tokens} out={usage.output_tokens})")
            results[unit["unit_id"]] = {"record": record, "problems": problems}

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
    out(f"\n{'=' * 70}")
    out(f"Resolved clean: {resolved}")
    out(f"Still flagged after retry: {still_flagged}")
    out(f"Still errored after retry: {still_errored}")
    out(f"Runtime: {runtime:.1f}s")

    spec.parsed_path.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    out(f"Updated {spec.parsed_path}")
    return parsed_data

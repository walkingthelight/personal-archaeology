"""LiveJournal treasure-map triage (Making Treasure Maps, seven-label taxonomy): one call covers a
post and/or its comments, answered as `===POST:<id>===` / `===COMMENT:<id>===` blocks, each with a
classification, an optional excerpt, and a rationale.

Because one response holds several blocks, the pass's anti-truncation check is per *block*: every
block the manifest expects for a custom_id must be present. Retry re-sends only what is missing,
with max_tokens recomputed to budget thinking tokens too (the original bug: the formula only
budgeted visible output, confirmed as the root cause for 6 of 10 failures in the first run).

Request-building (the prompt) stays in py scripts/treasuremap_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json
import re

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec

BLOCK_RE = re.compile(
    r"===(POST|COMMENT):(\d+)===\s*\n"
    r"classification:\s*(.+?)\s*\n"
    r"(?:excerpt:\s*(.+?)\s*\n)?"
    r"rationale:\s*(.+?)(?=\n===|\Z)",
    re.DOTALL,
)


def parse_response_text(text):
    """Returns {(kind, id): {classification, excerpt, rationale}} for one response."""
    out = {}
    for m in BLOCK_RE.finditer(text):
        kind, block_id, classification_raw, excerpt_raw, rationale_raw = m.groups()
        classification_raw = classification_raw.strip()
        if classification_raw.lower() == "none":
            labels = []
        else:
            labels = [label.strip() for label in classification_raw.split(",") if label.strip()]
        excerpt = excerpt_raw.strip().strip('"') if excerpt_raw else None
        out[(kind, int(block_id))] = {
            "classification": labels,
            "excerpt": excerpt,
            "rationale": rationale_raw.strip(),
        }
    return out


def expected_blocks(entry):
    expected = []
    if not entry["post_context_only"]:
        expected.append(("POST", entry["post_id"]))
    for c in entry["comments"]:
        expected.append(("COMMENT", c["comment_id"]))
    return expected


def recompute_max_tokens(entry):
    num_units = (0 if entry["post_context_only"] else 1) + len(entry["comments"])
    return min(16000, max(2048, 1000 * num_units + 2000))


SPEC = PassSpec(
    name="treasuremap",
    data_dir=paths.EXCAVATION_TOOLS / "treasure_map",
)


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("parsed", {})
        acc.setdefault("errors", [])
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "type": result_type})
            return
        acc["parsed"][custom_id] = parse_response_text(runner.message_text(message))

    def finish(acc, manifest, state, out):
        parsed = acc.get("parsed", {})
        errors = acc.get("errors", [])
        # Anti-truncation check: every block expected for a custom_id that was actually part of
        # THIS batch must be present. Restricted to requested ids (not the whole manifest) so a
        # --sample batch isn't charged for the rest of the corpus.
        requested_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
        missing = []
        for custom_id in sorted(requested_ids):   # sorted: the original iterated a set, so its order varied run to run
            blocks = parsed.get(custom_id)
            if blocks is None:
                continue  # errored call — already in `errors`, not a parsing gap
            for key in expected_blocks(manifest[custom_id]):
                if key not in blocks:
                    missing.append({"custom_id": custom_id, "missing_block": f"{key[0]}:{key[1]}"})

        out(f"Succeeded calls: {len(parsed)}")
        out(f"Errored calls: {len(errors)}")
        out(f"Missing blocks: {len(missing)}")
        if missing:
            out(f"First few missing: {missing[:5]}")

        result = {
            "parsed": {
                custom_id: {f"{kind}:{i}": v for (kind, i), v in blocks.items()}
                for custom_id, blocks in parsed.items()
            },
            "errors": errors,
            "missing": missing,
        }
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"Wrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)


def retry(spec=SPEC, custom_ids=None, client=None, out=print):
    """Re-send custom_ids with missing blocks (default: every one in the file's "missing") as
    real-time calls, merge the recovered blocks, and recompute "missing" from scratch. SPENDS API
    CREDITS."""
    requests = {r["custom_id"]: r for r in json.loads(spec.requests_path.read_text(encoding="utf-8"))}
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8"))
    parsed_data = json.loads(spec.parsed_path.read_text(encoding="utf-8"))

    targets = set(custom_ids) if custom_ids else {m["custom_id"] for m in parsed_data["missing"]}
    out(f"Retrying {len(targets)} custom_id(s): {sorted(targets)}")

    client = runner._client(client)
    for custom_id in sorted(targets):
        entry = manifest[custom_id]
        params = dict(requests[custom_id]["params"])
        params["max_tokens"] = recompute_max_tokens(entry)

        response = client.messages.create(**params)
        blocks = parse_response_text(runner.message_text(response))

        exp = expected_blocks(entry)
        missing_here = [k for k in exp if k not in blocks]

        out(f"  {custom_id}: stop_reason={response.stop_reason} "
            f"output_tokens={response.usage.output_tokens} max_tokens={params['max_tokens']} "
            f"blocks_found={len(blocks)}/{len(exp)} still_missing={missing_here}")

        if not missing_here:
            existing = parsed_data["parsed"].setdefault(custom_id, {})
            for (kind, i), v in blocks.items():
                existing[f"{kind}:{i}"] = v

    new_missing = []
    for custom_id, entry in manifest.items():
        blocks = parsed_data["parsed"].get(custom_id, {})
        for kind, block_id in expected_blocks(entry):
            key = f"{kind}:{block_id}"
            if key not in blocks:
                new_missing.append({"custom_id": custom_id, "missing_block": key})
    parsed_data["missing"] = new_missing

    spec.parsed_path.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    out(f"\nRemaining missing blocks after retry: {len(new_missing)}")
    if new_missing:
        out(new_missing)
    out(f"Wrote {spec.parsed_path}")
    return parsed_data

"""Submit, poll and collect a Claude Batch API pass described by a PassSpec.

Replaces the per-pass `*_submit_batch.py` / `*_fetch_results.py` copies. Behaviour of the
fetch side matches the originals exactly (verified by tests/test_essay_scoring_equivalence.py).

submit() spends real API credits, so it is a dry run unless apply=True.
Functions take an optional `client` so tests can pass a fake; by default they build
`anthropic.Anthropic()` (key from ANTHROPIC_API_KEY).

Status: active
"""
import json
import time


def _client(client):
    if client is not None:
        return client
    import anthropic
    return anthropic.Anthropic()


def submit(spec, sample=None, apply=False, client=None, out=print):
    """Submit spec's requests as one batch. Dry run (no API call) unless apply=True."""
    requests = json.loads(spec.requests_path.read_text(encoding="utf-8"))
    if sample:
        requests = requests[:sample]
    if not apply:
        out(f"DRY RUN: would submit {len(requests)} request(s) from {spec.requests_path.name} "
            f"(sample={sample}). This spends real API credits; re-run with --apply.")
        return None

    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    batch_requests = [
        Request(custom_id=r["custom_id"], params=MessageCreateParamsNonStreaming(**r["params"]))
        for r in requests
    ]
    batch = _client(client).messages.batches.create(requests=batch_requests)
    out(f"Batch created: {batch.id}")
    out(f"Status: {batch.processing_status}")
    out(f"Request count: {len(batch_requests)}")
    state = {"batch_id": batch.id, "request_count": len(batch_requests), "sample": sample}
    spec.state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    out(f"Wrote {spec.state_path}")
    return state


def collect(spec, results, requested_ids, context=None):
    """Turn raw batch results into the standard {parsed, flagged, errors, missing} dict.

    `results` yields (custom_id, result_type, text); text is ignored unless result_type is
    "succeeded". `context` is whatever spec.load_context() returned, handed to spec.postcheck.
    Pure function — no I/O — so it can be tested without the API.
    """
    parsed, flagged, errors = {}, {}, []
    for custom_id, result_type, text in results:
        if result_type != "succeeded":
            errors.append({"custom_id": custom_id, "type": result_type})
            continue
        record, problems = spec.parse(text)
        if record is None:
            errors.append({"custom_id": custom_id, "type": "parse_failed",
                           "problems": problems, "raw_text": text})
            continue
        if spec.postcheck is not None:
            problems = list(problems) + spec.postcheck(custom_id, record, context)
        parsed[custom_id] = record
        if problems:
            flagged[custom_id] = problems
    responded = set(parsed) | {e["custom_id"] for e in errors}
    missing = sorted(set(requested_ids) - responded)
    return {"parsed": parsed, "flagged": flagged, "errors": errors, "missing": missing}


def _iter_results(client, batch_id):
    for result in client.messages.batches.results(batch_id):
        text = ""
        if result.result.type == "succeeded":
            text = "".join(b.text for b in result.result.message.content if b.type == "text")
        yield result.custom_id, result.result.type, text


def fetch(spec, poll_interval=60, no_wait=False, client=None, out=print, sleep=time.sleep):
    """Poll until the batch ends, then parse and write spec.parsed_path. Returns the result dict
    (None if --no-wait and the batch has not ended)."""
    state = json.loads(spec.state_path.read_text(encoding="utf-8"))
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8"))
    context = spec.load_context() if spec.load_context else None
    client = _client(client)
    batch_id = state["batch_id"]

    while True:
        batch = client.messages.batches.retrieve(batch_id)
        out(f"status: {batch.processing_status} — {batch.request_counts}")
        if batch.processing_status == "ended":
            break
        if no_wait:
            out("not ended yet; exiting (--no-wait)")
            return None
        sleep(poll_interval)

    requested_ids = set(manifest.keys())
    if state.get("sample"):
        # a sample run only submitted the first N custom_ids from the manifest
        requested_ids = set(list(manifest.keys())[: state["sample"]])

    result = collect(spec, _iter_results(client, batch_id), requested_ids, context)

    out(f"Succeeded + parsed: {len(result['parsed'])}")
    out(f"Parsed but flagged with problems: {len(result['flagged'])}")
    out(f"Errored/parse-failed calls: {len(result['errors'])}")
    out(f"Missing entirely (no response at all): {len(result['missing'])}")
    if result["missing"]:
        out(f"First few missing: {result['missing'][:10]}")
    if result["flagged"]:
        first = list(result["flagged"].items())[:5]
        if spec.flagged_style == "lines":
            out("First few flagged:")
            for cid, probs in first:
                out(f"  {cid}: {probs}")
        else:
            out(f"First few flagged: {first}")

    spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    out(f"Wrote {spec.parsed_path}")
    return result

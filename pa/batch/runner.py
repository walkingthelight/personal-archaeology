"""Submit, poll, collect and retry a Claude Batch API pass described by a PassSpec.

Replaces the per-pass `*_submit_batch.py` / `*_fetch_results.py` / `*_retry_failed.py`
copies. Behaviour matches the originals exactly (verified by the golden tests in tests/).

Two layers:
  * small primitives any pass can compose — wait_for_batch, requested_ids, iter_results
    (passes with unusual needs, e.g. a truncation check, write their own short fetch from these);
  * spec-driven submit(), fetch(), retry() for the common "one response → one parsed record" shape.

submit() and retry() spend real API credits: submit() is a dry run unless apply=True.
Functions take an optional `client` so tests can pass a fake; by default they build
`anthropic.Anthropic()` (key from ANTHROPIC_API_KEY).

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""
import json
import time


def _client(client):
    if client is not None:
        return client
    import anthropic
    return anthropic.Anthropic()


# ---------------------------------------------------------------- primitives

def wait_for_batch(client, batch_id, poll_interval=60, no_wait=False, out=print, sleep=time.sleep, sep="—"):
    """Poll until the batch has ended. Returns True when ended, False if no_wait and it has not."""
    while True:
        batch = client.messages.batches.retrieve(batch_id)
        out(f"status: {batch.processing_status} {sep} {batch.request_counts}")
        if batch.processing_status == "ended":
            return True
        if no_wait:
            out("not ended yet; exiting (--no-wait)")
            return False
        sleep(poll_interval)


def requested_ids(manifest, state):
    """Custom ids this batch was asked for. A sample run only submitted the first N."""
    ids = set(manifest.keys())
    if state.get("sample"):
        ids = set(list(manifest.keys())[: state["sample"]])
    return ids


def iter_results(client, batch_id):
    """Yield (custom_id, result_type, message) — message is None unless type is "succeeded"."""
    for result in client.messages.batches.results(batch_id):
        message = result.result.message if result.result.type == "succeeded" else None
        yield result.custom_id, result.result.type, message


def message_text(message):
    return "".join(b.text for b in message.content if b.type == "text")


def _iter_text_results(client, batch_id):
    for custom_id, result_type, message in iter_results(client, batch_id):
        yield custom_id, result_type, (message_text(message) if message is not None else "")


def _parse(spec, text, meta):
    return spec.parse(text, meta) if spec.parse_needs_meta else spec.parse(text)


# ---------------------------------------------------------------- submit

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


# ---------------------------------------------------------------- fetch

def collect(spec, results, requested, context=None, manifest=None):
    """Turn raw batch results into the standard {parsed, flagged, errors, missing} dict.

    `results` yields (custom_id, result_type, text); text is ignored unless result_type is
    "succeeded". `context` is whatever spec.load_context() returned, handed to spec.postcheck;
    `manifest` supplies per-request metadata when spec.parse_needs_meta. Pure function — no
    I/O — so it can be tested without the API.
    """
    parsed, flagged, errors = {}, {}, []
    for custom_id, result_type, text in results:
        if result_type != "succeeded":
            errors.append({"custom_id": custom_id, "type": result_type})
            continue
        meta = None
        if spec.parse_needs_meta:
            meta = (manifest or {}).get(custom_id)
            if meta is None:
                errors.append({"custom_id": custom_id, "type": "not_in_manifest"})
                continue
        record, problems = _parse(spec, text, meta)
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
    missing = sorted(set(requested) - responded)
    return {"parsed": parsed, "flagged": flagged, "errors": errors, "missing": missing}


def fetch(spec, poll_interval=60, no_wait=False, client=None, out=print, sleep=time.sleep):
    """Poll until the batch ends, then parse and write spec.parsed_path. Returns the result dict
    (None if --no-wait and the batch has not ended)."""
    state = json.loads(spec.state_path.read_text(encoding="utf-8"))
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8"))
    context = spec.load_context() if spec.load_context else None
    client = _client(client)
    batch_id = state["batch_id"]

    if not wait_for_batch(client, batch_id, poll_interval, no_wait, out, sleep, spec.status_sep):
        return None

    result = collect(spec, _iter_text_results(client, batch_id), requested_ids(manifest, state),
                     context, manifest)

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


def fetch_custom(spec, handle, finish, poll_interval=None, no_wait=False, client=None, out=print,
                 sleep=time.sleep):
    """The fetch skeleton for passes that don't fit fetch()'s one-response-one-record shape.

    Loads state and manifest, waits for the batch, then calls
        handle(acc, custom_id, result_type, message, manifest)   once per result (message is
                                                                  None unless "succeeded")
    with a shared mutable `acc` dict, and finally
        finish(acc, manifest, state, out)
    which does the pass's own tallying, printing and writing. Returns finish()'s value, or None
    if --no-wait and the batch has not ended. The pass keeps its unique logic; the runner owns
    only the plumbing.
    """
    state = json.loads(spec.state_path.read_text(encoding="utf-8"))
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8"))
    client = _client(client)
    batch_id = state["batch_id"]
    if not wait_for_batch(client, batch_id, spec.poll_interval if poll_interval is None else poll_interval,
                          no_wait, out, sleep, spec.status_sep):
        return None
    acc = {}
    for custom_id, result_type, message in iter_results(client, batch_id):
        handle(acc, custom_id, result_type, message, manifest)
    return finish(acc, manifest, state, out)


# ---------------------------------------------------------------- retry

def retry(spec, custom_ids=None, max_tokens=None, client=None, out=print):
    """Re-send failed requests one at a time (real-time, not batch) and merge the results into
    spec.parsed_path. SPENDS API CREDITS.

    Targets: `custom_ids` if given, else everything currently in the file's "errors". Each request
    is re-sent with its stored params and a larger token budget (`max_tokens`, else
    spec.retry_max_tokens, else the request's own), re-parsed with the pass's parser, and merged:
    a recovered record replaces any earlier one AND its new problems (or lack of them)
    overwrite the stale "flagged" entry — a retried record that keeps its pre-retry flag feeds
    wrong problems downstream (a bug the original retry scripts had to be fixed for after the
    fact). Anything still failing stays in "errors" with its raw text.
    """
    requests = {r["custom_id"]: r for r in json.loads(spec.requests_path.read_text(encoding="utf-8"))}
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8")) if spec.parse_needs_meta else {}
    parsed_data = json.loads(spec.parsed_path.read_text(encoding="utf-8"))
    context = spec.load_context() if (spec.load_context and spec.postcheck) else None

    targets = set(custom_ids) if custom_ids else {e["custom_id"] for e in parsed_data["errors"]}
    out(f"Retrying {len(targets)} custom_id(s): {sorted(targets)}")

    client = _client(client)
    still_failing = []
    for custom_id in sorted(targets):
        params = dict(requests[custom_id]["params"])
        budget = max_tokens or spec.retry_max_tokens
        if budget:
            params["max_tokens"] = budget

        response = client.messages.create(**params)
        text = message_text(response)
        record, problems = _parse(spec, text, manifest.get(custom_id))

        out(f"  {custom_id}: stop_reason={response.stop_reason} "
            f"output_tokens={response.usage.output_tokens} record={'ok' if record else 'FAILED'} "
            f"problems={problems}")

        if record is not None:
            if spec.postcheck is not None:
                problems = list(problems) + spec.postcheck(custom_id, record, context)
            parsed_data["parsed"][custom_id] = record
            if problems:
                parsed_data.setdefault("flagged", {})[custom_id] = problems
            else:
                parsed_data.get("flagged", {}).pop(custom_id, None)
        else:
            still_failing.append({"custom_id": custom_id, "type": "parse_failed",
                                  "problems": problems, "raw_text": text})

    resolved = targets - {e["custom_id"] for e in still_failing}
    # Every retried id's old entry is replaced: resolved ones disappear, still-failing ones are
    # replaced by the fresh failure. (The original retry scripts removed only *resolved* ids, so
    # a request that failed again was left in "errors" twice — old entry plus new one.)
    parsed_data["errors"] = [e for e in parsed_data["errors"] if e["custom_id"] not in targets] + still_failing

    spec.parsed_path.write_text(json.dumps(parsed_data, ensure_ascii=False, indent=2), encoding="utf-8")
    out(f"\nResolved: {len(resolved)}. Still failing: {len(still_failing)}.")
    if still_failing:
        out([e["custom_id"] for e in still_failing])
    out(f"Wrote {spec.parsed_path}")
    return parsed_data

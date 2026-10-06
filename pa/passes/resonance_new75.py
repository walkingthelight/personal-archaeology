"""Resonance for the 75 new orphan-essay cards (prepared 2026-10-04, NOT YET RUN): one call per
candidate pair, Shape B (the validated pair-review prompt), 334 calls.

Shape B has no `cards_considered` field, so the count-mismatch rule that split the small/medium
rerun does not apply here. The parser is `parse_shape_b_links` (small/medium rerun): a response
with no parseable `verdict` is NOT defaulted to a reject; it goes to the result's `retry` list
together with a confirm that lacks `shared_mechanism` and any truncated response. Retried
calls (`pa_batch.py resonance_new75 retry`) go through the runner's real-time retry.

Request-building (the prompt file, the card text) stays in
py scripts/resonance_shapeb_build_requests.py; nothing is submitted until Carlos says go, after
reading the prompt text and the sample payloads.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec
from pa.passes.resonance import parse_shape_b, parse_shape_b_links

SPEC = PassSpec(name="resonance_new75", data_dir=paths.ARCHIVE_INDEX, poll_interval=60,
                parse=lambda text: parse_shape_b(text))


def parse_pair(text, unit_info, truncated=False, output_tokens=None):
    """-> (links, problems). `problems` non-empty means the call goes to the retry list."""
    links, _completion, problems = parse_shape_b_links(text, unit_info)
    if truncated:
        problems = [f"stop_reason=max_tokens -- output_tokens={output_tokens}/{unit_info.get('max_tokens')}"] + problems
    return links, problems


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("parsed", {})
        acc.setdefault("errors", [])
        info = manifest.get(custom_id)
        if info is None:
            acc["errors"].append({"custom_id": custom_id, "type": "not_in_manifest"})
            return
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "type": result_type})
            return
        text = runner.message_text(message)
        links, problems = parse_pair(text, info, truncated=message.stop_reason == "max_tokens",
                                     output_tokens=message.usage.output_tokens)
        acc["parsed"][custom_id] = {
            "members": info["members"], "card_uids": info.get("card_uids"), "similarity": info.get("similarity"),
            "confirmed": bool(links), "links": links, "problems": problems, "stop_reason": message.stop_reason,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens},
        }

    def finish(acc, manifest, state, out):
        parsed, errors = acc.get("parsed", {}), acc.get("errors", [])
        retry = sorted(c for c, r in parsed.items() if r["problems"])
        retry += sorted(e["custom_id"] for e in errors if e["type"] != "not_in_manifest" and e["custom_id"] not in retry)
        confirmed = sum(1 for r in parsed.values() if r["confirmed"] and not r["problems"])
        out(f"\nSucceeded + parsed: {len(parsed)} / {len(manifest)}")
        out(f"Errored calls: {len(errors)}")
        out(f"Confirmed pairs (clean): {confirmed}   Rejected: {sum(1 for r in parsed.values() if not r['confirmed'] and not r['problems'])}")
        out(f"Retry list (no parseable verdict / confirm without mechanism / truncated / errored): {len(retry)}")
        for c in retry:
            out(f"  {c}")
        result = {"parsed": parsed, "errors": errors, "retry": retry}
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"\nWrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)

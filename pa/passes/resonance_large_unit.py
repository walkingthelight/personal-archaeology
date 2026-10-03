"""Resonance large-unit rerun (28 units of 50+ cards, Opus): each unit is sent as a list of candidate PAIRS
and answered as numbered `===VERDICT:n===` blocks (Shape C), so a 69-card cluster is reviewed pair by pair
instead of as one sprawling cluster. A `max_tokens` stop is recorded as a problem on the unit (and kept),
not dropped.

`parse_shape_c` (production) and `parse_shape_c_counted` (the scaffold TEST, which also cross-checks the
model's own counts) are both in pa/passes/resonance.py; this module holds the two runs' fetch flows.

Request-building (the prompt) stays in py scripts/phaseB_large_unit_production_build_requests.py and
..._scaffold_test_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec
from pa.passes.resonance import parse_shape_c, parse_shape_c_counted

SPEC = PassSpec(name="large_unit_production", data_dir=paths.ARCHIVE_INDEX, poll_interval=90, status_sep="--")
SCAFFOLD_SPEC = PassSpec(name="large_unit_scaffold_test", data_dir=paths.ARCHIVE_INDEX, poll_interval=60, status_sep="--")


def _handle_factory(parse):
    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("parsed", {})
        acc.setdefault("errors", [])
        unit_info = manifest.get(custom_id)
        if unit_info is None:
            acc["errors"].append({"custom_id": custom_id, "type": "not_in_manifest"})
            return
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "type": result_type})
            return

        truncated = message.stop_reason == "max_tokens"
        text = runner.message_text(message)

        verdicts, completion, problems = parse(text, unit_info["edge_count"])
        if truncated:
            problems.insert(0, f"stop_reason=max_tokens -- output_tokens={message.usage.output_tokens}/"
                               f"{unit_info['max_tokens']}")

        confirmed_pairs = []
        for n, v in verdicts.items():
            if v["verdict"] == "confirm":
                edge = unit_info["edges"][n - 1]
                confirmed_pairs.append({
                    "pair_index": n, "card_a": edge["card_a"], "card_b": edge["card_b"],
                    "shared_mechanism": v["shared_mechanism"], "confidence": v["confidence"],
                })

        acc["parsed"][custom_id] = {
            "unit_index": unit_info["unit_index"], "model": unit_info["model"],
            "edge_count": unit_info["edge_count"], "verdicts_parsed": len(verdicts),
            "confirmed_count": len(confirmed_pairs), "confirmed_pairs": confirmed_pairs,
            "completion": completion, "problems": problems, "stop_reason": message.stop_reason,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens},
        }
    return handle


def _fetch(spec, parse, scaffold, poll_interval, no_wait, client, out, sleep):
    def finish(acc, manifest, state, out):
        parsed, errors = acc.get("parsed", {}), acc.get("errors", [])
        out(f"\nSucceeded + parsed: {len(parsed)} / {len(manifest)}")
        out(f"Errored calls: {len(errors)}")
        if errors:
            for e in errors:
                out(f"  {e}")

        total_confirmed = 0
        if scaffold:
            for custom_id, r in sorted(parsed.items()):
                status = "CLEAN" if not r["problems"] else "FLAGGED"
                out(f"\n[{status}] {custom_id} (unit {r['unit_index']}, {r['model']}): "
                    f"{r['verdicts_parsed']}/{r['edge_count']} verdicts parsed, "
                    f"{r['confirmed_count']} confirmed, stop_reason={r['stop_reason']}, "
                    f"output_tokens={r['usage']['output_tokens']}")
                for p in r["problems"]:
                    out(f"    PROBLEM: {p}")
        else:
            for custom_id, r in sorted(parsed.items(), key=lambda kv: kv[1]["unit_index"]):
                status = "CLEAN" if not r["problems"] else "FLAGGED"
                total_confirmed += r["confirmed_count"]
                out(f"[{status}] {custom_id} (unit {r['unit_index']}): {r['verdicts_parsed']}/{r['edge_count']} verdicts, "
                    f"{r['confirmed_count']} confirmed, stop_reason={r['stop_reason']}, "
                    f"output_tokens={r['usage']['output_tokens']}")
                for p in r["problems"]:
                    out(f"    PROBLEM: {p}")
            out(f"\nTotal confirmed links across all 29 units: {total_confirmed}")

        result = {"parsed": parsed, "errors": errors}
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"\nWrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, _handle_factory(parse), finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    """The production run (Shape C verdicts, sorted by unit index, total-confirmed line)."""
    return _fetch(spec, parse_shape_c, False, poll_interval, no_wait, client, out, sleep)


def fetch_scaffold_test(spec=SCAFFOLD_SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    """The 4-request scaffold test that preceded the production run (counted parser, per-unit detail)."""
    return _fetch(spec, parse_shape_c_counted, True, poll_interval, no_wait, client, out, sleep)

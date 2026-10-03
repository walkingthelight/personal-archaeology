"""Resonance small/medium rerun (2026-09-24, Sonnet): the cleaned archive's small and medium review units,
one call per unit, Shape A (cluster → links) or Shape B (one pair → confirm/reject returned as a link).
Uses the STRICTER parsers in pa/passes/resonance.py (a wrong `cards_considered` is a problem here; links
must reference cards in the unit). Retry for this run was never needed.

Request-building (the prompt) stays in py scripts/phaseB_smallmed_production_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec
from pa.passes.resonance import parse_shape_a_members, parse_shape_b_links

SPEC = PassSpec(name="smallmed_production", data_dir=paths.ARCHIVE_INDEX, poll_interval=90, status_sep="--")


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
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

        if unit_info["shape"] == "A":
            links, completion, problems = parse_shape_a_members(text, unit_info)
        else:
            links, completion, problems = parse_shape_b_links(text, unit_info)

        if truncated:
            problems.insert(0, f"stop_reason=max_tokens -- output_tokens={message.usage.output_tokens}/"
                               f"{unit_info['max_tokens']}")

        acc["parsed"][custom_id] = {
            "unit_index": unit_info["unit_index"], "shape": unit_info["shape"], "size": unit_info["size"],
            "confirmed_count": len(links), "confirmed_links": links,
            "completion": completion, "problems": problems, "stop_reason": message.stop_reason,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens},
        }

    def finish(acc, manifest, state, out):
        parsed, errors = acc.get("parsed", {}), acc.get("errors", [])
        out(f"\nSucceeded + parsed: {len(parsed)} / {len(manifest)}")
        out(f"Errored calls: {len(errors)}")
        if errors:
            for e in errors:
                out(f"  {e}")

        total_confirmed = 0
        flagged = 0
        for custom_id, r in sorted(parsed.items(), key=lambda kv: kv[1]["unit_index"]):
            status = "CLEAN" if not r["problems"] else "FLAGGED"
            if r["problems"]:
                flagged += 1
            total_confirmed += r["confirmed_count"]
            if r["problems"]:
                out(f"[{status}] {custom_id} (shape {r['shape']}, size {r['size']}): "
                    f"{r['confirmed_count']} confirmed, stop_reason={r['stop_reason']}")
                for p in r["problems"]:
                    out(f"    PROBLEM: {p}")

        out(f"\nUnits flagged with problems: {flagged} / {len(parsed)}")
        out(f"Total confirmed links across all units: {total_confirmed}")

        result = {"parsed": parsed, "errors": errors}
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"\nWrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)

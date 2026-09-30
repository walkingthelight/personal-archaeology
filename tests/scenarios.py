"""Shared fetch-flow scenarios for the batch-pass equivalence tests."""
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_cases(pass_name="essay_scoring"):
    return json.loads((FIXTURES / f"{pass_name}_cases.json").read_text(encoding="utf-8"))["cases"]


def case_id(i):
    return f"c{i:03d}"


def sources_for(pass_name):
    """custom_id -> source text for cases that have one (drafting passes)."""
    return {case_id(i): c["source_text"] for i, c in enumerate(load_cases(pass_name)) if c.get("source_text")}


def scenario(name, pass_name="essay_scoring"):
    """Return (results, statuses, manifest, state) for a named scenario.

    full:   every fixture case answered, plus an errored and an expired result and two
            manifest ids that never answer; the batch is still running on the first poll.
    sample: state.sample = 5 — only the first 5 manifest ids count as requested.
    """
    cases = load_cases(pass_name)
    results = [(case_id(i), "succeeded", c["text"]) for i, c in enumerate(cases)]
    manifest = {cid: {"n": i} for i, (cid, _t, _x) in enumerate(results)}
    if name == "full":
        results += [("e001", "errored", ""), ("x001", "expired", "")]
        for cid in ("e001", "x001", "m001", "m002"):
            manifest[cid] = {"n": -1}
        return results, ["in_progress", "ended"], manifest, {"batch_id": "msgbatch_TEST", "request_count": len(manifest), "sample": None}
    if name == "sample":
        first = list(manifest)[:5]
        return [r for r in results if r[0] in first], ["ended"], manifest, {"batch_id": "msgbatch_TEST", "request_count": 5, "sample": 5}
    raise KeyError(name)


def write_inputs(dirpath, manifest, state, prefix="essay_scoring"):
    dirpath.mkdir(parents=True, exist_ok=True)
    (dirpath / f"{prefix}_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (dirpath / f"{prefix}_batch_state.json").write_text(json.dumps(state), encoding="utf-8")

"""Shared fetch-flow scenarios for the batch-pass equivalence tests."""
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def require_fixtures():
    """Fixtures hold real archive text, so they are untracked (not in git). Skip when absent."""
    import unittest
    if not any(FIXTURES.glob("*.json")):
        raise unittest.SkipTest("tests/fixtures/ not present (private, untracked; restore from the iCloud backup zip)")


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
    manifest = {cid: (cases[i].get("meta") or {"n": i}) for i, (cid, _t, _x) in enumerate(results)}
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


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def dtc_retry_inputs(cases, ids):
    """Pre-retry state for the DTC retry scenario (mirrors how the golden was generated).

    ids = {"A": custom_id, "B": ..., "C": ...} whose case index is int(custom_id[1:]).
    A and B carry stale flags; all three sit in "errors".
    """
    order = sorted(ids.values())
    manifest = {cid: cases[int(cid[1:])]["meta"] for cid in ids.values()}
    requests = [{"custom_id": cid, "params": {"model": "claude-x", "max_tokens": 4096,
                                               "messages": [{"role": "user", "content": "u"}]}}
                for cid in ids.values()]
    pre = {"parsed": {ids["B"]: cases[int(ids["B"][1:])]["expected_record"]},
           "flagged": {ids["A"]: ["stale A problem"], ids["B"]: ["stale B problem"]},
           "errors": [{"custom_id": cid, "type": "parse_failed", "problems": ["x"], "raw_text": "old"} for cid in order],
           "missing": []}
    return manifest, requests, pre

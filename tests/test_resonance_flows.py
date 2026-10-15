"""The resonance run modules (production, small/medium rerun, large-unit rerun, large-unit scaffold test)
and the production retry must behave exactly like the original phaseB_* scripts: stdout and parsed.json
byte for byte, on the real manifests with texts rendered from the archived results plus truncated / errored /
unknown / miscounted cases. Golden files come from those scripts (see the fixture `_note`). No API calls.

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import contextlib
import dataclasses
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
import scenarios  # noqa: E402

scenarios.require_fixtures()
import pa.passes.resonance_large_unit as rl  # noqa: E402
import pa.passes.resonance_production as rp  # noqa: E402
import pa.passes.resonance_smallmed as rs  # noqa: E402

G = scenarios.load_fixture("resonance_flows_golden.json")["scenarios"]


def captured(fn):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn()
    return buf.getvalue()


class Fetches(unittest.TestCase):
    def _run(self, key, fetch, spec, prefix, statuses):
        g = G[key]
        results = [tuple(r) for r in g["results"]]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / f"{prefix}_manifest.json").write_text(json.dumps(g["manifest"]))
            (tmp / f"{prefix}_batch_state.json").write_text(json.dumps(g["state"]))
            s = dataclasses.replace(spec, data_dir=tmp)
            out = captured(lambda: fetch(s, poll_interval=0, client=fakes.FakeClient(results, statuses),
                                         sleep=lambda x: None)).replace(str(tmp), "<DIR>")
            self.assertEqual(out, g["golden"]["stdout"])
            self.assertEqual(s.parsed_path.read_text(encoding="utf-8"), g["golden"]["parsed"])
            return json.loads(g["golden"]["parsed"])

    def test_production_run(self):
        parsed = self._run("resonance_production", rp.fetch, rp.SPEC, "resonance", ["in_progress", "ended"])
        types = {e["type"] for e in parsed["errors"]}
        self.assertEqual(types, {"max_tokens_truncated", "errored", "not_in_manifest", "unknown_unit_type:mystery_cluster"})

    def test_production_run_with_a_sample_state(self):
        self._run("resonance_production_sample", rp.fetch, rp.SPEC, "resonance", ["ended"])

    def test_small_medium_rerun(self):
        parsed = self._run("resonance_smallmed", rs.fetch, rs.SPEC, "smallmed_production", ["in_progress", "ended"])
        flagged = [cid for cid, r in parsed["parsed"].items() if r["problems"]]
        self.assertTrue(any(cid.endswith("_badcount") for cid in flagged))   # stricter rule: wrong cards_considered IS a problem

    def test_large_unit_production(self):
        self._run("resonance_large_unit", rl.fetch, rl.SPEC, "large_unit_production", ["in_progress", "ended"])

    def test_large_unit_scaffold_test(self):
        parsed = self._run("resonance_large_unit_scaffold", rl.fetch_scaffold_test, rl.SCAFFOLD_SPEC,
                           "large_unit_scaffold_test", ["in_progress", "ended"])
        miscounted = next(r for cid, r in parsed["parsed"].items() if cid.endswith("_miscounted"))
        self.assertTrue(any("self-report mismatch" in p for p in miscounted["problems"]))   # counted parser cross-checks


class Retry(unittest.TestCase):
    def test_production_retry_is_identical_to_the_original(self):
        g = G["retry"]
        stub = lambda unit: {"custom_id": unit["unit_id"], "params": {"model": "claude-x", "max_tokens": 1000,
                                                                      "messages": [{"role": "user", "content": unit["unit_id"]}]}}
        order = sorted(g["answers"])
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "phaseB_candidates.jsonl").write_text("\n".join(g["candidates"]) + "\n")
            (tmp / "resonance_manifest.json").write_text(json.dumps(g["manifest"]))
            (tmp / "resonance_parsed.json").write_text(json.dumps(g["pre"], ensure_ascii=False, indent=2))
            client = fakes.FakeClient(realtime=[tuple(g["answers"][c]) for c in order])
            spec = dataclasses.replace(rp.SPEC, data_dir=tmp)
            out = captured(lambda: rp.retry(spec, client=client, max_workers=1, build_request=stub,
                                            candidates_path=tmp / "phaseB_candidates.jsonl")).replace(str(tmp), "<DIR>")
            out = "\n".join(l for l in out.splitlines() if not l.startswith("Runtime:"))   # wall-clock time
            self.assertEqual(out, g["golden"]["stdout"])
            self.assertEqual(spec.parsed_path.read_text(encoding="utf-8"), g["golden"]["parsed"])
            self.assertEqual([p["max_tokens"] for p in client.messages.create_calls], g["golden"]["max_tokens"])

    def test_dry_run_calls_nothing_and_writes_nothing(self):
        g = G["retry"]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "phaseB_candidates.jsonl").write_text("\n".join(g["candidates"]) + "\n")
            (tmp / "resonance_manifest.json").write_text(json.dumps(g["manifest"]))
            before = json.dumps(g["pre"], ensure_ascii=False, indent=2)
            (tmp / "resonance_parsed.json").write_text(before)
            client = fakes.FakeClient()
            spec = dataclasses.replace(rp.SPEC, data_dir=tmp)
            out = captured(lambda: rp.retry(spec, client=client, dry_run=True, build_request=lambda u: {},
                                            candidates_path=tmp / "phaseB_candidates.jsonl"))
            self.assertIn("[dry-run]", out)
            self.assertEqual(client.messages.create_calls, [])
            self.assertEqual(spec.parsed_path.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()

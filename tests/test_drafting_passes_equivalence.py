"""essay_draft and fiction_scoring (parse + quote verification) must behave exactly like the
original per-pass scripts. Golden files come from those scripts (see each fixture's `_note`).
No API calls.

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
from pa import passes  # noqa: E402
from pa.batch import runner  # noqa: E402

PASSES = ("essay_draft", "fiction_scoring")


class DraftingPassGolden(unittest.TestCase):
    def test_every_case_matches_the_original(self):
        for name in PASSES:
            spec = passes.get(name)
            cases = scenarios.load_cases(name)
            self.assertGreaterEqual(len(cases), 70)
            for i, c in enumerate(cases):
                cid = scenarios.case_id(i)
                record, problems = spec.parse(c["text"])
                if record is not None:
                    problems = list(problems) + spec.postcheck(cid, record, scenarios.sources_for(name))
                with self.subTest(pass_=name, kind=c["kind"], case=i):
                    self.assertEqual(problems, c["expected_problems"])
                    # json.dumps without sort_keys also checks key order (affects output bytes)
                    self.assertEqual(json.dumps(record), json.dumps(c["expected_record"]))

    def test_fabricated_quote_is_flagged_and_real_one_is_not(self):
        for name in PASSES:
            by_kind = {c["kind"]: c for c in scenarios.load_cases(name)}
            with self.subTest(pass_=name):
                self.assertTrue(any("quote not found verbatim" in p for p in by_kind["fabricated_quote"]["expected_problems"]))
                self.assertFalse(any("quote not found" in p for p in by_kind["ellipsis_segments"]["expected_problems"]))
                self.assertFalse(any("quote not found" in p for p in by_kind["slash_as_linebreak"]["expected_problems"]))
                self.assertFalse(any("quote not found" in p for p in by_kind["nested_single_quotes"]["expected_problems"]))
                # documented limit: punctuation differing mid-string (not at a quote boundary) is flagged
                self.assertTrue(any("quote not found" in p for p in by_kind["nested_punctuation_mismatch_mid_string_is_flagged"]["expected_problems"]))
                self.assertIn("source text not found for detailed_description quote verification",
                              by_kind["missing_source"]["expected_problems"])


class DraftingFetchFlow(unittest.TestCase):
    def _run(self, name, scen):
        results, statuses, manifest, state = scenarios.scenario(scen, name)
        srcs = scenarios.sources_for(name)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            scenarios.write_inputs(tmp, manifest, state, prefix=name)
            spec = dataclasses.replace(passes.get(name), data_dir=tmp, load_context=lambda: srcs)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                runner.fetch(spec, poll_interval=0, client=fakes.FakeClient(results, statuses), sleep=lambda s: None)
            return buf.getvalue().replace(str(tmp), "<DIR>"), (tmp / f"{name}_parsed.json").read_text(encoding="utf-8")

    def test_full_and_sample_scenarios_are_byte_identical(self):
        for name in PASSES:
            golden = json.loads((scenarios.FIXTURES / f"{name}_fetch_golden.json").read_text(encoding="utf-8"))["scenarios"]
            for scen in ("full", "sample"):
                with self.subTest(pass_=name, scenario=scen):
                    out, parsed = self._run(name, scen)
                    self.assertEqual(parsed, golden[scen]["parsed"])
                    self.assertEqual(out, golden[scen]["stdout"])


if __name__ == "__main__":
    unittest.main()

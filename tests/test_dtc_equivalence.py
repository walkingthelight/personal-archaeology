"""The DTC pass (field-scan parse with per-request track, fetch, retry) must behave exactly like
the original dtc_* scripts. Golden files come from those scripts (see each fixture's `_note`).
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
import pa.passes.dtc as dtc  # noqa: E402

FIXTURE = scenarios.load_fixture("dtc_cases.json")
FLOW = scenarios.load_fixture("dtc_flow_golden.json")
CASES = FIXTURE["cases"]


class FixedCategories(unittest.TestCase):
    """The category check reads the live catalog; pin it so the tests don't depend on folders."""

    def setUp(self):
        self._saved = dtc.VALID_CATEGORIES
        dtc.VALID_CATEGORIES = set(FIXTURE["categories"])

    def tearDown(self):
        dtc.VALID_CATEGORIES = self._saved


class ParserGolden(FixedCategories):
    def test_every_case_matches_the_original(self):
        self.assertGreaterEqual(len(CASES), 60)
        for i, c in enumerate(CASES):
            record, problems = dtc.SPEC.parse(c["text"], c["meta"])
            with self.subTest(kind=c["kind"], case=i):
                self.assertEqual(problems, c["expected_problems"])
                self.assertEqual(json.dumps(record), json.dumps(c["expected_record"]))   # incl. key order

    def test_more_than_one_entry_marker_is_rejected(self):
        c = next(c for c in CASES if c["kind"] == "multiple_entry_markers")
        record, problems = dtc.SPEC.parse(c["text"], c["meta"])
        self.assertIsNone(record)
        self.assertIn("more than one ===ENTRY:", problems[0])


class FetchFlow(FixedCategories):
    def _run(self, scen):
        results, statuses, manifest, state = scenarios.scenario(scen, "dtc")
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            scenarios.write_inputs(tmp, manifest, state, prefix="dtc")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                runner.fetch(dataclasses.replace(passes.get("dtc"), data_dir=tmp), poll_interval=0,
                             client=fakes.FakeClient(results, statuses), sleep=lambda s: None)
            return buf.getvalue().replace(str(tmp), "<DIR>"), (tmp / "dtc_parsed.json").read_text(encoding="utf-8")

    def test_full_and_sample_are_byte_identical(self):
        for scen in ("full", "sample"):
            with self.subTest(scenario=scen):
                out, parsed = self._run(scen)
                self.assertEqual(parsed, FLOW["fetch"][scen]["parsed"])
                self.assertEqual(out, FLOW["fetch"][scen]["stdout"])

    def test_result_missing_from_manifest_is_an_error_not_a_crash(self):
        spec = passes.get("dtc")
        c = next(c for c in CASES if c["kind"] == "canonical")
        res = runner.collect(spec, [("ghost", "succeeded", c["text"])], {"ghost"}, manifest={})
        self.assertEqual(res["errors"], [{"custom_id": "ghost", "type": "not_in_manifest"}])
        self.assertEqual(res["missing"], [])   # it did respond, just unusably


class Retry(FixedCategories):
    def _run(self, mode):
        g = FLOW["retry"][mode]
        ids, answers = FLOW["retry_ids"], FLOW["retry_answers"]
        manifest, requests, pre = scenarios.dtc_retry_inputs(CASES, ids)
        targets = sorted(g["custom_ids"]) if g["custom_ids"] else sorted(ids.values())
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "dtc_requests.json").write_text(json.dumps(requests))
            (tmp / "dtc_manifest.json").write_text(json.dumps(manifest))
            (tmp / "dtc_parsed.json").write_text(json.dumps(pre, ensure_ascii=False, indent=2))
            client = fakes.FakeClient(realtime=[tuple(answers[c]) for c in targets])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                runner.retry(dataclasses.replace(passes.get("dtc"), data_dir=tmp),
                             custom_ids=g["custom_ids"], client=client)
            return (buf.getvalue().replace(str(tmp), "<DIR>"), (tmp / "dtc_parsed.json").read_text(encoding="utf-8"),
                    [p["max_tokens"] for p in client.messages.create_calls], json.loads((tmp / "dtc_parsed.json").read_text()))

    @staticmethod
    def _dedupe_errors(parsed_json_text):
        """The original retry scripts left a request that failed again in `errors` twice; the
        runner deliberately keeps it once (latest). Apply that one documented difference to the
        golden, so every other byte must still match."""
        data = json.loads(parsed_json_text)
        last = {}
        for e in data["errors"]:
            last[e["custom_id"]] = e
        seen, errors = set(), []
        for e in data["errors"]:
            if e["custom_id"] not in seen and last[e["custom_id"]] is not e:
                continue
            seen.add(e["custom_id"])
            errors.append(e)
        data["errors"] = errors
        return json.dumps(data, ensure_ascii=False, indent=2)

    def test_default_and_subset_match_the_original_except_the_duplicate_error_fix(self):
        for mode in ("default", "subset"):
            with self.subTest(mode=mode):
                out, parsed, max_tokens, _ = self._run(mode)
                g = FLOW["retry"][mode]
                self.assertEqual(parsed, self._dedupe_errors(g["parsed"]))
                self.assertEqual(out, g["stdout"])
                self.assertEqual(max_tokens, g["max_tokens"])
                self.assertTrue(all(m == 16000 for m in max_tokens))

    def test_retry_semantics(self):
        ids = FLOW["retry_ids"]
        _, _, _, data = self._run("default")
        a, b, c = ids["A"], ids["B"], ids["C"]
        self.assertNotIn(a, data["flagged"])                     # recovered clean: stale flag removed
        self.assertIn("status not a recognized value", data["flagged"][b][0])   # replaced, not stale
        self.assertEqual([e["custom_id"] for e in data["errors"]], [c])        # only C still failing
        self.assertEqual(data["errors"][0]["raw_text"], "garbled")
        self.assertIn(a, data["parsed"])


if __name__ == "__main__":
    unittest.main()

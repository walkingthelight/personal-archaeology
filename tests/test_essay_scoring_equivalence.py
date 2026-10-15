"""The shared batch runner must behave exactly like the original essay_scoring scripts.

Golden files were generated from the pre-refactor py scripts/essay_scoring_fetch_results.py
(see the `_note` in each fixture). No API calls are made.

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
from pa.batch import runner  # noqa: E402
from pa.batch.parsing import scan_fields  # noqa: E402
from pa.passes import essay_scoring as es  # noqa: E402


class ParserGolden(unittest.TestCase):
    def test_every_case_matches_the_original_parser(self):
        cases = scenarios.load_cases()
        self.assertGreaterEqual(len(cases), 150)
        for c in cases:
            record, problems = es.parse_response_text(c["text"])
            with self.subTest(kind=c["kind"], source=c["source_id"]):
                self.assertEqual(problems, c["expected_problems"])
                # json.dumps without sort_keys also checks dict key order, which affects output bytes
                self.assertEqual(json.dumps(record), json.dumps(c["expected_record"]))


class ScanFields(unittest.TestCase):
    def test_same_line_labels_split_correctly(self):
        self.assertEqual(scan_fields("a: one, b: two", ["a", "b"]), {"a": "one", "b": "two"})

    def test_repeated_label_is_not_a_new_marker(self):
        # only the first occurrence counts; the repeat stays inside the previous value
        self.assertEqual(scan_fields("a: one\nb: two\nA: again", ["a", "b"]),
                         {"a": "one", "b": "two\nA: again"})

    def test_labels_match_case_insensitively_and_return_lowercase(self):
        self.assertEqual(scan_fields("SHAPE: x", ["shape"]), {"shape": "x"})

    def test_label_inside_word_is_ignored(self):
        self.assertEqual(scan_fields("subshape: x", ["shape"]), {})


class FetchFlow(unittest.TestCase):
    golden = json.loads((scenarios.FIXTURES / "essay_scoring_fetch_golden.json").read_text(encoding="utf-8"))["scenarios"]

    def _run(self, name):
        results, statuses, manifest, state = scenarios.scenario(name)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            scenarios.write_inputs(tmp, manifest, state)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                runner.fetch(dataclasses.replace(es.SPEC, data_dir=tmp), poll_interval=0,
                             client=fakes.FakeClient(results, statuses), sleep=lambda s: None)
            return buf.getvalue().replace(str(tmp), "<DIR>"), (tmp / "essay_scoring_parsed.json").read_text(encoding="utf-8")

    def test_full_scenario_is_byte_identical(self):
        out, parsed = self._run("full")
        self.assertEqual(parsed, self.golden["full"]["parsed"])
        self.assertEqual(out, self.golden["full"]["stdout"])

    def test_sample_scenario_is_byte_identical(self):
        out, parsed = self._run("sample")
        self.assertEqual(parsed, self.golden["sample"]["parsed"])
        self.assertEqual(out, self.golden["sample"]["stdout"])

    def test_no_wait_returns_without_parsing_when_not_ended(self):
        results, _s, manifest, state = scenarios.scenario("sample")
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            scenarios.write_inputs(tmp, manifest, state)
            with contextlib.redirect_stdout(io.StringIO()):
                r = runner.fetch(dataclasses.replace(es.SPEC, data_dir=tmp), no_wait=True,
                                 client=fakes.FakeClient(results, ["in_progress"]))
            self.assertIsNone(r)
            self.assertFalse((tmp / "essay_scoring_parsed.json").exists())


class Submit(unittest.TestCase):
    def _spec(self, tmp):
        (tmp / "essay_scoring_requests.json").write_text(json.dumps([
            {"custom_id": f"post_{i}", "params": {"model": "claude-sonnet-5", "max_tokens": 10,
                                                   "messages": [{"role": "user", "content": "hi"}]}}
            for i in range(8)]), encoding="utf-8")
        return dataclasses.replace(es.SPEC, data_dir=tmp)

    def test_dry_run_makes_no_api_call_and_writes_no_state(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            client = fakes.FakeClient([])
            msgs = []
            runner.submit(self._spec(tmp), sample=5, client=client, out=msgs.append)
            self.assertEqual(client.messages.batches.created, [])
            self.assertFalse((tmp / "essay_scoring_batch_state.json").exists())
            self.assertIn("DRY RUN", msgs[0])

    def test_apply_submits_the_sample_and_writes_state(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            client = fakes.FakeClient([])
            runner.submit(self._spec(tmp), sample=5, apply=True, client=client, out=lambda m: None)
            self.assertEqual(len(client.messages.batches.created[0]), 5)
            state = json.loads((tmp / "essay_scoring_batch_state.json").read_text())
            self.assertEqual(state, {"batch_id": "msgbatch_FAKE", "request_count": 5, "sample": 5})


if __name__ == "__main__":
    unittest.main()

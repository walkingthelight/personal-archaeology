"""The tag pass (parse, fetch, retry) must behave exactly like the original tag_* scripts, apart from
the one documented retry fix (a request that fails again is listed once in `errors`). Golden files
come from those scripts (see each fixture's `_note`). No API calls.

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
import pa.passes.tag as tag  # noqa: E402

FIXTURE = scenarios.load_fixture("tag_cases.json")
FLOW = scenarios.load_fixture("tag_flow_golden.json")
CASES = FIXTURE["cases"]


class Base(unittest.TestCase):
    def setUp(self):   # the category check reads the live catalog; pin it
        self._saved = tag.VALID_CATEGORIES
        tag.VALID_CATEGORIES = set(FIXTURE["categories"])

    def tearDown(self):
        tag.VALID_CATEGORIES = self._saved


def dedupe_errors(parsed_json_text):
    """Apply the one documented retry difference to the original's golden output."""
    data = json.loads(parsed_json_text)
    last = {}
    for e in data["errors"]:
        last[e["custom_id"]] = e
    data["errors"] = [e for i, e in enumerate(data["errors"]) if last[e["custom_id"]] is e]
    return json.dumps(data, ensure_ascii=False, indent=2)


class ParserGolden(Base):
    def test_every_case_matches_the_original(self):
        self.assertGreaterEqual(len(CASES), 60)
        for i, c in enumerate(CASES):
            record, problems = tag.parse_response_text(c["text"])
            with self.subTest(kind=c["kind"], case=i):
                self.assertEqual(problems, c["expected_problems"])
                self.assertEqual(json.dumps(record), json.dumps(c["expected_record"]))


class Flows(Base):
    def _fetch(self, scen):
        results, statuses, manifest, state = scenarios.scenario(scen, "tag")
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            scenarios.write_inputs(tmp, manifest, state, prefix="tag")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                runner.fetch(dataclasses.replace(passes.get("tag"), data_dir=tmp), poll_interval=0,
                             client=fakes.FakeClient(results, statuses), sleep=lambda s: None)
            return buf.getvalue().replace(str(tmp), "<DIR>"), (tmp / "tag_parsed.json").read_text(encoding="utf-8")

    def test_fetch_full_and_sample_are_byte_identical(self):
        for scen in ("full", "sample"):
            with self.subTest(scenario=scen):
                out, parsed = self._fetch(scen)
                self.assertEqual(parsed, FLOW["fetch"][scen]["parsed"])
                self.assertEqual(out, FLOW["fetch"][scen]["stdout"])

    def _retry(self, mode):
        g = FLOW["retry"][mode]
        ids, answers = FLOW["retry_ids"], FLOW["retry_answers"]
        order = sorted(ids.values())
        requests = [{"custom_id": cid, "params": {"model": "claude-x", "max_tokens": 2048,
                                                   "messages": [{"role": "user", "content": "u"}]}} for cid in ids.values()]
        pre = {"parsed": {ids["B"]: CASES[int(ids["B"][1:])]["expected_record"]},
               "flagged": {ids["A"]: ["stale A"], ids["B"]: ["stale B"]},
               "errors": [{"custom_id": cid, "type": "parse_failed", "problems": ["x"], "raw_text": "old"} for cid in order],
               "missing": []}
        targets = sorted(g["custom_ids"]) if g["custom_ids"] else order
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "tag_requests.json").write_text(json.dumps(requests))
            (tmp / "tag_parsed.json").write_text(json.dumps(pre, ensure_ascii=False, indent=2))
            client = fakes.FakeClient(realtime=[tuple(answers[c]) for c in targets])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                runner.retry(dataclasses.replace(passes.get("tag"), data_dir=tmp), custom_ids=g["custom_ids"], client=client)
            return (buf.getvalue().replace(str(tmp), "<DIR>"), (tmp / "tag_parsed.json").read_text(encoding="utf-8"),
                    [p["max_tokens"] for p in client.messages.create_calls])

    def test_retry_matches_the_original_except_the_duplicate_error_fix(self):
        for mode in ("default", "subset"):
            with self.subTest(mode=mode):
                out, parsed, max_tokens = self._retry(mode)
                g = FLOW["retry"][mode]
                self.assertEqual(parsed, dedupe_errors(g["parsed"]))
                self.assertEqual(out, g["stdout"])
                self.assertEqual(max_tokens, g["max_tokens"])
                self.assertTrue(all(m == 4096 for m in max_tokens))


if __name__ == "__main__":
    unittest.main()

"""resonance_new75 (Shape B per pair, prepared not run): parser behaviour on synthetic model outputs and
the fetch flow on a fake client. No API calls."""
import json
import sys
import tempfile
import unittest
import dataclasses
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
import pa.passes.resonance_new75 as r75  # noqa: E402

INFO = {"members": ["Essays/A/a.md", "Essays/B/b.md"], "max_tokens": 4096}


class Parser(unittest.TestCase):
    def test_confirm(self):
        links, problems = r75.parse_pair("verdict: confirm\nshared_mechanism: Both say X.\nconfidence: high", INFO)
        self.assertEqual(problems, [])
        self.assertEqual(links, [{"card_a": "Essays/A/a.md", "card_b": "Essays/B/b.md",
                                  "shared_mechanism": "Both say X.", "confidence": "high"}])

    def test_reject_has_no_links_and_no_problem(self):
        self.assertEqual(r75.parse_pair("verdict: reject", INFO), ([], []))

    def test_no_verdict_is_a_problem_not_a_default_reject(self):
        links, problems = r75.parse_pair("I think these are related but cannot decide.", INFO)
        self.assertEqual(links, [])
        self.assertTrue(problems)

    def test_confirm_without_mechanism_is_flagged(self):
        _links, problems = r75.parse_pair("verdict: confirm\nconfidence: low", INFO)
        self.assertTrue(any("shared_mechanism missing" in p for p in problems))

    def test_truncation_is_flagged(self):
        _links, problems = r75.parse_pair("verdict: reject", INFO, truncated=True, output_tokens=4096)
        self.assertTrue(problems[0].startswith("stop_reason=max_tokens"))


class Fetch(unittest.TestCase):
    def test_flow_builds_retry_list(self):
        manifest = {f"p{i}": {"members": [f"Essays/A/{i}.md", f"Essays/B/{i}.md"], "max_tokens": 4096} for i in range(5)}
        results = [("p0", "succeeded", "verdict: confirm\nshared_mechanism: Both say X.\nconfidence: high"),
                   ("p1", "succeeded", "verdict: reject"),
                   ("p2", "succeeded", "no verdict here"),
                   ("p3", "errored", ""),
                   ("p4", "succeeded", "verdict: reject", "max_tokens", 4096),
                   ("p9", "succeeded", "verdict: reject")]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "resonance_new75_manifest.json").write_text(json.dumps(manifest))
            (tmp / "resonance_new75_batch_state.json").write_text(json.dumps({"batch_id": "msgbatch_FAKE"}))
            spec = dataclasses.replace(r75.SPEC, data_dir=tmp)
            out = []
            res = r75.fetch(spec, poll_interval=0, client=fakes.FakeClient(results, ["ended"]), out=out.append,
                            sleep=lambda x: None)
        self.assertEqual(sorted(res["retry"]), ["p2", "p3", "p4"])
        self.assertTrue(res["parsed"]["p0"]["confirmed"])
        self.assertEqual({e["type"] for e in res["errors"]}, {"errored", "not_in_manifest"})


if __name__ == "__main__":
    unittest.main()

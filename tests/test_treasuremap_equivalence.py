"""The treasure-map passes (LiveJournal multi-block + retry, Day One single-block) must behave exactly
like the original treasuremap_* scripts. Golden files come from those scripts (see each fixture's
`_note`). No API calls.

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
import pa.passes.treasuremap as tm  # noqa: E402
import pa.passes.treasuremap_dayone as dayone  # noqa: E402

LJ = scenarios.load_fixture("treasuremap_golden.json")
DO = scenarios.load_fixture("treasuremap_dayone_golden.json")


def norm_parsed(text):
    """The originals built `missing` by iterating a set, so its order varied from run to run (the new
    code sorts it). Compare that list order-insensitively; everything else must match byte for byte."""
    d = json.loads(text)
    d["missing"] = sorted(d["missing"], key=lambda m: m["custom_id"] if isinstance(m, dict) else m)
    return json.dumps(d, ensure_ascii=False, indent=2)


def norm_out(text):
    return "\n".join(l for l in text.splitlines() if not l.startswith("First few missing"))


def run_captured(fn):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn()
    return buf.getvalue()


class LiveJournal(unittest.TestCase):
    def test_parser_matches_the_original_on_every_case(self):
        for c in LJ["cases"]:
            got = {f"{k}:{i}": v for (k, i), v in tm.parse_response_text(c["text"]).items()}
            with self.subTest(kind=c["kind"], cid=c["custom_id"]):
                self.assertEqual(json.dumps(got), json.dumps(c["expected"]))

    def test_fetch_is_byte_identical(self):
        results = [tuple(r) for r in LJ["results"]]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "treasuremap_manifest.json").write_text(json.dumps(LJ["manifest"]))
            (tmp / "treasuremap_batch_state.json").write_text(json.dumps({"batch_id": "msgbatch_TEST", "request_count": len(LJ["manifest"]), "sample": None}))
            out = run_captured(lambda: tm.fetch(dataclasses.replace(tm.SPEC, data_dir=tmp), poll_interval=0,
                                                client=fakes.FakeClient(results, ["in_progress", "ended"]), sleep=lambda s: None))
            self.assertEqual(norm_parsed((tmp / "treasuremap_parsed.json").read_text(encoding="utf-8")), norm_parsed(LJ["fetch"]["parsed"]))
            self.assertEqual(norm_out(out.replace(str(tmp), "<DIR>")), norm_out(LJ["fetch"]["stdout"]))

    def _retry(self, mode):
        g = LJ["retry"][mode]
        man = LJ["manifest"]
        targets = sorted(g["custom_ids"]) if g["custom_ids"] else sorted({m["custom_id"] for m in json.loads(LJ["retry_pre"])["missing"]})
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "treasuremap_requests.json").write_text(json.dumps([{"custom_id": cid, "params": {"model": "claude-x", "max_tokens": 2048, "messages": [{"role": "user", "content": "u"}]}} for cid in man]))
            (tmp / "treasuremap_manifest.json").write_text(json.dumps(man))
            (tmp / "treasuremap_parsed.json").write_text(LJ["retry_pre"])
            client = fakes.FakeClient(realtime=[tuple(LJ["retry_answers"][c]) for c in targets])
            out = run_captured(lambda: tm.retry(dataclasses.replace(tm.SPEC, data_dir=tmp), custom_ids=g["custom_ids"], client=client))
            return out.replace(str(tmp), "<DIR>"), (tmp / "treasuremap_parsed.json").read_text(encoding="utf-8"), [p["max_tokens"] for p in client.messages.create_calls]

    def test_retry_is_byte_identical_default_and_subset(self):
        for mode in ("default", "subset"):
            with self.subTest(mode=mode):
                out, parsed, max_tokens = self._retry(mode)
                g = LJ["retry"][mode]
                self.assertEqual(parsed, g["parsed"])
                self.assertEqual(out, g["stdout"])
                self.assertEqual(max_tokens, g["max_tokens"])

    def test_retry_budget_grows_with_the_number_of_blocks_and_is_capped(self):
        self.assertEqual(tm.recompute_max_tokens({"post_context_only": False, "comments": []}), 3000)
        self.assertEqual(tm.recompute_max_tokens({"post_context_only": True, "comments": []}), 2048)
        self.assertEqual(tm.recompute_max_tokens({"post_context_only": False, "comments": [1] * 40}), 16000)


class DayOne(unittest.TestCase):
    def test_parser_matches_the_original_on_every_case(self):
        for i, c in enumerate(DO["cases"]):
            with self.subTest(kind=c["kind"], case=i):
                self.assertEqual(json.dumps(dayone.parse_response_text(c["text"])), json.dumps(c["expected"]))

    def test_fetch_is_byte_identical(self):
        results = [tuple(r) for r in DO["results"]]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "dayone_manifest.json").write_text(json.dumps({r[0]: {"n": j} for j, r in enumerate(results)}))
            (tmp / "dayone_batch_state.json").write_text(json.dumps({"batch_id": "b", "request_count": len(results), "sample": None}))
            out = run_captured(lambda: dayone.fetch(dataclasses.replace(dayone.SPEC, data_dir=tmp), poll_interval=0,
                                                     client=fakes.FakeClient(results, ["in_progress", "ended"]), sleep=lambda s: None))
            self.assertEqual(norm_parsed((tmp / "dayone_parsed.json").read_text(encoding="utf-8")), norm_parsed(DO["fetch"]["parsed"]))
            self.assertEqual(norm_out(out.replace(str(tmp), "<DIR>")), norm_out(DO["fetch"]["stdout"]))


if __name__ == "__main__":
    unittest.main()

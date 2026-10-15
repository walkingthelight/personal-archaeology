"""The three Facebook Cataloguing passes (tagging, essay subfolder, vignette subcategory) must behave
exactly like the original facebook_* scripts: parsers on REAL raw model output, the fetch flows (stdout,
JSONL rows and report JSON), and the two retries. Golden files come from those scripts (see each fixture's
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
import pa.passes.facebook_essays_subfolder as es  # noqa: E402
import pa.passes.facebook_tagging as ft  # noqa: E402
import pa.passes.facebook_vignette as vg  # noqa: E402


def captured(fn):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn()
    return buf.getvalue()


def canon(text):
    """The original printed a Python set in one error message, so its order varied per process; the new
    code sorts it. Canonicalise that one difference before comparing."""
    return text.replace("{'reposted', 'filler'}", "{'filler', 'reposted'}")


class Parsers(unittest.TestCase):
    def _check(self, fixture, call):
        cases = scenarios.load_fixture(fixture)["cases"]
        self.assertGreaterEqual(len(cases), 35)
        for i, c in enumerate(cases):
            with self.subTest(fixture=fixture, kind=c["kind"], case=i):
                self.assertEqual(canon(json.dumps(call(c), ensure_ascii=False)), canon(json.dumps(c["expected"], ensure_ascii=False)))

    def test_tagging(self):
        self._check("facebook_tagging_cases.json", lambda c: ft.parse_response_text(c["text"], c["uid"], c["source_text"]))

    def test_essay_subfolder(self):
        self._check("facebook_essays_cases.json", lambda c: es.parse_response_text(c["text"], c["uid"], c["call"]))

    def test_vignette(self):
        self._check("facebook_vignette_cases.json", lambda c: vg.parse_response_text(c["text"], c["uid"]))

    def test_tagging_quote_tiers(self):
        by = {c["kind"]: c for c in scenarios.load_fixture("facebook_tagging_cases.json")["cases"]}
        _rec, problems, notes = by["quote_fabricated"]["expected"]
        self.assertTrue(any("QUOTE NOT VERIFIED" in p for p in problems))
        _rec, problems, notes = by["quote_relaxed_ok"]["expected"]
        self.assertFalse(any("QUOTE NOT VERIFIED" in p for p in problems))
        self.assertTrue(any("relaxing punctuation" in n for n in notes))
        _rec, problems, notes = by["ellipsis_quote"]["expected"]
        self.assertFalse(any("QUOTE NOT VERIFIED" in p for p in problems))
        self.assertTrue(any("ellipsis-joined" in n for n in notes))


class Flows(unittest.TestCase):
    def _fetch(self, mod, g, prefix, extra_files=()):
        results = [tuple(r) for r in g["results"]]
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / f"{prefix}_manifest.json").write_text(json.dumps(g["manifest"]))
            (tmp / f"{prefix}_batch_state.json").write_text(json.dumps({"batch_id": "b", "request_count": len(g["manifest"])}))
            for name, text in extra_files:
                (tmp / name).write_text(text)
            spec = dataclasses.replace(mod.SPEC, data_dir=tmp)
            out = captured(lambda: mod.fetch(spec, poll_interval=0, client=fakes.FakeClient(results, ["in_progress", "ended"]),
                                             sleep=lambda s: None)).replace(str(tmp), "<DIR>")
            report = (tmp / mod.REPORT_FILE).read_text(encoding="utf-8")
            return out, spec.parsed_path.read_text(encoding="utf-8"), report

    def test_tagging_fetch_is_byte_identical(self):
        g = scenarios.load_fixture("facebook_tagging_flow_golden.json")
        pop = "\n".join(json.dumps({"uid": u, "text": t}) for u, t in g["population"].items()) + "\n"
        out, parsed, report = self._fetch(ft, g, "facebook_tagging_full", [(ft.POPULATION_FILE, pop)])
        self.assertEqual(tuple(map(canon, (out, parsed, report))),
                         tuple(map(canon, (g["fetch"]["stdout"], g["fetch"]["parsed"], g["fetch"]["report"]))))

    def test_essay_subfolder_fetch_is_byte_identical(self):
        g = scenarios.load_fixture("facebook_essays_flow_golden.json")
        out, parsed, report = self._fetch(es, g, "full")
        self.assertEqual((out, parsed, report), (g["fetch"]["stdout"], g["fetch"]["parsed"], g["fetch"]["report"]))

    def test_vignette_fetch_is_byte_identical(self):
        g = scenarios.load_fixture("facebook_vignette_flow_golden.json")
        out, parsed, report = self._fetch(vg, g, "vignette_full")
        self.assertEqual((out, parsed, report), (g["fetch"]["stdout"], g["fetch"]["parsed"], g["fetch"]["report"]))

    def test_tagging_retry_is_byte_identical(self):
        g = scenarios.load_fixture("facebook_tagging_flow_golden.json")
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "facebook_tagging_full_requests.json").write_text(json.dumps(g["retry_requests"]))
            (tmp / "facebook_tagging_full_manifest.json").write_text(json.dumps(g["manifest"]))
            (tmp / "facebook_tagging_full_population.jsonl").write_text(
                "\n".join(json.dumps({"uid": u, "text": t}) for u, t in g["population"].items()) + "\n")
            (tmp / "facebook_tagging_full_parsed.jsonl").write_text(g["retry_pre"])
            spec = dataclasses.replace(ft.SPEC, data_dir=tmp)
            client = fakes.FakeClient(realtime=[tuple(a) for a in g["retry_answers"]])
            out = captured(lambda: ft.retry(spec, client=client)).replace(str(tmp), "<DIR>")
            self.assertEqual(canon(out), canon(g["retry"]["stdout"]))
            self.assertEqual(canon(spec.parsed_path.read_text(encoding="utf-8")), canon(g["retry"]["parsed"]))

    def test_essay_subfolder_retry_is_byte_identical(self):
        g = scenarios.load_fixture("facebook_essays_flow_golden.json")
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "full_requests.json").write_text(json.dumps(g["retry_requests"]))
            (tmp / "full_manifest.json").write_text(json.dumps(g["manifest"]))
            (tmp / "full_parsed.jsonl").write_text(g["retry_pre"])
            spec = dataclasses.replace(es.SPEC, data_dir=tmp)
            client = fakes.FakeClient(realtime=[tuple(a) for a in g["retry_answers"]])
            out = captured(lambda: es.retry(spec, client=client)).replace(str(tmp), "<DIR>")
            self.assertEqual(out, g["retry"]["stdout"])
            self.assertEqual(spec.parsed_path.read_text(encoding="utf-8"), g["retry"]["parsed"])


if __name__ == "__main__":
    unittest.main()

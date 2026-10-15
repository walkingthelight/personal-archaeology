"""The resonance block parsers (pa/passes/resonance.py) must reproduce the parse functions they
replaced in the three phaseB_*_fetch_results.py scripts. Golden files were generated from those
functions on texts rendered from the archived results plus perturbations (see the fixture `_note`).
No API calls.

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import scenarios  # noqa: E402

scenarios.require_fixtures()
import pa.passes.resonance as res  # noqa: E402
from pa.batch import blocks  # noqa: E402

FIXTURE = scenarios.load_fixture("resonance_parsers_cases.json")["cases"]

CALLS = {
    "shape_a": lambda t, a: res.parse_shape_a(t, a),
    "shape_b": lambda t, a: res.parse_shape_b(t),
    "shape_a_members": lambda t, a: res.parse_shape_a_members(t, a),
    "shape_b_links": lambda t, a: res.parse_shape_b_links(t, a),
    "shape_c": lambda t, a: res.parse_shape_c(t, a),
}


class Golden(unittest.TestCase):
    def test_every_case_matches_the_original_function(self):
        for fn, cases in FIXTURE.items():
            self.assertGreaterEqual(len(cases), 12)
            for i, c in enumerate(cases):
                with self.subTest(parser=fn, kind=c["kind"], case=i):
                    got = CALLS[fn](c["text"], c["arg"])
                    # compare as JSON text: also pins key order and tuple-vs-list shape
                    self.assertEqual(json.dumps(got, ensure_ascii=False), json.dumps(c["expected"], ensure_ascii=False))


class VariantRulesAreDifferentOnPurpose(unittest.TestCase):
    """Pins the one real rule difference between the original and small/medium Shape A parsers."""

    TEXT = ("===LINK===\ncard_a: A.md\ncard_b: B.md\nshared_mechanism: same claim\nconfidence: high\n"
            "===COMPLETION===\ncards_considered: 5\nlinks_confirmed: 1")

    def test_wrong_cards_considered_is_a_note_in_the_original(self):
        links, completion, problems, notes = res.parse_shape_a(self.TEXT, 8)
        self.assertEqual(problems, [])                       # not a problem...
        self.assertIn("known unreliable self-report", notes[0])   # ...only a note

    def test_wrong_cards_considered_is_a_problem_in_the_small_medium_variant(self):
        unit = {"size": 8, "members": ["A.md", "B.md"]}
        _links, _completion, problems = res.parse_shape_a_members(self.TEXT, unit)
        self.assertEqual(problems, ["cards_considered=5 != unit size 8"])

    def test_small_medium_variant_rejects_cards_outside_the_unit_and_drops_incomplete_links(self):
        unit = {"size": 5, "members": ["A.md", "C.md"]}
        links, _c, problems = res.parse_shape_a_members(self.TEXT, unit)
        self.assertTrue(any("not in this unit's members" in p for p in problems))
        links, _c, _p = res.parse_shape_a_members("===LINK===\ncard_a: A.md\nshared_mechanism: x\n", unit)
        self.assertEqual(links, [])                          # no card_b -> dropped, not kept with None


class Blocks(unittest.TestCase):
    def test_link_blocks_split_at_markers(self):
        text = "===LINK===\ncard_a: 1\n===LINK===\ncard_a: 2\n===COMPLETION===\ncards_considered: 2\nlinks_confirmed: 2"
        self.assertEqual(len(blocks.LINK_BLOCK_RE.findall(text)), 2)

    def test_parse_completion_absent_is_none(self):
        self.assertIsNone(blocks.parse_completion(blocks.COMPLETION_CARDS_RE, "a", "b", "nothing here"))

    def test_find_helpers(self):
        self.assertEqual(blocks.find_value(blocks.MECHANISM_RE, "shared_mechanism:  both do x \n"), "both do x")
        self.assertEqual(blocks.find_choice(blocks.CONFIDENCE_RE, "confidence: HIGH"), "high")
        self.assertIsNone(blocks.find_choice(blocks.VERDICT_RE, "nope"))


if __name__ == "__main__":
    unittest.main()

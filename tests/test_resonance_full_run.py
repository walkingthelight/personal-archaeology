"""Addendum 12 Parts B-C: the full-run builder (resonance_new75_full_build.py) and the report/spot-check generator. No API calls."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "py scripts"))


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "py scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fb = load("resonance_new75_full_build")
fr = load("resonance_new75_full_report")


class Build(unittest.TestCase):
    def test_model_and_prompt_hash_assertions(self):
        fb.assert_config("claude-sonnet-5-5", fb.PROMPT_SHA)
        with self.assertRaises(fb.BuildError):
            fb.assert_config("claude-sonnet-5", fb.PROMPT_SHA)
        with self.assertRaises(fb.BuildError):
            fb.assert_config("claude-sonnet-5-5", "0" * 64)

    def test_count_range_stop(self):
        self.assertEqual(fb.count_in_range(1439), 1439)
        for n in (1379, 1461, 0):
            with self.assertRaises(fb.BuildError):
                fb.count_in_range(n)

    def test_cost_guard(self):
        est, ceil = fb.cost_guard(1319)
        self.assertLess(est, 12.0)
        self.assertGreater(ceil, est)
        with self.assertRaises(fb.BuildError):
            fb.cost_guard(2000)

    def test_group_a_is_taken_from_the_rows_programmatically(self):
        rows = [{"group": "A", "a": {"card_uid": f"a{i}"}, "b": {"card_uid": f"b{i}"}} for i in range(5)]
        rows.append({"group": "B", "a": {"card_uid": "x"}, "b": {"card_uid": "y"}})
        ga = fb.group_a_pairs(rows)
        self.assertEqual(len(ga), 5)
        self.assertIn(frozenset(("a3", "b3")), ga)
        self.assertNotIn(frozenset(("x", "y")), ga)

    def test_already_linked_is_marked_either_direction_and_through_survivors(self):
        reg = [{"card_uid": "u1", "connections": [{"targets": [{"target_uid": "old"}]}]}]
        linked = fb.linked_uid_pairs(reg, survivor_of={"old": "u2"})
        self.assertIn(frozenset(("u2", "u1")), linked)
        self.assertNotIn(frozenset(("u1", "u9")), linked)

    def test_reuse_of_byte_identical_pilot_requests_and_resubmission_of_a_changed_one(self):
        body = lambda s, m: {"params": {"system": s, "messages": [{"role": "user", "content": m}], "model": "claude-sonnet-5-5"}}  # noqa: E731
        built = {"a": body("S", "m1"), "b": body("S", "m2"), "c": body("S", "m3")}
        r4 = {"a": body("S", "m1"), "b": body("S", "CHANGED")}
        reused, changed = fb.split_reuse(built, r4)
        self.assertEqual((reused, changed), (["a"], ["b"]))
        self.assertEqual([c for c in built if c not in set(reused)], ["b", "c"])  # the changed one is resubmitted


class Report(unittest.TestCase):
    def rec(self, qa, qb, mech="Both say x.", conf="medium", members=("A.md", "B.md"), multi=False, confirmed=True):
        return {"quote_a": qa, "quote_b": qb, "shared_mechanism": mech, "confidence": conf, "members": list(members),
                "multi_verdict": multi, "confirmed": confirmed}

    def test_eligibility(self):
        r = self.rec("a", "b")
        self.assertEqual(fr.eligible(r, False), (True, "eligible"))
        self.assertEqual(fr.eligible(r, True), (False, "already linked"))
        self.assertEqual(fr.eligible(self.rec("a", "b", multi=True), False), (False, "multi-verdict"))
        self.assertEqual(fr.eligible(self.rec("a", "b", confirmed=False), False)[0], False)

    def test_hub_detector_card_in_three_confirms_and_quote_used_three_times(self):
        confs = {f"c{i}": self.rec(f"quote number {i} here", f"other {i}", members=("HUB.md", f"X{i}.md")) for i in range(3)}
        cards, quotes = fr.hubs(confs)
        self.assertEqual(list(cards), ["HUB.md"])
        self.assertEqual(quotes, {})
        confs = {f"c{i}": self.rec("the same quote used again", f"other {i}", members=(f"A{i}.md", f"B{i}.md")) for i in range(3)}
        cards, quotes = fr.hubs(confs)
        self.assertEqual(cards, {})
        self.assertEqual(list(quotes), ["the same quote used again"])
        two = {f"c{i}": self.rec("the same quote used again", f"o{i}", members=(f"A{i}.md", f"B{i}.md")) for i in range(2)}
        self.assertEqual(fr.hubs(two), ({}, {}))

    def test_shared_text_detector_needs_a_run_of_eight_words(self):
        a = "She said no once with no reasons attached and the whole room accepted it"
        b = "Later she said no once with no reasons attached and moved on"
        self.assertGreaterEqual(fr.longest_shared_run(a, b), 8)
        self.assertTrue(fr.shared_text(self.rec(a, b)))
        c = "She said no once with no reasons attached, but then nothing else matched"
        self.assertFalse(fr.shared_text(self.rec(a, "Completely different words here about a cat on a roof today")))
        self.assertEqual(fr.longest_shared_run("one two three four five six seven", "one two three four five six seven eight"), 7)
        self.assertFalse(fr.shared_text(self.rec("one two three four five six seven", "one two three four five six seven eight")))

    def test_flags(self):
        r = self.rec("a b c d", "e f g h", mech="Both say Paris was cold in 1999.", conf="low", multi=True)
        f = fr.flags_for("c", r, {}, {})
        self.assertEqual(sorted(x[:3] for x in f), ["(a)", "(b)", "(e)"])

    def test_the_random_sampler_is_reproducible(self):
        by_band = {b: [f"{b}-{i}" for i in range(40)] for b in fr.BANDS}
        a, b = fr.stratified_fraction(by_band), fr.stratified_fraction(by_band)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 4 * 10)
        self.assertNotEqual(a, fr.stratified_fraction(by_band, seed=fr.SEED + 1))
        self.assertEqual(sum(1 for c in a if c.startswith("0.65+")), 10)  # stratified: a quarter of each band


if __name__ == "__main__":
    unittest.main()


class LikelyDuplicates(unittest.TestCase):
    def test_listed_pairs_are_found_in_either_order_and_others_are_not(self):
        import json
        import tempfile
        from pa import likely_duplicates as ld
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "likely_duplicate_pairs.json"
            f.write_text(json.dumps({"pairs": [{"status": "likely-duplicate", "cards": [{"card_uid": "u1"}, {"card_uid": "u2"}]},
                                               {"status": "other", "cards": [{"card_uid": "u3"}, {"card_uid": "u4"}]}]}))
            pairs = ld.load_pairs(f)
        self.assertTrue(ld.is_listed("u2", "u1", pairs))
        self.assertFalse(ld.is_listed("u1", "u3", pairs))
        self.assertFalse(ld.is_listed("u3", "u4", pairs))  # not marked likely-duplicate
        self.assertEqual(ld.load_pairs(Path("/nonexistent/x.json")), set())

    def test_the_live_file_lists_the_color_purple_pair(self):
        from pa import likely_duplicates as ld
        if not ld.FILE.exists():
            self.skipTest("file not created yet")
        pairs = ld.load_pairs()
        self.assertEqual(len(pairs), 1)

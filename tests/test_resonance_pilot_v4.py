"""Addendum 10 pilot builder (resonance_new75_pilot_v4_build.py): the diff check, the cost guard, the prompt check. No API calls."""
import copy
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("v4b", ROOT / "py scripts" / "resonance_new75_pilot_v4_build.py")
v4b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v4b)
from pa import models, paths  # noqa: E402


def reqs():
    return [{"custom_id": f"n75_{i}", "params": {"model": "claude-sonnet-5", "max_tokens": 8192, "thinking": {"type": "adaptive"},
                                                 "output_config": {"effort": "medium"}, "system": "old", "messages": [{"role": "user", "content": f"m{i}"}]}}
            for i in range(3)]


class Diff(unittest.TestCase):
    def swapped(self):
        base = reqs()
        new = copy.deepcopy(base)
        for r in new:
            r["params"].update(model="claude-sonnet-5-5", system="new")
        return base, new

    def test_two_field_swap_passes(self):
        base, new = self.swapped()
        self.assertEqual(v4b.diff_requests(base, new), 3)

    def test_any_other_difference_fails(self):
        for mutate in (lambda p: p.update(max_tokens=4096), lambda p: p["messages"][0].update(content="changed"),
                       lambda p: p.update(thinking={"type": "disabled"}), lambda p: p.update(temperature=0),
                       lambda p: p.update(output_config={"effort": "high"})):
            base, new = self.swapped()
            mutate(new[1]["params"])
            with self.assertRaises(v4b.BuildError):
                v4b.diff_requests(base, new)

    def test_unchanged_model_or_system_fails(self):
        base, new = self.swapped()
        new[0]["params"]["system"] = "old"
        with self.assertRaises(v4b.BuildError):
            v4b.diff_requests(base, new)

    def test_reordered_ids_fail(self):
        base, new = self.swapped()
        new.reverse()
        with self.assertRaises(v4b.BuildError):
            v4b.diff_requests(base, new)


class Guards(unittest.TestCase):
    def test_estimate_matches_the_addendum_arithmetic(self):
        self.assertAlmostEqual(v4b.cost_estimate(), (531_852 / 1e6 * 2 + 38_901 / 1e6 * 10) * 0.5, places=6)
        self.assertLess(v4b.cost_guard(), 3.00)

    def test_cost_guard_stops_above_three_dollars(self):
        with self.assertRaises(v4b.BuildError):
            v4b.cost_guard(base_out=5_000_000)

    def test_prompt_check(self):
        v4 = paths.ARCHIVE_INDEX / "resonance_shapeb_prompt_2026-10_v4.txt"
        if not v4.exists():
            self.skipTest("v4 prompt not present")
        v4b.check_prompt(v4.read_text(encoding="utf-8"))
        with self.assertRaises(v4b.BuildError):
            v4b.check_prompt("verdict: confirm")

    def test_v3_prompt_lacks_the_mechanism_rule(self):
        v3 = paths.ARCHIVE_INDEX / "resonance_shapeb_prompt_2026-10_v3.txt"
        if not v3.exists():
            self.skipTest("v3 prompt not present")
        with self.assertRaises(v4b.BuildError):
            v4b.check_prompt(v3.read_text(encoding="utf-8"))

    def test_global_model_is_sonnet_55_and_baseline_is_kept(self):
        self.assertEqual((models.SONNET, models.SONNET_5), ("claude-sonnet-5-5", "claude-sonnet-5"))


if __name__ == "__main__":
    unittest.main()


rep_spec = importlib.util.spec_from_file_location("v4r", ROOT / "py scripts" / "resonance_new75_pilot_v4_report.py")
v4r = importlib.util.module_from_spec(rep_spec)
rep_spec.loader.exec_module(v4r)
from pa.passes import resonance_new75 as r75  # noqa: E402
from pa.passes import resonance_quotes as rq  # noqa: E402

CARD_A = "She said no once, with no reasons attached, and the whole room simply accepted it. Then everyone moved on to dessert."
CARD_B = 'Her silence only worked because she never rushed in to explain or soften it afterward, "which is rare," he said.'


class Tolerant(unittest.TestCase):
    def confirm(self, qa, qb, verdict="verdict: confirm"):
        return f"{verdict}\nshared_mechanism: Both say x.\nquote_a: {qa}\nquote_b: {qb}\nconfidence: high"

    def test_bare_verdict_is_read_tolerantly_but_not_strictly(self):
        txt = "reject\nreject_reason: no-shared-mechanism\nconfidence: high"
        self.assertEqual(v4r.tolerant_outcome(txt, [CARD_A, CARD_B]), "reject")
        self.assertIsNone(rq.VERDICT_RE.search(txt))  # the strict parser needs the `verdict:` label

    def test_bare_confirm_with_quotes(self):
        txt = self.confirm("She said no once, with no reasons attached, and the whole room simply accepted it.",
                           "Her silence only worked because she never rushed in to explain or soften it afterward", verdict="confirm")
        self.assertEqual(v4r.tolerant_outcome(txt, [CARD_A, CARD_B]), "confirm (verified)")

    def test_punctuation_and_quotation_marks_are_ignored_tolerantly(self):
        # the card has `afterward, "which is rare,"`; the model dropped the comma and the quotation marks
        qb = "Her silence only worked because she never rushed in to explain or soften it afterward which is rare"
        qa = "She said no once with no reasons attached and the whole room simply accepted it"
        self.assertEqual(v4r.tolerant_outcome(self.confirm(qa, qb), [CARD_A, CARD_B]), "confirm (verified)")

    def test_a_changed_word_still_fails_tolerantly(self):
        qa = "She said no once, with no reasons attached, and the whole room simply declined it."
        qb = "Her silence only worked because she never rushed in to explain or soften it afterward"
        self.assertEqual(v4r.tolerant_outcome(self.confirm(qa, qb), [CARD_A, CARD_B]), "confirm (failed check)")

    def test_strict_classifier_rejects_what_tolerant_accepts(self):
        qa = "She said no once with no reasons attached and the whole room simply accepted it"
        qb = "Her silence only worked because she never rushed in to explain or soften it afterward which is rare"
        self.assertEqual(rq.classify(qa, qb, CARD_A, CARD_B)["classification"], "quote-unverified")

    def test_overreach_screen(self):
        self.assertEqual(v4r.overreach_tokens("Both say Paris was cold in 1999.", "it was cold in Paris", "cold"), ["1999"])
        self.assertEqual(v4r.overreach_tokens("Both say the room accepted it.", "the room accepted it", "accepted it, the room"), [])


v41_spec = importlib.util.spec_from_file_location("v41", ROOT / "py scripts" / "resonance_new75_pilot_v41_run.py")
v41 = importlib.util.module_from_spec(v41_spec)
v41_spec.loader.exec_module(v41)


def r2_reqs():
    return [{"custom_id": f"n75_{i}", "params": {"model": "claude-sonnet-5-5", "max_tokens": 8192, "thinking": {"type": "adaptive"},
                                                 "output_config": {"effort": "medium"}, "system": "v4", "messages": [{"role": "user", "content": f"m{i}"}]}}
            for i in range(3)]


class V41Build(unittest.TestCase):
    def swapped(self):
        base = r2_reqs()
        new = copy.deepcopy(base)
        for r in new:
            r["params"]["system"] = "v4.1"
            r["params"]["output_config"]["effort"] = "high"
        return base, new

    def test_system_and_effort_only_passes(self):
        base, new = self.swapped()
        self.assertEqual(v41.diff_requests(base, new), 3)

    def test_anything_else_differing_fails(self):
        for mutate in (lambda p: p.update(model="claude-sonnet-5"), lambda p: p.update(max_tokens=4096),
                       lambda p: p["messages"][0].update(content="x"), lambda p: p.update(thinking={"type": "disabled"}),
                       lambda p: p["output_config"].update(format={"type": "json_schema"}), lambda p: p.update(temperature=0)):
            base, new = self.swapped()
            mutate(new[1]["params"])
            with self.assertRaises(v41.BuildError):
                v41.diff_requests(base, new)

    def test_unchanged_system_or_effort_fails(self):
        base, new = self.swapped()
        new[0]["params"]["system"] = "v4"
        with self.assertRaises(v41.BuildError):
            v41.diff_requests(base, new)
        base, new = self.swapped()
        new[0]["params"]["output_config"]["effort"] = "medium"
        with self.assertRaises(v41.BuildError):
            v41.diff_requests(base, new)

    def test_cost_guard_stops_above_three_dollars_and_the_ceiling_is_reported_separately(self):
        self.assertLess(v41.cost_guard(), 3.00)
        self.assertGreater(v41.cost_ceiling(), v41.cost_estimate())
        with self.assertRaises(v41.BuildError):
            v41.cost_guard(limit=0.10)

    def test_v41_file_passes_the_output_line_check_and_v4_does_not(self):
        v41f = paths.ARCHIVE_INDEX / "resonance_shapeb_prompt_2026-10_v4_1.txt"
        v4f = paths.ARCHIVE_INDEX / "resonance_shapeb_prompt_2026-10_v4.txt"
        if not (v41f.exists() and v4f.exists()):
            self.skipTest("prompt files not present")
        v41.check_prompt(v41f.read_text(encoding="utf-8"))
        with self.assertRaises(v41.BuildError):
            v41.check_prompt(v4f.read_text(encoding="utf-8"))  # no ONE ANSWER ONLY section

    def test_preflight_stop_rule(self):
        s = lambda tt, ok=True: {"ok": ok, "thinking_tokens": tt, "verdict_blocks": 1, "stop_reason": "end_turn"}  # noqa: E731
        self.assertEqual(v41.preflight_gate([s(0), s(0), s(0)])[0], False)
        self.assertEqual(v41.preflight_gate([s(None), s(0), s(0)])[0], False)
        self.assertEqual(v41.preflight_gate([s(0), s(412), s(0)])[0], True)
        self.assertEqual(v41.preflight_gate([s(10), s(10), s(10, ok=False)])[0], False)
        self.assertEqual(v41.preflight_gate([s(10), s(10)])[0], False)

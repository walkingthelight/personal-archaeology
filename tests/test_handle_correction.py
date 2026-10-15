"""Resonance close-out brief, Step 1: the handle-correction parser, the mechanical checks, and the exact-replacement apply. No API calls."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pa.passes import handle_correction as hc  # noqa: E402

spec = importlib.util.spec_from_file_location("hca", ROOT / "py scripts" / "handle_correction_apply.py")
hca = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hca)
spec2 = importlib.util.spec_from_file_location("hcp", ROOT / "py scripts" / "handle_correction_plan.py")
hcp = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(hcp)

CARD = """Category: Essays
Card Created Date: 2026-08-04
Card Modified Date: 2026-09-01
Card UID: 1234

# A Thread About Songs

## Summary
Carlos posts about covers in Brooklyn. The commenter paladincub21 adds that "songs are living things" in the replies. The thread ends quietly.

## Detailed Description
Carlos opens the post. Later paladincub21 (seemingly Carlos under a different handle) says "tunes last longer than names" and lists 3 covers. Carlos replies warmly.

## Source Files
- LiveJournal post `1` | livejournal | whole | x | source-uid:00000000-0000-0000-0000-000000000000

## Open Questions
1. Who is paladincub21, and does Carlos ever respond to them?
2. Does the claim that "songs are living things" hold for instrumental music?
3. How does the thread end?
"""
S1 = "The commenter paladincub21 adds that \"songs are living things\" in the replies."
S1C = "Carlos, in comments under his handle paladincub21, adds that \"songs are living things\" in the replies."
D1 = "Later paladincub21 (seemingly Carlos under a different handle) says \"tunes last longer than names\" and lists 3 covers."
D1C = "Later Carlos, under his handle paladincub21, says \"tunes last longer than names\" and lists 3 covers."
Q1 = "1. Who is paladincub21, and does Carlos ever respond to them?"
Q1C = "1. Does the thread's claim about cover songs hold for instrumental music?"


def resp(*edits, result="change"):
    lines = [f"result: {result}"]
    for i, (sec, o, c) in enumerate(edits, start=1):
        lines += [f"edit_{i}_section: {sec}", f"edit_{i}_original: {o}", f"edit_{i}_corrected: {c}"]
    return "\n".join(lines)


def check(text):
    p = hc.parse_response(text)
    return p, hc.verify(CARD, p)


class Parser(unittest.TestCase):
    def test_a_valid_edit_passes(self):
        _p, fails = check(resp(("summary", S1, S1C)))
        self.assertEqual(fails, [])

    def test_valid_description_and_question_edits(self):
        _p, fails = check(resp(("description", D1, D1C), ("question_1", Q1, Q1C)))
        self.assertEqual(fails, [])

    def test_original_not_verbatim_fails(self):
        _p, fails = check(resp(("summary", S1.replace("commenter", "poster"), S1C)))
        self.assertTrue(any("0 times" in f for f in fails))

    def test_original_appearing_twice_fails(self):
        twice = CARD.replace("The thread ends quietly.", "The thread ends quietly. The thread ends quietly.")
        p = hc.parse_response(resp(("summary", "The thread ends quietly.", "The thread ends.")))
        self.assertTrue(any("2 times" in f for f in hc.verify(twice, p)))

    def test_a_changed_quoted_span_fails(self):
        _p, fails = check(resp(("summary", S1, S1C.replace("songs are living things", "songs live on"))))
        self.assertTrue(any("quoted span changed" in f for f in fails))

    def test_an_added_number_or_name_fails_but_carlos_and_the_handle_are_fine(self):
        _p, fails = check(resp(("summary", S1, S1C.replace("replies", "replies of 2019"))))
        self.assertTrue(any("introduces" in f for f in fails))
        _p, fails = check(resp(("summary", S1, S1C.replace("Carlos, in", "Madonna, in"))))
        self.assertTrue(any("introduces" in f for f in fails))

    def test_a_replacement_question_may_name_what_the_card_names(self):
        _p, fails = check(resp(("question_1", Q1, "1. Does the Brooklyn thread's claim about covers hold for instrumental music?")))
        self.assertEqual(fails, [])
        _p, fails = check(resp(("question_1", Q1, "1. Did Madonna cover it?")))
        self.assertTrue(any("introduces" in f for f in fails))

    def test_more_than_six_edits_fails(self):
        edits = [("summary", S1, S1C)] * 7
        p = hc.parse_response(resp(*edits))
        self.assertTrue(any("at most 6" in f for f in p["problems"]))

    def test_no_change(self):
        p, fails = check("result: no-change")
        self.assertEqual((p["result"], p["edits"], fails), ("no-change", [], []))
        _p, fails = check("result: no-change\n" + resp(("summary", S1, S1C), result="x").split("\n", 1)[1])
        self.assertTrue(fails)

    def test_structure_problems(self):
        for bad in ("", "result: change", "Sure! result: maybe", "result: change\nedit_2_section: summary\nedit_2_original: a\nedit_2_corrected: b",
                    resp(("summary", S1, S1C)) + "\nNote: done", "result: no-change\nresult: change"):
            self.assertTrue(hc.parse_response(bad)["problems"], bad)

    def test_overlapping_edits_fail(self):
        p = hc.parse_response(resp(("summary", "The commenter paladincub21 adds", "Carlos adds"), ("summary", "paladincub21 adds that", "Carlos adds that")))
        self.assertTrue(any("overlap" in f for f in hc.verify(CARD, p)))

    def test_scan(self):
        self.assertTrue(hc.scan_card(CARD))
        self.assertTrue(hc.scan_card(CARD.replace("paladincub21", "Paladincub_21")))
        self.assertFalse(hc.scan_card(CARD.replace("paladincub21", "someone")))


class Apply(unittest.TestCase):
    def edits(self):
        return hc.parse_response(resp(("summary", S1, S1C), ("description", D1, D1C), ("question_1", Q1, Q1C)))["edits"]

    def test_exact_replacement_only_and_the_modified_date(self):
        after = hca.apply_to_text(CARD, self.edits(), "2026-10-14")
        self.assertIn(S1C, after)
        self.assertIn(D1C, after)
        self.assertIn(Q1C, after)
        self.assertIn("Card Modified Date: 2026-10-14", after)
        self.assertNotIn(S1, after)
        # nothing else changed: the Source Files line, the other questions and the tags are byte-identical
        for keep in ("- LiveJournal post `1` | livejournal | whole | x | source-uid:00000000-0000-0000-0000-000000000000", "2. Does the claim", "3. How does the thread end?"):
            self.assertIn(keep, after)

    def test_a_non_unique_original_is_refused(self):
        dup = CARD.replace(S1, S1 + " " + S1)  # the same sentence twice in the Summary
        with self.assertRaises(ValueError):
            hca.apply_to_text(dup, self.edits()[:1], "2026-10-14")

    def test_idempotent_run_on_files(self):
        plan = {"c1": {"path": "Essays/X/A.md", "status": "change", "edits": self.edits()},
                "c2": {"path": "Essays/X/B.md", "status": "needs_desktop_review", "edits": self.edits()},
                "c3": {"path": "Essays/X/C.md", "status": "no-change", "edits": []}}
        with tempfile.TemporaryDirectory() as d:
            cat, back = Path(d) / "cat", Path(d) / "back"
            for n in "ABC":
                (cat / "Essays/X").mkdir(parents=True, exist_ok=True)
                (cat / f"Essays/X/{n}.md").write_text(CARD, encoding="utf-8")
            changed, _ = hca.run(plan, cat, apply=True, today="2026-10-14", backup=back, out=lambda *_: None)
            self.assertEqual([p for p, _n in changed], ["Essays/X/A.md"])  # the review-list card is NOT touched without approval
            self.assertEqual((cat / "Essays/X/B.md").read_text(encoding="utf-8"), CARD)
            self.assertEqual((back / "Essays/X/A.md").read_text(encoding="utf-8"), CARD)  # backed up first
            again, skipped = hca.run(plan, cat, apply=True, today="2026-10-15", backup=back, out=lambda *_: None)
            self.assertEqual((again, skipped), ([], ["Essays/X/A.md"]))  # idempotent: a second run changes nothing
            self.assertIn("Card Modified Date: 2026-10-14", (cat / "Essays/X/A.md").read_text(encoding="utf-8"))
            approved, _ = hca.run(plan, cat, approve={"c2"}, apply=True, today="2026-10-14", backup=back, out=lambda *_: None)
            self.assertEqual([p for p, _n in approved], ["Essays/X/B.md"])
            ex, _ = hca.run({"c1": {"path": "Essays/X/Z.md", "status": "change", "edits": self.edits()}}, cat, exclude={"c1"}, out=lambda *_: None)
            self.assertEqual(ex, [])


class Plan(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(hcp.classify(CARD, "result: no-change")[0], "no-change")
        self.assertEqual(hcp.classify(CARD, resp(("summary", S1, S1C)))[0], "change")
        st, _p, fails = hcp.classify(CARD, resp(("summary", S1, "Carlos adds 7 things.")))
        self.assertEqual(st, "needs_desktop_review")
        self.assertTrue(fails)

    def test_random_sample_is_reproducible(self):
        items = [f"c{i}|1" for i in range(40)]
        self.assertEqual(hcp.draw_random(items), hcp.draw_random(list(reversed(items))))
        self.assertEqual(len(hcp.draw_random(items)), 10)


if __name__ == "__main__":
    unittest.main()


class Possessive(unittest.TestCase):
    def test_carlos_possessive_is_not_a_new_name(self):
        _p, fails = check(resp(("summary", S1, S1C.replace("Carlos, in comments under his handle paladincub21,", "Carlos's comments, under paladincub21,"))))
        self.assertEqual(fails, [])


class SentenceStart(unittest.TestCase):
    def test_a_capitalized_word_that_only_starts_a_sentence_is_not_a_name(self):
        _p, fails = check(resp(("description", D1, "In his own thread, Carlos says \"tunes last longer than names\" and lists 3 covers.")))
        self.assertEqual(fails, [])
        _p, fails = check(resp(("description", D1, "Later Carlos, with Madonna, says \"tunes last longer than names\" and lists 3 covers.")))
        self.assertTrue(any("Madonna" in f for f in fails))
        _p, fails = check(resp(("question_1", Q1, "1. Why does the thread end quietly?")))
        self.assertEqual(fails, [])


class Guards(unittest.TestCase):
    def test_guard_edit(self):
        self.assertTrue(hc.guard_edit("She lacks the number.", "She lacks Carlos's phone number."))
        self.assertTrue(hc.guard_edit("Carlos replies.", "Carlos replies to Carlos and thanks Carlos."))
        self.assertEqual(hc.guard_edit("The commenter paladincub21 laughs.", "Carlos, under paladincub21, laughs."), [])

    def test_apply_refuses_a_guarded_edit(self):
        edits = [{"n": 1, "section": "summary", "original": S1, "corrected": S1C.replace("Carlos, in comments", "Carlos's phone number, in comments")}]
        plan = {"c1": {"path": "Essays/X/A.md", "status": "change", "edits": edits}}
        with tempfile.TemporaryDirectory() as d:
            cat = Path(d) / "cat"
            (cat / "Essays/X").mkdir(parents=True)
            (cat / "Essays/X/A.md").write_text(CARD, encoding="utf-8")
            changed, skipped = hca.run(plan, cat, apply=True, today="2026-10-14", backup=Path(d) / "b", out=lambda *_: None)
            self.assertEqual((changed, skipped), ([], ["Essays/X/A.md"]))
            self.assertEqual((cat / "Essays/X/A.md").read_text(encoding="utf-8"), CARD)

    def test_the_edit_cap_can_be_raised_for_one_card(self):
        many = resp(*[("summary", S1, S1C)] * 8)
        self.assertTrue(any("at most 6" in p for p in hc.parse_response(many)["problems"]))
        self.assertFalse(any("at most" in p for p in hc.parse_response(many, max_edits=8)["problems"]))
        self.assertEqual(hcp.classify(CARD, "result: no-change", max_edits=8)[0], "no-change")

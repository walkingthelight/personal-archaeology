"""Tests for the vlog resonance pass: span location, same-day hold, message shape, quote verification."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
from pa.passes import resonance_quotes as rq  # noqa: E402
from pa.passes import vlog_resonance as vr  # noqa: E402
import vlog_resonance_build_requests as b  # noqa: E402

T = "Intro words.\nI think\nthat saying no with reasons\ninvites an argument. More later.\nTail."


def test_locate_span_whitespace_and_case():
    assert vr.locate_span(T, "i think that saying", "invites an argument.") == \
        "I think\nthat saying no with reasons\ninvites an argument."


def test_locate_span_missing_anchor():
    assert vr.locate_span(T, "nonexistent start", "argument.") is None
    assert vr.locate_span(T, "I think", "never appears") is None
    assert vr.locate_span(T, "", "argument.") is None


def test_card_key_detection():
    assert vr.is_card_key("Essays/Relationships/Some Card.md")
    assert not vr.is_card_key("6a7dc99f-fef9-4408-8e3a-2db41db07837#p3")


def test_custom_id_is_order_independent_and_distinct():
    assert b.custom_id_for("a#p1", "b#p2") == b.custom_id_for("b#p2", "a#p1")
    assert b.custom_id_for("a#p1", "b#p2") != b.custom_id_for("a#p1", "b#p3")


class FakeCorpus:
    def __init__(self, dates, missing=()):
        self.dates, self.missing = dates, set(missing)

    def card_date(self, uid):
        return self.dates.get(uid)

    def texts(self, key):
        return None if key in self.missing else (f"===PASSAGE:{key}===\ntext {key}\n", f"text {key}")


def test_same_day_part_pairs_held_and_unlocatable_held():
    c = FakeCorpus({"u1": "2022.01.01", "u2": "2022.01.01", "u3": "2022.02.02"}, missing=["u3#p1"])
    pairs = [{"kind": "part-part", "a": "u1#p1", "b": "u2#p1", "sim": 0.9},
             {"kind": "part-part", "a": "u1#p2", "b": "u3#p2", "sim": 0.8},
             {"kind": "part-part", "a": "u2#p2", "b": "u3#p1", "sim": 0.8},
             {"kind": "part-card", "a": "u1#p3", "b": "Essays/X.md", "sim": 0.7}]
    reqs, man, held = b.build(pairs, c, "SYSTEM EVIDENCE REQUIREMENT")
    assert {h["reason"] for h in held} == {"same-day", "span-not-found"} and len(held) == 2
    assert len(reqs) == len(man) == 2
    sysblock = reqs[0]["params"]["system"][0]
    assert sysblock["cache_control"] == {"type": "ephemeral"} and sysblock["text"].startswith("SYSTEM")


def test_passage_quote_verifies_against_sent_text():
    sent = "Every time I give a reason, I hand them something to argue with, so I'm done giving reasons."
    other = "She never rushed in to explain or soften it afterward, and the silence only worked that way."
    c = rq.classify("Every time I give a reason, I hand them something to argue with", "She never rushed in to explain or soften it afterward", sent, other)
    assert c["classification"] == "verified"


def test_pilot_is_deterministic_subset():
    man = {f"c{i}": {"similarity_band": "0.75-0.80" if i % 2 else "0.65-0.75"} for i in range(200)}
    p1, p2 = b.pilot_ids(man, n=20), b.pilot_ids(man, n=20)
    assert p1 == p2 and set(p1) <= set(man) and len(p1) == 20


import unittest  # noqa: E402


class VlogResonanceTests(unittest.TestCase):
    pass


for _name, _fn in list(globals().items()):
    if _name.startswith("test_") and callable(_fn):
        setattr(VlogResonanceTests, _name, lambda self, f=_fn: f())

if __name__ == "__main__":
    unittest.main()


import vlog_resonance_registry as reg  # noqa: E402


class RegistryRules(unittest.TestCase):
    A = "Every time I give a reason, I hand them something to argue with, so I am done."
    B = "Her silence only worked because she never rushed in to explain or soften it afterward."

    def rec(self, cls, conf, qa=None, qb=None):
        return {"classification": cls, "confidence": conf, "quote_a": qa or self.A, "quote_b": qb or self.B}

    def test_kept(self):
        self.assertEqual(reg.decide(self.rec("verified", "medium"), [self.A, self.B], False)[0], "kept")

    def test_low_confidence_held(self):
        self.assertEqual(reg.decide(self.rec("verified", "low"), [self.A, self.B], False)[:2], ("held", "low-confidence"))

    def test_same_source_held(self):
        self.assertEqual(reg.decide(self.rec("verified", "high"), [self.A, self.B], True)[:2], ("held", "same-source"))

    def test_swapped_quotes_are_repaired(self):
        r = self.rec("quotes-swapped", "high", qa=self.B, qb=self.A)   # model put the quotes in the wrong order
        status, _, qa, qb, repaired = reg.decide(r, [self.A, self.B], False)
        self.assertEqual((status, qa, qb, repaired), ("kept", self.A, self.B, "swapped-quotes"))

    def test_near_identical_quotes_kept_as_recurs(self):
        r = self.rec("verified", "high", qa=self.A, qb=self.A.replace("done", "finished"))
        self.assertEqual(reg.decide(r, [self.A, self.A], False)[:2], ("kept", "near-identical"))

    def test_length_within_double_is_accepted(self):
        long_a = " ".join(["word"] * 66)
        r = self.rec("invalid-length", "medium", qa=long_a, qb=self.B)
        status, _, _, _, repaired = reg.decide(r, [long_a, self.B], False)
        self.assertEqual((status, repaired), ("kept", "length-accepted"))

    def test_length_far_beyond_is_held(self):
        r = self.rec("invalid-length", "medium", qa=" ".join(["word"] * 150), qb=self.B)
        self.assertEqual(reg.decide(r, ["x", self.B], False)[:2], ("held", "quote-failure:invalid-length"))

    def test_manual_override_must_verify(self):
        with self.assertRaises(SystemExit):
            reg.apply_override({}, [self.A, self.B], {"quote_a": "not in the text at all, none of it is there", "quote_b": self.B})
        out = reg.apply_override({"quote_a": "x"}, [self.A, self.B], {"quote_a": self.A, "quote_b": self.B})
        self.assertEqual(out["classification"], "verified")

    def test_other_quote_failures_stay_out(self):
        r = self.rec("quote-unverified", "high", qa="Nothing like this sentence appears anywhere in the first text at all.",
                     qb="Nor does this one appear anywhere in the second text, not even close to it.")
        self.assertEqual(reg.decide(r, [self.A, self.B], False)[:2], ("held", "quote-failure:quote-unverified"))


import vlog_resonance_write_cards as wc  # noqa: E402

CARD = "Category: Journaling\nCard Modified Date: 2026-11-29\n\n# T\n\n## Resonance\nNot yet run.\n\n## Source Files\n- x\n"


class ResonanceSection(unittest.TestCase):
    def test_no_links_text(self):
        out = wc.apply_section(CARD, wc.render([]), "2026-11-30")
        self.assertIn("No resonance found", out)
        self.assertIn("Card Modified Date: 2026-11-30", out)
        self.assertTrue(out.endswith("## Source Files\n- x\n"))

    def test_idempotent(self):
        link = [{"relation": "recurs", "part": 2, "confidence": "high", "sim": .8, "mechanism": "m", "mine": "a", "theirs": "b",
                 "other_name": "2022.01.01 Other", "other_part": 3}]
        once = wc.apply_section(CARD, wc.render(link), "2026-11-30")
        self.assertEqual(wc.apply_section(once, wc.render(link), "2026-11-30"), once)
        self.assertIn("Recurs in other vlogs", once)
        self.assertIn("(Part 3)", once)

    def test_missing_section_raises(self):
        with self.assertRaises(ValueError):
            wc.apply_section("# T\n", "x", "2026-11-30")

    def test_links_by_card_views_each_side(self):
        rows = [{"status": "kept", "relation": "recurs", "members": ["u1#p1", "u2#p4"], "quote_a": "qa", "quote_b": "qb",
                 "similarity": .8, "confidence": "medium", "shared_mechanism": "m"}]
        out = wc.links_by_card(rows, {"u1": "2022/x/2022.01.01 A.md", "u2": "2022/x/2022.02.02 B.md"})
        self.assertEqual((out["u1"][0]["mine"], out["u1"][0]["theirs"], out["u1"][0]["other_part"]), ("qa", "qb", 4))
        self.assertEqual((out["u2"][0]["mine"], out["u2"][0]["theirs"], out["u2"][0]["other_name"]), ("qb", "qa", "2022.01.01 A"))


class IdeasSection(unittest.TestCase):
    def test_ideas_section_added_replaced_and_removed(self):
        ideas = wc.render_ideas([("Essays/X/Idea One.md", [3, 2])])
        self.assertIn("matches this entry's Parts 2, 3", ideas)
        once = wc.apply_section(CARD, wc.render([]), "2026-11-30", ideas)
        self.assertLess(once.index("## Ideas From This Entry"), once.index("## Resonance"))
        again = wc.apply_section(once, wc.render([]), "2026-11-30", ideas)
        self.assertEqual(once, again)
        gone = wc.apply_section(once, wc.render([]), "2026-11-30", "")
        self.assertNotIn("Ideas From This Entry", gone)

    def test_no_ideas_renders_nothing(self):
        self.assertEqual(wc.render_ideas([]), "")


class RenderGroups(unittest.TestCase):
    def test_every_relation_group_renders(self):
        base = {"part": 1, "confidence": "high", "sim": .8, "mechanism": "m", "mine": "a", "theirs": "b"}
        links = [dict(base, relation="resonates", other_name="Idea", other_path="Essays/Idea.md"),
                 dict(base, relation="recurs", other_name="2022.01.01 V", other_part=2),
                 dict(base, relation="recurs", other_name="Idea Two", other_path="Essays/Idea Two.md")]
        out = wc.render(links)
        for head in ("### Resonates with idea cards", "### Recurs in other vlogs", "### Language recurs in idea cards"):
            self.assertIn(head, out)
        self.assertEqual(out.count("  - Shared claim:"), 3)


class ManualIdeas(unittest.TestCase):
    def test_note_shown(self):
        out = wc.render_ideas([("Essays/X/Idea.md", [2], "added by hand")])
        self.assertIn("matches this entry's Part 2 (added by hand)", out)


class SnapAndIdentical(unittest.TestCase):
    TEXT_A = "So I told him that the whole thing has nothing to do with Scott's qualities or his personality at all, honestly."
    TEXT_B = "Her silence only worked because she never rushed in to explain or soften it afterward."

    def test_altered_quote_is_replaced_by_the_text(self):
        model = "it has nothing to do with Scott's qualities or his personality at all, honestly."   # 'it' for 'the whole thing'
        fixed = reg.try_snap(model, self.TEXT_B, [self.TEXT_A, self.TEXT_B])
        self.assertIsNotNone(fixed)
        self.assertTrue(rq.contains(self.TEXT_A, fixed[0]))

    def test_negation_change_is_not_snapped(self):
        model = "So I told him that the whole thing has something to do with Scott's qualities or his personality at all, honestly."
        text = self.TEXT_A.replace("has nothing", "has not anything")
        self.assertIsNone(reg.snap_quote(model.replace("something", "nothing"), text.replace("nothing", "something")))

    def test_identical_quote_present_in_both_texts_is_kept_as_recurs(self):
        r = {"classification": "identical-quotes", "confidence": "high", "quote_a": self.TEXT_B, "quote_b": self.TEXT_B}
        self.assertEqual(reg.decide(r, [self.TEXT_B, self.TEXT_B], False)[:2], ("kept", "near-identical"))

    def test_identical_quote_missing_from_one_text_shows_marker_on_that_side(self):
        r = {"classification": "identical-quotes", "confidence": "high", "quote_a": self.TEXT_B, "quote_b": self.TEXT_B}
        status, _, qa, qb, repaired = reg.decide(r, [self.TEXT_A, self.TEXT_B], False)
        self.assertEqual((status, qa, qb, repaired), ("kept", "[Quote Not Found]", self.TEXT_B, "quote-not-found"))


class QuoteNotFound(unittest.TestCase):
    A = "Every time I give a reason, I hand them something to argue with, so I am done."
    B = "Her silence only worked because she never rushed in to explain or soften it afterward."

    def test_one_missing_side_shows_marker_and_is_kept(self):
        r = {"classification": "quote-unverified", "confidence": "medium", "quote_a": self.A,
             "quote_b": "A sentence that appears nowhere in the second text whatsoever, not even close."}
        status, reason, qa, qb, repaired = reg.decide(r, [self.A, self.B], False)
        self.assertEqual((status, qa, qb, repaired), ("kept", self.A, "[Quote Not Found]", "quote-not-found"))

    def test_both_missing_stays_held(self):
        r = {"classification": "quote-unverified", "confidence": "high", "quote_a": "Nothing here matches the first text at all, truly.",
             "quote_b": "Nothing here matches the second text at all either, truly."}
        self.assertEqual(reg.decide(r, [self.A, self.B], False)[:2], ("held", "quote-failure:quote-unverified"))

    def test_marker_renders_without_quotation_marks(self):
        self.assertEqual(wc.q("[Quote Not Found]"), "[Quote Not Found]")
        self.assertEqual(wc.q("hi there"), '"hi there"')

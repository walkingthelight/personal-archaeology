"""Tests for the vlog Idea-card pass: parsing, checks against the transcript, snapping, pointers and pilot selection."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
from pa.passes import vlog_idea as vi  # noqa: E402
import vlog_idea_build_requests as b  # noqa: E402

T = ("So here's a thing I noticed today about saying no. Every time I give a reason, I hand them something to argue with. "
     "I don't know if that's kindness or just fear, honestly, and that is where I will leave it for tonight.")


def block(n=1, **kw):
    f = {"idea_type": "essay-worthy", "category": "Essays", "subfolder": "Self & Psychology", "title": "Why Giving Reasons Weakens a No",
         "summary": "An essay arguing that reasons weaken a no.",
         "detailed_description": 'Carlos notes "Every time I give a reason, I hand them something to argue with" and wonders about fear.',
         "open_question_1": "q1?", "open_question_2": "q2?", "open_question_3": "q3?", "open_question_4": "q4?", "open_question_5": "q5?",
         "source_start": "So here's a thing I noticed today about saying no",
         "source_end": "I don't know if that's kindness or just fear, honestly", "confidence": "high"}
    f.update(kw)
    return f"===CARD:{n}===\n" + "\n".join(f"{k}: {v}" for k, v in f.items()) + "\n"


class Idea(unittest.TestCase):
    def test_parse_card_and_no_card(self):
        rec, probs = vi.parse(block())
        self.assertEqual((len(rec["cards"]), probs), (1, []))
        rec, probs = vi.parse("===NO CARD===\nreason: venting only\n")
        self.assertEqual((rec["cards"], rec["no_card_reason"], probs), ([], "venting only", []))
        self.assertIsNone(vi.parse("no blocks here")[0])

    def test_parse_flags_missing_field_and_too_many(self):
        rec, probs = vi.parse(block().replace("open_question_3: q3?\n", ""))
        self.assertTrue(any("missing" in p for p in probs))
        rec, probs = vi.parse("".join(block(i) for i in range(1, 7)))       # no card limit: six cards are fine
        self.assertEqual((len(rec["cards"]), probs), (6, []))

    def test_clean_card_passes(self):
        card = vi.parse(block())[0]["cards"][0]
        self.assertEqual(vi.check_card(card, T), [])

    def test_bad_category_subfolder_and_anchor(self):
        card = vi.parse(block(category="Poems", source_end="not in the transcript at all, none of these words"))[0]["cards"][0]
        problems = vi.check_card(card, T)
        self.assertTrue(any("unknown category" in p for p in problems))
        self.assertTrue(any("source_end not found" in p for p in problems))
        card = vi.parse(block(subfolder="Made Up Folder"))[0]["cards"][0]
        self.assertTrue(any("subfolder" in p for p in vi.check_card(card, T)))
        self.assertEqual(vi.check_card(vi.parse(block(subfolder="NEW: Spoken Aphorisms"))[0]["cards"][0], T), [])

    def test_altered_quote_is_snapped_then_passes(self):
        d = 'Carlos notes "Every time I gave a reason, I hand them something to argue with" and wonders.'
        card = vi.parse(block(detailed_description=d))[0]["cards"][0]
        self.assertTrue(vi.check_card(card, T))            # the altered quote fails as written
        self.assertGreater(vi.snap_card(card, T), 0)
        self.assertEqual(vi.check_card(card, T), [])

    def test_invented_quote_is_unquoted_and_short_anchor_extended(self):
        d = 'Carlos finds "a certain authenticity" in it and says "Every time I give a reason, I hand them something to argue with".'
        card = vi.parse(block(detailed_description=d, source_start="So here's a thing"))[0]["cards"][0]
        vi.snap_card(card, T)
        self.assertNotIn('"a certain authenticity"', card["detailed_description"])
        self.assertIn("a certain authenticity", card["detailed_description"])
        self.assertEqual(card["unquoted_spans"], 1)
        self.assertEqual(card["source_start"], "So here's a thing I noticed")
        self.assertEqual(vi.check_card(card, T), [])

    def test_pointers_leave_out_talking_and_keep_proto_essay_and_theatrical(self):
        rec = {"idea_types": ["essay-worthy", "monologue: talking", "proto-essay", "monologue: theatrical"],
               "idea_quotes": {"essay-worthy": "a", "monologue: talking": "b", "proto-essay": "c", "monologue: theatrical": "d"}, "idea_note": ""}
        msg = b.user_message("2022-01-01 10:00", "text", rec, [])
        self.assertIn('- essay-worthy: "a"', msg)
        self.assertIn('- proto-essay: "c"', msg)
        self.assertIn('- monologue: theatrical: "d"', msg)
        self.assertNotIn("monologue: talking", msg)
        self.assertEqual(vi.entry_of(msg), "text")

    def test_pilot_is_deterministic_subset(self):
        man = {f"c{i}": {"idea_types": ["essay-worthy"], "words": 500, "idea_confidence": "clear" if i % 2 else "uncertain"} for i in range(40)}
        a, c = b.pilot_ids(man), b.pilot_ids(man)
        self.assertEqual(a, c)
        self.assertTrue(set(a) <= set(man))


if __name__ == "__main__":
    unittest.main()


class TheatricalMonologue(unittest.TestCase):
    def test_theatrical_monologue_is_a_fiction_card_in_its_own_subfolder(self):
        card = vi.parse(block(idea_type="monologue: theatrical", category="Fiction", subfolder="Theatrical Monologue"))[0]["cards"][0]
        self.assertEqual(vi.check_card(card, T), [])


class TrailingNote(unittest.TestCase):
    def test_note_after_confidence_is_kept_aside(self):
        rec, probs = vi.parse(block(confidence='medium\n\nNote on the span: it runs "long".'))
        c = rec["cards"][0]
        self.assertEqual((c["confidence"], probs), ("medium", []))
        self.assertIn("Note on the span", c["trailing_note"])


class Tidy(unittest.TestCase):
    def test_subfolder_typo_is_corrected(self):
        c = vi.parse(block(category="Odds and Ends", subfolder="Proto-Estays"))[0]["cards"][0]
        self.assertEqual((c["subfolder"], c["subfolder_was"]), ("Proto-Essays", "Proto-Estays"))

    def test_cards_plus_no_card_note_is_not_a_problem(self):
        rec, probs = vi.parse(block() + "\n===NO CARD===\nreason: the sung part is not his\n")
        self.assertEqual((len(rec["cards"]), rec["no_card_reason"], probs), (1, None, []))
        self.assertIn("sung part", rec["left_out_note"])

    def test_doubtful_authorship_lyrics_are_held(self):
        c = vi.parse(block(idea_type="poetry-lyrics", detailed_description="The transcript does not say whether the lyrics are his own."))[0]["cards"][0]
        self.assertTrue(vi.authorship_doubtful(c))
        self.assertFalse(vi.authorship_doubtful({**c, "idea_type": "essay-worthy"}))

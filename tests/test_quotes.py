"""Direct tests of the shared anti-fabrication quote checker (pa/batch/quotes.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pa.batch.quotes import normalize_for_match, quote_postcheck, quoted_segments, verify_quotes  # noqa: E402

SRC = 'He said "I never wanted the money at all" and left.\nline one of the song\nline two of the song'


class Quotes(unittest.TestCase):
    def test_verbatim_quote_passes(self):
        self.assertEqual(verify_quotes('He said "I never wanted the money at all".', SRC), [])

    def test_altered_quote_is_flagged(self):
        p = verify_quotes('He said "I never wanted the cash at all".', SRC)
        self.assertEqual(len(p), 1)
        self.assertIn("quote not found verbatim in source", p[0])

    def test_match_ignores_case_and_quote_style(self):
        self.assertEqual(verify_quotes('"I NEVER WANTED THE MONEY AT ALL,"', SRC), [])
        self.assertEqual(verify_quotes('"I never wanted the \'money\' at all"', SRC), [])

    def test_ellipsis_splits_into_separately_checked_segments(self):
        self.assertEqual(quoted_segments('"never wanted the ... money at all"'), ["never wanted the", "money at all"])
        self.assertEqual(verify_quotes('"I never wanted ... money at all"', SRC), [])
        self.assertEqual(len(verify_quotes('"I never wanted ... bananas at all"', SRC)), 1)

    def test_slash_with_spaces_is_a_line_break(self):
        self.assertEqual(verify_quotes('"line one of the song / line two of the song"', SRC), [])
        self.assertEqual(normalize_for_match("he/she"), "he/she")

    def test_short_spans_are_not_checked(self):
        self.assertEqual(quoted_segments('He said "hi you" twice'), [])
        self.assertEqual(quoted_segments('He said "hi there" twice'), ["hi there"])  # 8 chars is the minimum checked

    def test_only_ascii_double_quotes_define_spans(self):
        self.assertEqual(quoted_segments("He said “I invented this sentence entirely”"), [])

    def test_missing_source_is_a_problem_not_a_pass(self):
        check = quote_postcheck("detailed_description")
        self.assertEqual(check("id1", {"detailed_description": 'x "a long enough quote"'}, {}),
                         ["source text not found for detailed_description quote verification"])

    # A bare double quote inside the quoted source (an inch mark) used to flip every later pairing,
    # so the model's own prose got checked as if it were a quote.
    INCH_SRC = "The rule: 6'1 170lb guys with 32\" waists can not have a fat ass. Then he moved on to other things entirely."

    def test_inch_mark_inside_a_quote_does_not_misalign_pairing(self):
        text = 'He opens with "6\'1 170lb guys with 32" waists can not have a \'fat ass\'" and then moves on to a big list of other things.'
        self.assertEqual(verify_quotes(text, self.INCH_SRC), [])

    def test_a_real_misquote_next_to_an_inch_mark_is_still_flagged(self):
        text = 'He opens with "6\'1 170lb guys with 32" waists can not have a \'fat ass\'" and says "he moved on to unrelated things entirely".'
        problems = verify_quotes(text, self.INCH_SRC)
        self.assertEqual(len(problems), 1)
        self.assertIn("unrelated things entirely", problems[0])

    def test_realignment_never_adds_flags_on_clean_or_misquoted_text(self):
        src = "the Parade book bought for Jeff and a candle and a frame"
        clean = 'the "Parade" book bought "for Jeff, not for me" and "a candle"'
        problems = verify_quotes(clean, src)
        self.assertEqual(len(problems), 1)   # not stretched across ordinary quote marks, so not hidden
        self.assertIn("for Jeff, not for me", problems[0])


if __name__ == "__main__":
    unittest.main()

"""Mechanical OhLife describer: only Carlos's own words are counted; quoted prompts and forwards are cut."""
import sys
import unittest
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ohlife_describe_entries as o  # noqa: E402


def msg(subject, body, date="Thu, 11 Sep 2014 11:53:21 -0500"):
    m = EmailMessage()
    m["Subject"], m["Date"], m["From"] = subject, date, "Carlos <someone@example.com>"
    m.set_content(body)
    return m


class Describe(unittest.TestCase):
    def test_own_text_cut_before_quoted_prompt(self):
        body = "one two three\n\nfour five\n\nOn Wed, Aug 6, 2014 at 7:16 PM, OhLife <x@y.com>\nwrote:\n\n> Just reply to this email\n> more prompt words here"
        f, d = o.describe(msg("Re: It's Tuesday, Sep 9 - How did your day go?", body))
        self.assertEqual((f["word_count"], f["paragraphs"], f["quoted_or_forwarded_text_cut"]), (5, 2, True))
        self.assertEqual(f["diary_day"], "2014-09-09")
        self.assertIn("for 2014-09-09, sent 2 days later", d)

    def test_year_chosen_by_weekday_and_forward(self):
        # Tuesday, Dec 31 is 2013; the reply was sent in January 2014
        f, d = o.describe(msg("Fwd: It's Tuesday, Dec 31 - How did your day go?", "my words\n\n---------- Forwarded message ----------\nother words", "Fri, 03 Jan 2014 10:00:00 -0600"))
        self.assertEqual(f["diary_day"], "2013-12-31")
        self.assertTrue(f["forwarded"])
        self.assertEqual(f["word_count"], 2)
        self.assertIn("Forwarded OhLife message", d)

    def test_no_sender_address_in_output(self):
        f, d = o.describe(msg("Re: Let's write your first OhLife entry", "hello"))
        self.assertTrue(f["first_entry_prompt"])
        self.assertNotIn("example.com", str(f) + d)


if __name__ == "__main__":
    unittest.main()

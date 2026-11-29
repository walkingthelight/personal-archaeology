"""Mechanical LiveJournal post describer: deterministic descriptions from export structure."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lj_describe_posts as d  # noqa: E402


def post(**kw):
    base = {"id": "1", "date": "2005-01-02 10:00:00", "eventtime": "2005-01-02 09:00:00", "subject": "",
            "raw_html": "", "plain_text": "", "security": "public", "allowmask": "0",
            "current_music": "", "current_mood": "", "tags": []}
    base.update(kw)
    return base


class Describe(unittest.TestCase):
    def test_date_subject_counts_as_untitled(self):
        f, desc = d.describe(post(subject="2005-01-02 10:00:00", plain_text="hi there"))
        self.assertTrue(f["untitled"])
        self.assertTrue(desc.startswith("Untitled post, with text"))

    def test_html_features_and_domains(self):
        html = '<img src="a.jpg"><a href="https://www.flickr.com/x?y=1">p</a><lj-cut text="s">z</lj-cut>'
        f, desc = d.describe(post(subject="T", raw_html=html, plain_text="w"))
        self.assertEqual((f["images"], f["links"], f["lj_cuts"]), (1, 1, 1))
        self.assertEqual(f["link_domains"], ["flickr.com"])
        self.assertNotIn("y=1", desc)

    def test_security_mood_music_sweep_comments(self):
        f, desc = d.describe(post(subject="T", security="usemask", current_mood="blah", current_music="Song",
                                  dont_bother_reasons=["photo_link_dump"]), (3, 1, 1, 1))
        for want in ("not public", 'mood "blah"', 'music "Song"', "photo or link dump",
                     "3 comments (1 by Carlos, 1 by others, 1 author unknown)", "no text"):
            self.assertIn(want, desc)

    def test_event_time_gap_and_determinism(self):
        p = post(subject="T", eventtime="2005-01-09 10:00:00")
        self.assertEqual(d.describe(p)[0]["event_vs_posted_days"], 7)
        self.assertIn("7 days after post time", d.describe(p)[1])
        self.assertEqual(d.describe(p), d.describe(p))


if __name__ == "__main__":
    unittest.main()

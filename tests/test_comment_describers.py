"""Describers for Carlos's own comments (LiveJournal, Facebook): other people's content is never used."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lj_describe_comments as lj  # noqa: E402
import facebook_describe_comments as fb  # noqa: E402


class LJ(unittest.TestCase):
    def test_reply_to_other_never_reads_other_content(self):
        c = {"jitemid": "1", "id": "2", "body": "thanks <a href='https://www.x.com/a'>l</a>", "author": "paladincub21",
             "state": "S", "date": "2005-01-01T00:00:00Z"}
        f, d = lj.describe(c, "My post", "other")
        self.assertEqual(f["reply_to"], "other")
        self.assertIn("Reply to another person's comment on his own post \"My post\"", d)
        self.assertIn("link to x.com", d)
        self.assertIn("screened", d)

    def test_untitled_toplevel_and_quote_flag(self):
        f, d = lj.describe({"jitemid": "1", "id": "2", "body": "> quoted line\nmine"}, None, None)
        self.assertTrue(f["contains_quoted_text"])
        self.assertIn("Top-level comment on his own untitled post", d)


class FB(unittest.TestCase):
    def test_other_post_comment_with_media(self):
        item = {"timestamp": 1, "title": "Carlos Deleon commented on Ann Lee's photo.",
                "data": [{"comment": {"comment": "nice", "author": "Carlos Deleon"}}],
                "attachments": [{"data": [{"media": {"uri": "a.jpg", "media_metadata": {"x": {"upload_ip": "9.9.9.9"}}}}]}]}
        f, d = fb.describe(item)
        self.assertEqual((f["target_kind"], f["target_owner"], f["target_type"]), ("other_post", "Ann Lee", "photo"))
        self.assertIn("Comment on Ann Lee's photo, with text. 1 photo", d)
        self.assertNotIn("9.9.9.9", str(f) + d)

    def test_reply_own_and_no_data(self):
        f, d = fb.describe({"timestamp": 1, "title": "Carlos Deleon replied to his own comment."})
        self.assertIn("Reply to his own comment, no text", d)
        self.assertIn("no comment data", d)


if __name__ == "__main__":
    unittest.main()

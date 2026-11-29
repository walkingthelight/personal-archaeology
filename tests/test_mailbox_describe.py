"""Mailbox describer: only Carlos's own sent mail; quoted and forwarded text is never counted as his."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mailbox_describe_messages as m  # noqa: E402


def row(**kw):
    base = {"subject": "Hi", "in_reply_to": "None", "body_text": "one two three", "to_addrs": "Greg <g@example.com>",
            "cc_addrs": "", "date": "2004-05-06T10:00:00-05:00"}
    base.update(kw)
    return base


class Describe(unittest.TestCase):
    def test_new_message_names_only(self):
        f, d = m.describe(row(), [])
        self.assertEqual((f["kind"], f["word_count"], f["recipient_names"]), ("new", 3, ["Greg"]))
        self.assertIn("to 1 recipient (Greg)", d)
        self.assertNotIn("example.com", str(f) + d)

    def test_reply_cuts_quote_and_subject_not_copied(self):
        body = "my reply here\n\nOn Mon, Jan 1, 2004, Jeff wrote:\n> his secret words\n"
        f, d = m.describe(row(subject="Re: Private subject line", body_text=body, in_reply_to="<a@b>"), [])
        self.assertEqual((f["kind"], f["word_count"], f["quoted_or_forwarded_text_cut"]), ("reply", 3, True))
        self.assertNotIn("Private subject", str(f) + d)

    def test_forward_original_message_cut_and_attachments(self):
        body = "fyi\n\n-----Original Message-----\nFrom: Someone\nSent: x\nlots of their words"
        f, d = m.describe(row(subject="FW: thing", body_text=body), [{"mime_type": "image/jpeg"}, {"mime_type": "image/jpeg"}])
        self.assertEqual((f["kind"], f["word_count"], f["attachments"]), ("forward", 1, 2))
        self.assertIn("2 attachments (image/jpeg)", d)

    def test_text_like_attachment_flagged(self):
        f, d = m.describe(row(), [{"mime_type": "application/rtf"}, {"mime_type": "image/jpeg"}])
        self.assertEqual((f["text_attachments"], f["worth_looking_at"]), (1, True))
        self.assertIn("worth looking at when cataloguing", d)
        f2, _ = m.describe(row(), [{"mime_type": "image/jpeg"}])
        self.assertFalse(f2["worth_looking_at"])

    def test_address_sets_do_not_overlap(self):
        self.assertFalse(m.CARLOS_ADDRESSES & m.AMBIGUOUS_ADDRESSES)


if __name__ == "__main__":
    unittest.main()

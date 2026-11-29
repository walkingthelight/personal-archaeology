"""Mechanical Google Keep note describer: deterministic descriptions from Takeout HTML structure."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gkeep_describe_notes as g  # noqa: E402


def doc(title="T", content="hello world", meta="", extra="", cls="note"):
    return (f'<html><head><style>.audio{{}}</style></head><body><div class="{cls}"><div class="heading">'
            f'<div class="meta-icons">{meta}</div>\nNov 7, 2023, 10:35:47&#8239;PM</div>\n'
            f'<div class="title">{title}</div>\n<div class="content">{content}</div>{extra}</div></body></html>')


class Describe(unittest.TestCase):
    def test_text_note_with_labels_and_date(self):
        extra = '\n<div class="chips"><span class="chip label"><span class="label-name">bryan</span> </span></div>'
        f, d = g.describe(doc(content="a<br><br>b &amp; c see https://www.x.com/p", extra=extra))
        self.assertEqual((f["heading_date"], f["heading_time"]), ("2023-11-07", "22:35"))
        self.assertEqual((f["kind"], f["labels"], f["link_domains"]), ("text", ["bryan"], ["x.com"]))
        self.assertIn('Note titled "T", with text', d)
        self.assertIn("labels: bryan", d)

    def test_checklist_audio_and_flags(self):
        content = ('<ul class="list"><li class="listitem"><span class="bullet">&#9744;</span> <span class="text">a</span> </li>'
                   '<li class="listitem checked"><span class="bullet">&#9745;</span> <span class="text">b</span> </li></ul>')
        extra = ('\n<div class="attachments"><ul><li><a class="audio" href="1665560174315.5.1.aac" download="x" type="audio/aac"></a></li></ul></div>')
        f, d = g.describe(doc(title="", content=content, meta='<span class="pinned" title="Note pinned"></span>', extra=extra, cls="note ORANGE"))
        self.assertEqual((f["list_items"], f["list_items_checked"], f["audio_attachments"]), (2, 1, 1))
        self.assertTrue(f["pinned"])
        self.assertIn("Untitled checklist", d)
        self.assertIn("2 items, 1 checked", d)
        self.assertIn("recorded 2022-10-12", d)
        self.assertIn("colour orange", d)

    def test_empty_trashed_note_deterministic(self):
        e = doc(content="", meta='<span class="trashed" title="Note trashed"></span>')
        f, d = g.describe(e)
        self.assertIn("no text", d)
        self.assertIn("trashed", d)
        self.assertEqual(g.describe(e), (f, d))


if __name__ == "__main__":
    unittest.main()

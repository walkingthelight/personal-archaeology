"""Mechanical Facebook post describer: deterministic descriptions from raw export structure."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import facebook_describe_posts as d  # noqa: E402


class Describe(unittest.TestCase):
    def test_photo_only_post(self):
        item = {"timestamp": 1, "title": "Carlos Deleon added a new photo.", "data": [{}],
                "tags": [{"name": "A B"}],
                "attachments": [{"data": [{"media": {"uri": "x/y.jpg", "title": "Mobile uploads",
                                                      "media_metadata": {"photo_metadata": {"exif_data": [{"upload_ip": "1.2.3.4"}]}}}}]}]}
        f, desc = d.describe(item)
        self.assertEqual(f["post_kind"], "photo_upload")
        self.assertEqual((f["photos"], f["has_text"]), (1, False))
        self.assertIn("1 photo", desc)
        self.assertIn("Mobile uploads", desc)
        self.assertIn("tagged A B", desc)
        self.assertNotIn("1.2.3.4", desc)
        self.assertNotIn("1.2.3.4", str(f))

    def test_link_reduced_to_domain(self):
        item = {"timestamp": 1, "title": "Carlos Deleon shared a link.",
                "attachments": [{"data": [{"external_context": {"url": "https://www.example.com/a?utm=1"}}]}]}
        f, desc = d.describe(item)
        self.assertEqual(f["link_domains"], ["example.com"])
        self.assertNotIn("utm", desc)

    def test_empty_status(self):
        f, desc = d.describe({"timestamp": 1, "title": "Carlos Deleon updated his status."})
        self.assertEqual(f["post_kind"], "status_update")
        self.assertIn("no attachments or tags", desc)

    def test_crosspost_and_text(self):
        f, desc = d.describe({"timestamp": 1, "title": "Shared from Instagram", "data": [{"post": "hello there"}]})
        self.assertEqual((f["post_kind"], f["via"], f["word_count"]), ("crosspost", "Instagram", 2))
        self.assertIn("with text", desc)

    def test_place_and_mojibake(self):
        item = {"timestamp": 1, "title": "Carlos Deleon was at CafÃ©.",
                "attachments": [{"data": [{"place": {"name": "CafÃ©", "address": "x"}}]}]}
        f, desc = d.describe(item)
        self.assertEqual(f["post_kind"], "check_in")
        self.assertIn("Café", desc)

    def test_deterministic(self):
        item = {"timestamp": 1, "title": "Carlos Deleon shared a memory.",
                "attachments": [{"data": [{"text": "5 Years Ago"}]}]}
        self.assertEqual(d.describe(item), d.describe(item))


if __name__ == "__main__":
    unittest.main()

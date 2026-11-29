"""Vlog summary-card writer: file location and name from title and date, and the card layout."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vlog_summary_write_cards as w  # noqa: E402

REC = {"title": "Why keys: voice, range, and ease?", "one_line": "He muses about keys.",
       "blocks": [{"summary": "Keys depend on voice.", "specifics": ["G flat"], "quotes": ["Use the key that works best for you."]}],
       "names": {"persons": [], "works": ["She Loves Me"]}, "location_and_metadata": [], "voice": "single_voice",
       "idea": True, "idea_types": ["essay-worthy"], "idea_quotes": {"essay-worthy": "keys are circumstantial"},
       "idea_confidence": "clear", "idea_note": ""}
ITEM = {"source_uid": "uid-1", "file": "Vlog/x.txt", "words": 25, "date": "2024-03-14 10:12",
        "prompt_version": "vlog-summary-v5", "problems": []}


class Location(unittest.TestCase):
    def test_dated_entry_goes_in_year_and_month_folder(self):
        self.assertEqual(w.card_location("Why keys", "2024-03-14 10:12"), ("2024/03_MARCH", "2024.03.14 Why keys"))

    def test_unsafe_characters_are_stripped_from_the_file_name_only(self):
        folder, stem = w.card_location("Why keys: voice, range, and ease?", "2024-03-14")
        self.assertEqual(stem, "2024.03.14 Why keys voice, range, and ease")

    def test_no_date_or_unknown_day_is_undated(self):
        self.assertEqual(w.card_location("A title", None), ("_undated", "undated A title"))
        self.assertEqual(w.card_location("A title", "2025-11-00"), ("_undated", "undated A title"))


class Render(unittest.TestCase):
    def test_header_and_source_files_line(self):
        text = w.render(REC, ITEM, "card-uid-1", "2026-11-29", "2026-11-29")
        lines = text.splitlines()
        self.assertEqual(lines[0], "Category: Journaling")
        self.assertIn("Card Type: Summary", lines)
        self.assertIn("Idea Date: 2024-03-14", lines)
        self.assertIn("Card UID: card-uid-1", lines)
        self.assertIn("Idea?: TRUE", lines)
        self.assertIn("# Why keys: voice, range, and ease?", lines)           # the title stays whole on the card
        self.assertIn("- `2024-03-14` | vlog_transcript | whole | Vlog transcript (validated), summarized in full | source-uid:uid-1", lines)
        self.assertIn("> Use the key that works best for you.", lines)
        self.assertIn("Not yet run.", lines)


if __name__ == "__main__":
    unittest.main()

"""Tests for names_apply_to_cards: Names-line fixes and moves, body fixes that skip quotes, safety filter, idempotent note."""
import sys
import unittest
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
import names_apply_to_cards as na  # noqa: E402

RULES = [("Persons", "Tupperman", "Tepperman"), ("any", "Maurice Crisis", "Marie's Crisis"), ("Persons", "Gala", "GALA")]
CARD = """Category: Journaling
Card Modified Date: 2026-11-29

# Matt Tupperman at the piano bar

## Detailed Summary
He met Tupperman at Maurice Crisis. "Tupperman said hi" is how he put it.

> Tupperman said hi to me at Maurice Crisis.

## Names
- Persons: Carlos, Tupperman, Gala
- Organizations: Sidetrack

## Resonance
- **X**
  - Here: "Tupperman again"
  - Shared claim: Tupperman repeats himself.

## Source Files
- `2022-01-01` | vlog_transcript | Tupperman
"""


class Apply(unittest.TestCase):
    def run_card(self):
        return na.process(CARD, RULES, {("Persons", "Gala"): "Organizations"})

    def test_names_lines_fixed_and_moved(self):
        text, changes, *_ = self.run_card()
        self.assertIn("- Persons: Carlos, Tepperman", text)
        self.assertIn("- Organizations: Sidetrack, GALA", text)
        self.assertNotIn("Gala", text.split("## Names")[1].split("## Resonance")[0])

    def test_body_fixed_but_quotes_title_here_and_sources_untouched(self):
        text, *_ = self.run_card()
        self.assertIn("He met Tepperman at Marie's Crisis.", text)
        self.assertIn("> Tupperman said hi to me at Maurice Crisis.", text)
        self.assertIn("# Matt Tupperman at the piano bar", text)
        self.assertIn('  - Here: "Tupperman again"', text)
        self.assertIn("  - Shared claim: Tepperman repeats himself.", text)
        self.assertIn("| Tupperman", text)

    def test_note_added_once_and_idempotent(self):
        text, changes, *_ = self.run_card()
        once = na.add_note(text, changes)
        twice_text, changes2, *_ = na.process(once, RULES, {("Persons", "Gala"): "Organizations"})
        self.assertEqual(once.count(na.NOTE_MARK), 1)
        self.assertEqual(twice_text.count(na.NOTE_MARK), 0)       # process drops the old note; add_note would re-add one
        self.assertFalse(changes2)

    def test_body_safety_filter(self):
        self.assertTrue(na.body_safe("Tupperman", "Tepperman"))
        self.assertFalse(na.body_safe("replay", "Replay"))              # lowercase / case only
        self.assertFalse(na.body_safe("Strange Loop", "A Strange Loop"))  # added article
        self.assertFalse(na.body_safe("Bryans", "Bryan's"))
        self.assertFalse(na.body_safe("Dr. E.", "Dr. E"))
        self.assertFalse(na.body_safe("Marie", "Marie's"))


if __name__ == "__main__":
    unittest.main()

"""pa/cardtext.py: Open Questions stripping equals the validated production function on every
live card; card parsing and sentence cutting behave on small cases."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "py scripts"))

from pa import cardtext, paths  # noqa: E402

CARD = """Category: Essays
Card UID: abc-123

# A Title

## Summary
Short summary.

## Detailed Description
First sentence. Second sentence. Third sentence is longer than the others.

## Source Files
- `x.md`

## Open Questions
1. One?
2. Two?
3. Three?
4. Four?
5. Five?
6. **Connection to Other:** note.
7. Another note.
"""


class CardText(unittest.TestCase):
    def test_parse(self):
        p = cardtext.parse_card(CARD)
        self.assertEqual(p["title"], "A Title")
        self.assertEqual(p["uid"], "abc-123")
        self.assertEqual(p["summary"], "Short summary.")
        self.assertEqual([n for n, _ in p["open_questions"]], [1, 2, 3, 4, 5, 6, 7])
        self.assertTrue(p["has_structure"])

    def test_compose_drops_oq_above_5_and_other_sections(self):
        t = cardtext.compose_card_text(cardtext.parse_card(CARD))
        self.assertIn("5. Five?", t)
        self.assertNotIn("6.", t)
        self.assertNotIn("Source Files", t)

    def test_strip_beyond(self):
        t = cardtext.strip_open_questions_beyond(CARD)
        self.assertIn("5. Five?", t)
        self.assertNotIn("Connection to Other", t)
        self.assertIn("Source Files", t)

    def test_cut_at_sentence(self):
        s = "First sentence. Second sentence. Third sentence is longer than the others."
        self.assertEqual(cardtext.cut_at_sentence(s, 1000), s)
        self.assertEqual(cardtext.cut_at_sentence(s, 40), "First sentence. Second sentence. [...]")

    def test_strip_equals_production_function_on_live_cards(self):
        from model_selection_test import strip_extra_open_questions as old
        cards = sorted([_p for _p in paths.CATALOG.rglob("*.md") if _p.relative_to(paths.CATALOG).parts[0] != "Journaling"])
        if not cards:
            self.skipTest("no live catalog")
        diffs = [c for c in cards if old(c.read_text(encoding="utf-8")) != cardtext.strip_open_questions_beyond(c.read_text(encoding="utf-8"))]
        self.assertEqual(diffs, [])


if __name__ == "__main__":
    unittest.main()

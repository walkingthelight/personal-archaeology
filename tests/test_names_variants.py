"""Tests for names_variants_csv: item splitting, comparison keys, curated + mechanical suggestions."""
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
import names_variants_csv as nv  # noqa: E402


def counts(**kw):
    c = {k: Counter() for k in nv.CATEGORIES}
    for cat, d in kw.items():
        c[cat].update(d)
    return c


class NamesVariants(unittest.TestCase):
    def test_split_keeps_commas_inside_parentheses(self):
        self.assertEqual(nv.split_items("Bryan, Boots (the dog, a pet), none, Mike"), ["Bryan", "Boots (the dog, a pet)", "Mike"])

    def test_key_ignores_case_punctuation_annotation(self):
        self.assertEqual(nv.key("Marie's Crisis"), nv.key("maries crisis"))
        self.assertEqual(nv.key("Boots (the dog)"), "boots")

    def test_curated_correction_and_group_preference(self):
        c = counts(Works={"Come on Eileen": 3, "Common Eileen": 1, "Come On Eileen": 1})
        entries = {("Works", "Common Eileen"): {"correct": "Come On Eileen", "confidence": "high", "basis": "x"},
                   ("Works", "Come on Eileen"): {"correct": "Come On Eileen", "confidence": "high", "basis": "x"}}
        s = nv.suggest(c, entries)
        self.assertEqual(s[("Works", "Common Eileen")][0], "Come On Eileen")
        self.assertNotIn(("Works", "Come On Eileen"), s)

    def test_any_category_entry_applies_everywhere(self):
        c = counts(Persons={"Maurice Crisis": 2}, Places={"Maurice Crisis": 1})
        e = {("any", "Maurice Crisis"): {"correct": "Marie's Crisis", "confidence": "high", "basis": "x"}}
        s = nv.suggest(c, e)
        self.assertEqual({k[0] for k in s}, {"Persons", "Places"})

    def test_case_variant_and_annotation_are_high(self):
        c = counts(Persons={"Poppy": 7, "poppy": 2, "Boots": 5, "Boots (the dog)": 1})
        s = nv.suggest(c, {})
        self.assertEqual(s[("Persons", "poppy")][:2], ("Poppy", "high"))
        self.assertEqual(s[("Persons", "Boots (the dog)")][:2], ("Boots", "high"))

    def test_multiword_near_match_is_medium(self):
        c = counts(Persons={"Mike Boschert": 5, "Mike Boschard": 1})
        self.assertEqual(nv.suggest(c, {})[("Persons", "Mike Boschard")][:2], ("Mike Boschert", "medium"))

    def test_single_word_first_names_are_not_fuzzy_matched(self):
        c = counts(Persons={"Jesse": 9, "Jesus": 3})
        self.assertEqual(nv.suggest(c, {}), {})


if __name__ == "__main__":
    unittest.main()

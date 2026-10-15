"""Addendum 8 Part A (same_post_duplicate_check.py) on synthetic cards. No API calls; reads no live data."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("sp", ROOT / "py scripts" / "same_post_duplicate_check.py")
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)


def card(title, detail_header, source_lines):
    return (f"Category: Essays\nCard UID: x\n\n# {title}\n\n## Summary\nA summary.\n\n## Detailed Description\n{detail_header}\n\nMore text here.\n\n"
            f"## Source Files\n{source_lines}\n\n## Open Questions\n1. First?\n2. Second?\n3. Third?\n4. Fourth?\n5. Fifth?\n6. Sixth?\n")


UID = "bb4423df-ad18-5023-8c3a-ecbc37499355"


class Keys(unittest.TestCase):
    def test_source_files_lines(self):
        self.assertEqual(sp.line_keys("- LiveJournal post `910106` | livejournal | whole | x | source-uid:" + UID),
                         {"lj:910106", "su:" + UID})
        self.assertEqual(sp.line_keys("- LiveJournal post `345520` (+ author comments `1653`) | livejournal | whole | x"), {"lj:345520"})
        self.assertEqual(sp.line_keys("- Day One `12DC614D58794E5EAD63D8E43A1CEC4D` | dayone | whole | x"), {"do:12DC614D58794E5EAD63D8E43A1CEC4D"})
        self.assertEqual(sp.line_keys("- OhLife 2013-08-14 | ohlife | whole | x"), {"oh:2013-08-14"})
        self.assertIn("file:paladincub/covers.doc", sp.line_keys("- `paladincub/covers.doc` | writings | whole | x"))
        self.assertEqual(sp.line_keys("- LiveJournal 2003-02-28 | livejournal | whole | resolved — single LiveJournal post on 2003-02-28 (`180071`)"),
                         {"lj:180071"})

    def test_comment_maps_to_its_parent_post(self):
        k = sp.line_keys("- LiveJournal comment `4140` on post `540794` | livejournal | whole | x")
        self.assertIn("lj:540794", k)
        self.assertIn("ljc:540794:4140", k)

    def test_header_key_and_text_only(self):
        t = card("Old", "*Source: LiveJournal post `910106` (\"Covering\"), June 25, 2008.*", "- `paladincub/covers.doc` | writings | whole | x")
        src, hdr, tonly = sp.card_keys(t)
        self.assertEqual(hdr, {"lj:910106"})
        self.assertEqual(tonly, {"lj:910106"})  # named in the header, absent from Source Files
        t2 = card("New", "**Source material:** a LiveJournal post (06.26.2008, `910106`)", "- LiveJournal post `910106` | livejournal | whole | x")
        self.assertEqual(sp.card_keys(t2)[2], set())  # present in Source Files: not text-only

    def test_header_scan_stops_at_400_characters(self):
        t = card("Far", "x" * 450 + " LiveJournal post `111111`", "- Day One `AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA` | dayone | whole | x")
        self.assertEqual(sp.header_keys(t), set())


class PairRule(unittest.TestCase):
    def setUp(self):
        mk = lambda src, hdr=(): {"src": set(src), "hdr": set(hdr), "text_only": set(hdr) - set(src)}  # noqa: E731
        self.cards = {"a.md": mk({"lj:1"}), "b.md": mk({"lj:2"}, {"lj:1"}), "c.md": mk({"lj:3"}), "d.md": mk({"file:covers.doc"}),
                      "e.md": mk({"lj:9"})}

    def test_shared_post_key_text_only_side_recorded(self):
        pairs = sp.find_pairs(self.cards, {})
        self.assertEqual(set(pairs), {frozenset(("a.md", "b.md"))})
        self.assertEqual(pairs[frozenset(("a.md", "b.md"))]["text_only"], {"b.md": {"lj:1"}})

    def test_linked_writings_match(self):
        pairs = sp.find_pairs(self.cards, {"covers.doc": {"e.md": "step1b STRONG (emb 0.79)", "zzz.md": "x"}})
        e = pairs[frozenset(("d.md", "e.md"))]
        self.assertEqual(e["keys"], set())
        self.assertTrue(e["linked"])
        self.assertNotIn(frozenset(("d.md", "zzz.md")), pairs)  # not a live card

    def test_comment_keys_alone_do_not_match(self):
        mk = lambda src: {"src": set(src), "hdr": set(), "text_only": set()}  # noqa: E731
        pairs = sp.find_pairs({"x.md": mk({"ljc:1:5"}), "y.md": mk({"ljc:2:5"})}, {})
        self.assertEqual(pairs, {})


class StaleTitles(unittest.TestCase):
    def test_sections(self):
        t = card("Other", "Mentions Tunes Last Longer Than Names in prose.", "- x")
        t = t.replace("1. First?", "1. First about Tunes Last Longer Than Names?").replace("6. Sixth?", "6. Sixth about Tunes Last Longer Than Names?")
        sections = [s for s, _ in sp.title_occurrences(t, "Tunes Last Longer Than Names")]
        self.assertEqual(sections, ["Detailed Description", "Open Questions 1-5 (item 1)", "Open Questions 6+ (item 6)"])

    def test_case_insensitive(self):
        t = card("Other", "tunes last longer than names", "- x")
        self.assertEqual(len(sp.title_occurrences(t, "Tunes Last Longer Than Names")), 1)


class AlreadyLinked(unittest.TestCase):
    def test_counts_either_direction_and_maps_removed_cards_to_survivors(self):
        manifest = {"r1": {"card_uids": ["old", "z"], "similarity_band": "0.65+", "members": ["o", "z"], "similarity": 0.7},
                    "r2": {"card_uids": ["p", "q"], "similarity_band": "0.55-0.60", "members": ["p", "q"], "similarity": 0.56}}
        linked = {frozenset(("surv", "z"))}  # the link sits on the survivor
        out = sp.already_linked(manifest, linked, {"old": "surv"})
        self.assertEqual([o["custom_id"] for o in out], ["r1"])


if __name__ == "__main__":
    unittest.main()

"""LiveJournal authorship audit (close-out brief, Step 1b): pure functions on synthetic data. No archive access."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa import lj_audit as la  # noqa: E402

XML = """<livejournal><comments>
<comment id='1' jitemid='15'><body>anon text</body><date>x</date></comment>
<comment id='2' jitemid='15' posterid='397963' parentid='3'><body>I didn&apos;t know you were an ex-nyer!</body></comment>
<comment id='3' jitemid='15' posterid='111'><body>Phil Rizzuto here for the money store</body></comment>
<comment id='4' jitemid='15' posterid='222' state='D' />
<comment id='5' jitemid='15' posterid='333' parentid='2'><body>unnamed commenter</body></comment>
</comments></livejournal>"""
MD = '<ul><li><h3>paladincub21: Re: x</h3>\n<a id="comment-2"></a><p>t</p></li><li><h3>pauliebearsf: </h3>\n<a id="comment-3"></a><p>t</p></li></ul>'


class Parsing(unittest.TestCase):
    def test_handle_set(self):
        for n in ("paladincub21", "PaladinCub_21", "paladincub", "cubtop", "CubTop"):
            self.assertTrue(la.is_h(n), n)
        for n in ("hermes3x3", "cubtopper", "nightfallcub", "", None, "(anonymous)"):
            self.assertFalse(la.is_h(n), n)

    def test_markdown_heading_is_username_colon_subject(self):
        self.assertEqual(la.parse_md_authors(MD), {"2": "paladincub21", "3": "pauliebearsf"})

    def test_xml_includes_deleted_self_closing_comments_without_merging_neighbours(self):
        cs = la.parse_xml_comments(XML)
        self.assertEqual([c["id"] for c in cs], ["1", "2", "3", "4", "5"])
        self.assertEqual(cs[1]["body"], "I didn't know you were an ex-nyer!")
        self.assertEqual(cs[3]["body"], "")
        self.assertEqual((cs[1]["posterid"], cs[1]["parentid"]), ("397963", "3"))

    def test_author_resolution_and_confidence(self):
        cs = la.parse_xml_comments(XML)
        md = la.parse_md_authors(MD)
        pn, conflicts = la.posterid_names(cs, md)
        self.assertEqual((pn, conflicts), ({"397963": "paladincub21", "111": "pauliebearsf"}, {}))
        got = {c["id"]: la.resolve_author(c, md, pn) for c in cs}
        self.assertEqual(got["2"][0::2], ("paladincub21", "high"))
        self.assertEqual(got["1"][0::2], ("(anonymous)", "high"))
        self.assertTrue(got["5"][0].startswith("(unresolved posterid 333"))
        self.assertEqual(got["5"][2], "low")


class Cards(unittest.TestCase):
    def test_citations_from_source_lines(self):
        lines = ["- LiveJournal post `378551` (+ author comments `2051`, `2060`) | livejournal | whole | x",
                 "- LiveJournal comment `11811` on post `910106` | livejournal | whole | x", "- `file.doc` | writings | whole | x"]
        c = la.card_lj_citations(lines)
        self.assertEqual(c["posts"], ["378551", "910106"])
        self.assertEqual(c["comments"], [("378551", "2051"), ("378551", "2060"), ("910106", "11811")])

    def test_post_id_maps_to_jitemid(self):
        self.assertEqual(la.post_id_to_jitemid("378551"), 1478)

    def test_thread_view_and_groups(self):
        cs = la.parse_xml_comments(XML)
        md = la.parse_md_authors(MD)
        pn, _ = la.posterid_names(cs, md)
        author_of = {c["id"]: la.resolve_author(c, md, pn)[0] for c in cs}
        by_jit = {"15": cs}
        v = la.thread_view(str(15 * 256 + 3), ["2", "9"], by_jit, author_of)
        self.assertEqual(v["h_comments"], ["2"])
        self.assertEqual(v["other_commenters"], ["pauliebearsf"])
        self.assertEqual(sorted(v["non_h_comments"]), ["1", "3", "4", "5"])
        self.assertEqual((v["cited"][0]["author"], v["cited"][0]["parent_author"]), ("paladincub21", "pauliebearsf"))
        self.assertFalse(v["cited"][1]["found"])
        self.assertEqual(la.thread_group(True, [v], True)[0], "G3")  # a cited comment id is missing
        v["cited"] = v["cited"][:1]
        self.assertEqual(la.thread_group(True, [v], True)[0], "G1")
        self.assertEqual(la.thread_subgroup([v])[0], "G1b")
        self.assertEqual(la.thread_group(True, [], False)[0], "G3")
        v2 = dict(v, h_comments=[])
        self.assertEqual(la.thread_group(True, [v2], True)[0], "G2")

    def test_quote_check(self):
        import re
        hre = re.compile(r"paladincub\w*", re.I)
        thread = [("2", "paladincub21", "I didn't know you were an ex-nyer! I miss those commercials."),
                  ("3", "pauliebearsf", "Phil Rizzuto here for the money store.... (grin)")]
        post = "Phil Rizzuto is dead. Talk about my childhood dying."
        ok = la.quote_check('A comment from paladincub21 says "I didn\'t know you were an ex-nyer".', hre, thread, post)
        self.assertEqual(ok["verdict"], "consistent")
        bad = la.quote_check('The handle paladincub21 quips "Phil Rizzuto here for the money store".', hre, thread, post)
        self.assertEqual(bad["verdict"], "misattribution_suspect")
        from_post = la.quote_check('paladincub21 writes "Talk about my childhood dying".', hre, thread, post)
        self.assertEqual(from_post["verdict"], "consistent")  # the post is Carlos's too
        self.assertEqual(la.quote_check("paladincub21 replies warmly.", hre, thread, post)["verdict"], "untested")


if __name__ == "__main__":
    unittest.main()

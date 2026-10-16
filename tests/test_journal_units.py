"""pa/journal_units.py: clean text with raw offsets, sentence units, paragraph units, paragraph_basis, filters, content hash and stable ids. Synthetic text only."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa import journal_units as ju  # noqa: E402


def texts(r):
    return [u["text"] for u in r["units"]]


class Cleaning(unittest.TestCase):
    def test_nothing_to_strip_means_cleaned_equals_raw(self):
        raw = "Hello there. How are you?\n\nFine.\n"
        r = ju.extract(raw)
        self.assertEqual(r["cleaned"], raw)
        self.assertEqual(r["edits"], [])
        self.assertTrue(r["totals"]["cleaned_equals_raw"])
        self.assertEqual(r["content_hash"], ju.sha256_text(raw))

    def test_marker_paragraph_is_removed_with_its_separator_and_offsets_map_back(self):
        raw = "One two three.\n\n[lyrics abridged for length, per copyright guidance]\n\nFour five six.\n"
        r = ju.extract(raw)
        self.assertEqual(r["cleaned"], "One two three.\n\nFour five six.\n")
        self.assertEqual(r["totals"]["artifacts_removed"], {"lyrics_abridged_marker": 1})
        self.assertIn("artifact_removed", r["totals"]["flags"])
        self.assertEqual(texts(r), ["One two three.", "Four five six."])
        for u in r["units"]:
            self.assertEqual(raw[u["raw_start"]:u["raw_end"]], u["text"])
        self.assertEqual(ju.verify(raw, r), [])

    def test_inline_marker_closes_one_gap_and_is_a_pure_deletion(self):
        raw = 'Annoying, [inaudible: "leady"] ungrateful and bored.'
        r = ju.extract(raw)
        self.assertEqual(r["cleaned"], "Annoying, ungrateful and bored.")
        self.assertEqual(r["units"][0]["raw_start"], 0)
        self.assertEqual(r["units"][0]["raw_end"], len(raw))
        self.assertFalse(r["units"][0]["filters"]["raw_exact"])   # an artifact sat inside the unit
        self.assertEqual(ju.verify(raw, r), [])

    def test_unk_becomes_ampersand_with_an_exact_offset_map(self):
        raw = "Logging into AT<unk>T was hard. Playing D<unk>D too.\n"
        r = ju.extract(raw)
        self.assertEqual(r["cleaned"], "Logging into AT&T was hard. Playing D&D too.\n")
        self.assertNotIn("<unk>", r["cleaned"])
        self.assertEqual(r["totals"]["replacements"], {"unk_to_ampersand": 2})
        self.assertIn("unk_replaced", r["totals"]["flags"])
        i = r["cleaned"].index("&")
        self.assertEqual(r["cspan"][i], (raw.index("<unk>"), raw.index("<unk>") + 5))
        self.assertEqual(r["cspan"][i - 1], (i - 1, i))                   # the character before maps one to one
        self.assertEqual(r["cspan"][i + 1], (raw.index("<unk>") + 5, raw.index("<unk>") + 6))
        u = r["units"][0]
        self.assertEqual(raw[u["raw_start"]:u["raw_end"]], "Logging into AT<unk>T was hard.")
        self.assertEqual(u["text"], "Logging into AT&T was hard.")
        self.assertFalse(u["filters"]["raw_exact"])
        self.assertEqual(ju.verify(raw, r), [])

    def test_offset_map_round_trips_with_deletions_and_replacements_together(self):
        raw = 'Intro.\n\n[lyrics abridged for length]\n\nR<unk>B and [inaudible: "x"] jazz tonight. Done now.\n'
        r = ju.extract(raw)
        self.assertEqual(ju.verify(raw, r), [])
        for i, ch in enumerate(r["cleaned"]):
            a, b = r["cspan"][i]
            self.assertTrue(raw[a:b] == ch or (raw[a:b] == "<unk>" and ch == "&"))

    def test_other_brackets_are_flagged_not_stripped(self):
        r = ju.extract("Some words here.\n\n[Computer turned off.]\n\nBack again now.")
        self.assertIn("[Computer turned off.]", r["cleaned"])
        self.assertIn("bracketed_annotation", r["totals"]["flags"])


class Segmentation(unittest.TestCase):
    def split(self, text):
        return texts(ju.extract(text))

    def test_basic_and_fragments(self):
        self.assertEqual(self.split("I went out. Then I came back! Why? Because."), ["I went out.", "Then I came back!", "Why?", "Because."])
        self.assertEqual(self.split("Yeah, so"), ["Yeah, so"])

    def test_abbreviations_do_not_split(self):
        self.assertEqual(self.split("I saw Dr. Miles today. Mrs. Cohen was there too."), ["I saw Dr. Miles today.", "Mrs. Cohen was there too."])
        self.assertEqual(self.split("Michael R. Jackson wrote it. Good."), ["Michael R. Jackson wrote it.", "Good."])

    def test_initial_before_a_sentence_starter_still_splits(self):
        self.assertEqual(self.split("That is an A. And then it goes up."), ["That is an A.", "And then it goes up."])

    def test_am_pm_split_unless_a_number_follows(self):
        self.assertEqual(self.split("I got there at 8:14 p.m. And it was late."), ["I got there at 8:14 p.m.", "And it was late."])
        self.assertEqual(self.split("Friday at 10 a.m. 2022 was odd."), ["Friday at 10 a.m. 2022 was odd."])

    def test_lowercase_after_terminator_is_a_continuation_and_ordinal_ends_a_sentence(self):
        self.assertEqual(self.split("Would I feel joy? at seeing you."), ["Would I feel joy? at seeing you."])
        self.assertEqual(self.split("It was February 1st. Had therapy today."), ["It was February 1st.", "Had therapy today."])

    def test_ellipsis_and_quotes(self):
        self.assertEqual(self.split("Sometimes he's... Then why are you so..."), ["Sometimes he's...", "Then why are you so..."])
        self.assertEqual(self.split('She said "stop." Then she left.'), ['She said "stop."', "Then she left."])
        self.assertEqual(self.split("Version 3.5 is out. Great."), ["Version 3.5 is out.", "Great."])

    def test_single_newline_inside_a_paragraph_is_a_unit_boundary(self):
        r = ju.extract("THERE IS NO HIDING\nBEHIND MY PAPER AND PEN.\nWILL HE LIKE ME?")
        self.assertEqual(texts(r), ["THERE IS NO HIDING", "BEHIND MY PAPER AND PEN.", "WILL HE LIKE ME?"])
        self.assertEqual(r["totals"]["source_paragraph_count"], 1)
        self.assertIn("no_paragraph_breaks", r["totals"]["flags"])


class Paragraphs(unittest.TestCase):
    def test_source_basis_uses_blank_line_breaks(self):
        raw = "One two three. Four five six.\n\nSeven eight nine. Ten eleven twelve.\n\nThirteen fourteen fifteen.\n"
        r = ju.extract(raw)
        t = r["totals"]
        self.assertEqual((t["paragraph_basis"], t["paragraph_count"], t["unit_count"]), ("source", 3, 5))
        self.assertEqual([p["unit_range"] for p in r["paragraphs"]], [[0, 1], [2, 3], [4, 4]])
        self.assertEqual(raw[r["paragraphs"][1]["raw_start"]:r["paragraphs"][1]["raw_end"]], "Seven eight nine. Ten eleven twelve.")
        self.assertNotIn("derived_4s", t["flags"])

    def test_sentence_per_line_files_derive_groups_of_four(self):
        raw = "\n\n".join(f"This is sentence number {n}." for n in range(1, 10)) + "\n"
        r = ju.extract(raw)
        t = r["totals"]
        self.assertEqual((t["paragraph_basis"], t["paragraph_count"], t["source_paragraph_count"], t["unit_count"]), ("derived_4s", 3, 9, 9))
        self.assertTrue({"derived_4s", "sentence_per_line"} <= set(t["flags"]))
        self.assertEqual([p["unit_count"] for p in r["paragraphs"]], [4, 4, 1])
        self.assertEqual([u["paragraph_index"] for u in r["units"]], [0, 0, 0, 0, 1, 1, 1, 1, 2])
        self.assertEqual(r["paragraphs"][0]["source_paragraph_range"], [0, 3])
        self.assertEqual(ju.verify(raw, r), [])

    def test_mixed_file_at_half_is_derived_but_below_half_is_source(self):
        half = "Aaa bbb ccc.\n\nDdd eee fff. Ggg hhh iii.\n"
        self.assertEqual(ju.extract(half)["totals"]["paragraph_basis"], "derived_4s")
        under = "Aaa bbb ccc.\n\nDdd eee fff. Ggg hhh iii.\n\nJjj kkk lll. Mmm nnn ooo.\n"
        t = ju.extract(under)["totals"]
        self.assertEqual(t["paragraph_basis"], "source")
        self.assertNotIn("sentence_per_line", t["flags"])

    def test_one_short_paragraph_is_never_derived(self):
        t = ju.extract("Just one line.")["totals"]
        self.assertEqual((t["paragraph_basis"], t["paragraph_count"]), ("source", 1))
        self.assertIn("no_paragraph_breaks", t["flags"])


class Filters(unittest.TestCase):
    def test_length_and_duplicates(self):
        words = " ".join(["Word"] * 130)
        r = ju.extract(f"Yeah. I do not know. Something else entirely here. I do not know! {words}.")
        by_text = {u["text"]: u for u in r["units"]}
        self.assertTrue(by_text["Yeah."]["filters"]["too_short"])
        self.assertFalse(by_text["Yeah."]["eligible"])
        dup = [u for u in r["units"] if u["text"] == "I do not know!"][0]
        self.assertEqual(dup["filters"]["duplicate_of"], r["units"][1]["id"])
        self.assertFalse(dup["eligible"])
        self.assertTrue(r["units"][1]["eligible"])
        self.assertTrue(r["units"][-1]["filters"]["too_long"])
        self.assertTrue(all(u["filters"]["exact_substring"] for u in r["units"]))

    def test_every_unit_stays_and_first_occurrence_stays_eligible(self):
        r = ju.extract("Yeah. Yeah. I do not know. I do not know. I do not know.")
        self.assertEqual(len(r["units"]), 5)                                  # nothing deleted
        self.assertEqual([u["eligible"] for u in r["units"]], [False] * 2 + [True, False, False])
        self.assertIsNone(r["units"][0]["filters"]["duplicate_of"])
        self.assertEqual(r["units"][1]["filters"]["duplicate_of"], r["units"][0]["id"])
        self.assertEqual(r["units"][3]["filters"]["duplicate_of"], r["units"][2]["id"])
        self.assertEqual(r["units"][4]["filters"]["duplicate_of"], r["units"][2]["id"])

    def test_floor_is_three_words_and_the_cap_is_informational(self):
        r = ju.extract("One two. One two three. " + " ".join(["Word"] * 130) + ".")
        self.assertEqual([u["filters"]["too_short"] for u in r["units"]], [True, False, False])
        self.assertTrue(r["units"][2]["filters"]["too_long"])
        self.assertTrue(r["units"][2]["eligible"])


class MovedBoundaries(unittest.TestCase):
    RAW = "I had therapy with Dr.\n\nMiles today. It went fine. Really fine.\n\nThen I slept. And dreamed. Deeply.\n"

    def test_boundary_after_an_abbreviation_moves_to_the_sentence_end(self):
        r = ju.extract(self.RAW)
        self.assertEqual(texts(r), ["I had therapy with Dr.\n\nMiles today.", "It went fine.", "Really fine.", "Then I slept.", "And dreamed.", "Deeply."])
        self.assertEqual([p["unit_range"] for p in r["paragraphs"]], [[0, 0], [1, 2], [3, 5]])
        self.assertEqual(self.RAW[r["paragraphs"][0]["raw_start"]:r["paragraphs"][0]["raw_end"]], "I had therapy with Dr.\n\nMiles today.")
        self.assertEqual(r["paragraphs"][0]["flags"], ["boundary_moved", "boundary_moved:abbreviation"])
        self.assertEqual(r["units"][0]["moved_boundary_triggers"], ["abbreviation"])
        self.assertEqual(r["units"][0]["display_text"], "I had therapy with Dr. Miles today.")
        self.assertNotIn("moved_boundary_triggers", r["units"][1])
        self.assertIn("paragraph_boundary_moved", r["totals"]["flags"])
        self.assertEqual(r["totals"]["moved_boundary_count"], 1)
        self.assertEqual(r["totals"]["moved_boundaries"][0]["reason"], "abbreviation")
        self.assertEqual((r["totals"]["raw_paragraph_count"], r["totals"]["source_paragraph_count"]), (3, 3))
        self.assertEqual(ju.verify(self.RAW, r), [])

    def test_a_paragraph_that_was_only_the_continuation_disappears(self):
        raw = "I wanted Coke and Dr.\n\nPepper.\n\nNext thought is here. And another one.\n\nThird paragraph now. With two.\n"
        r = ju.extract(raw)
        self.assertEqual(texts(r), ["I wanted Coke and Dr.\n\nPepper.", "Next thought is here.", "And another one.", "Third paragraph now.", "With two."])
        self.assertEqual((r["totals"]["raw_paragraph_count"], r["totals"]["source_paragraph_count"], r["totals"]["paragraph_count"]), (4, 3, 3))

    def test_question_then_lowercase_moves_but_period_then_lowercase_line_does_not(self):
        r = ju.extract("Do you think so, right?\n\nthat for him I do not know. Maybe so. Who can say.\n\nNext one here. And another. More still.\n")
        self.assertEqual(texts(r)[0], "Do you think so, right?\n\nthat for him I do not know.")
        self.assertEqual(r["totals"]["moved_boundaries"][0]["reason"], "lowercase_after_question")
        self.assertEqual(r["units"][0]["moved_boundary_triggers"], ["lowercase_after_question"])
        self.assertIn("boundary_moved:lowercase_after_question", r["paragraphs"][0]["flags"])
        lyrics = ju.extract("You are faithful, come what may,\n\nbut clearly I cannot stay.\n")
        self.assertEqual(lyrics["totals"]["moved_boundary_count"], 0)

    def test_chain_of_breaks_and_alignment_invariant(self):
        raw = "He is Mr.\n\nEighteen Sixty. Mr.\n\nNineteen Forty. Done here now.\n"
        r = ju.extract(raw)
        self.assertEqual(texts(r), ["He is Mr.\n\nEighteen Sixty.", "Mr.\n\nNineteen Forty.", "Done here now."])
        self.assertEqual(r["totals"]["moved_boundary_count"], 2)
        for u in r["units"]:                                                   # no unit straddles a paragraph edge
            p = r["paragraphs"][u["paragraph_index"]]
            self.assertTrue(p["start"] <= u["start"] and u["end"] <= p["end"])
        self.assertEqual(ju.verify(raw, r), [])

    def test_raw_text_is_never_changed(self):
        raw = self.RAW
        ju.extract(raw)
        self.assertEqual(raw, self.RAW)


class Lyrics(unittest.TestCase):
    CAPS = "Talking normally here.\n\nTHERE IS NO HIDING HERE\nBEHIND MY PAPER AND PEN\nWILL HE LIKE ME TODAY\n\nBack to talking again.\n"

    def test_marker_sets_the_flag_with_basis_marker(self):
        t = ju.extract("A line here.\n\n[lyrics abridged for length]\n\nAnother line here.")["totals"]
        self.assertIn("lyrics_possible", t["flags"])
        self.assertEqual(t["lyrics_possible_basis"], ["marker"])

    def test_filename_only_is_recorded_as_filename(self):
        for name in ("P_2023.11.04 0001 sing and talk.txt", "P_2023.11.01 0001 making up a song .txt", "P_2023.11.28 1733 musical by choice.txt"):
            t = ju.extract("Plain words here.", filename=name)["totals"]
            self.assertIn("lyrics_possible", t["flags"], name)
            self.assertEqual(t["lyrics_possible_basis"], ["filename"], name)
        for name in ("P_2022.01.14 1003 Pantheon Roll Call.txt", "P_2024.02.18 2156 Bryan Call.txt", "P_2023.06.29 0001 talking before sleep.txt"):
            t = ju.extract("Plain words here.", filename=name)["totals"]
            self.assertNotIn("lyrics_possible", t["flags"], name)
            self.assertEqual(t["lyrics_possible_basis"], [], name)

    def test_all_caps_block_needs_three_consecutive_units(self):
        t = ju.extract(self.CAPS)["totals"]
        self.assertIn("lyrics_possible", t["flags"])
        self.assertEqual(t["lyrics_possible_basis"], ["all_caps_block"])
        two = ju.extract("Talking normally here.\n\nTHERE IS NO HIDING HERE\nBEHIND MY PAPER AND PEN\n\nBack to talking again.\n")["totals"]
        self.assertNotIn("lyrics_possible", two["flags"])
        shouting = ju.extract("COVID is OK. NEVER say THAT. Fine then, we move on to things.")["totals"]     # short caps words are not a block
        self.assertNotIn("lyrics_possible", shouting["flags"])

    def test_every_signal_that_fired_is_listed_and_units_stay_ordinary(self):
        r = ju.extract(self.CAPS + "\n[lyrics abridged for length]\n", filename="sing.txt")
        self.assertEqual(r["totals"]["lyrics_possible_basis"], ["marker", "all_caps_block", "filename"])
        self.assertTrue(all(u["eligible"] for u in r["units"] if u["words"] >= 3 and not u["filters"]["duplicate_of"]))


class Thin(unittest.TestCase):
    def test_fewer_than_three_eligible_units_is_thin_and_nothing_else_changes(self):
        r = ju.extract("Yeah. Okay then. I do not know.")
        self.assertEqual(r["totals"]["eligible_unit_count"], 1)   # "Yeah." and "Okay then." are under 3 words
        self.assertIn("thin", r["totals"]["flags"])
        self.assertEqual(len(r["units"]), 3)                      # nothing deleted
        self.assertEqual([u["eligible"] for u in r["units"]], [False, False, True])

    def test_three_eligible_units_is_not_thin(self):
        r = ju.extract("I do not know. She went home early. We ate dinner late.")
        self.assertEqual(r["totals"]["eligible_unit_count"], 3)
        self.assertNotIn("thin", r["totals"]["flags"])

    def test_empty_entry_is_thin(self):
        self.assertIn("thin", ju.extract("")["totals"]["flags"])


class Stability(unittest.TestCase):
    RAW = "First thought here. Second thought there.\n\nThird thought now.\n\n[inaudible: x] Fourth thought later.\n"

    def test_same_text_same_ids_and_hash(self):
        a, b = ju.extract(self.RAW, id_prefix="uid-1"), ju.extract(self.RAW, id_prefix="uid-1")
        self.assertEqual(a["content_hash"], b["content_hash"])
        self.assertEqual([u["id"] for u in a["units"]], [u["id"] for u in b["units"]])
        self.assertEqual([p["id"] for p in a["paragraphs"]], [p["id"] for p in b["paragraphs"]])

    def test_ids_are_source_uid_kind_and_raw_offsets(self):
        r = ju.extract(self.RAW, id_prefix="uid-1")
        u = r["units"][1]
        a = self.RAW.index("Second")
        self.assertEqual(u["id"], f"uid-1:u:{a}-{a + len('Second thought there.')}")
        self.assertEqual(self.RAW[u["raw_start"]:u["raw_end"]], "Second thought there.")
        self.assertTrue(r["units"][0]["id"].startswith("uid-1:u:0-"))
        self.assertTrue(r["paragraphs"][0]["id"].startswith("uid-1:p:0-"))
        self.assertEqual({x["segmenter_version"] for x in r["units"] + r["paragraphs"]}, {ju.SEGMENTER_VERSION})
        self.assertTrue(ju.extract(self.RAW)["units"][0]["id"].startswith("h"))       # no uid: hash-based prefix

    def test_a_one_unit_paragraph_does_not_share_its_units_id(self):
        r = ju.extract("Just three words.\n\nAnother three words. Plus some more here.\n\nThird paragraph is here. And more.", id_prefix="u")
        para = r["paragraphs"][0]
        unit = r["units"][para["unit_range"][0]]
        self.assertEqual((para["unit_count"], para["raw_start"], para["raw_end"]), (1, unit["raw_start"], unit["raw_end"]))
        self.assertNotEqual(para["id"], unit["id"])
        self.assertEqual({u["id"] for u in r["units"]} & {p["id"] for p in r["paragraphs"]}, set())

    def test_a_changed_boundary_gets_a_new_id_and_unchanged_text_keeps_its_id(self):
        a = ju.extract("One two three. Four five six.", id_prefix="u")
        b = ju.extract("One two three. Four five six. Seven eight nine.", id_prefix="u")
        self.assertEqual(a["units"][0]["id"], b["units"][0]["id"])
        c = ju.extract("One two three, four five six.", id_prefix="u")
        self.assertNotIn(c["units"][0]["id"], {u["id"] for u in a["units"]})

    def test_empty_text(self):
        r = ju.extract("")
        self.assertEqual((r["totals"]["unit_count"], r["totals"]["paragraph_count"]), (0, 0))


if __name__ == "__main__":
    unittest.main()

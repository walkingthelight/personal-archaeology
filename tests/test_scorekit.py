"""lib/scorekit: the grid, the score spec, the MusicXML builder and the checks (no PDFs, Audiveris or MuseScore needed).

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lib.scorekit import budget, builder, checks, grid, omr, review, spec, structure, text, triage  # noqa: E402

PROJECT = {"title": "T", "nmeas": 3, "parts": [{"id": "P1", "name": "Voice"}, {"id": "P2", "name": "Piano"}],
           "staves": [{"key": "V", "part": "P1", "clef": "G"}, {"key": "RH", "part": "P2", "clef": "G"}, {"key": "LH", "part": "P2", "clef": "F"}],
           "time": [[1, [4, 4]]], "key": [[1, 0]]}


def built(spec_text, project=PROJECT):
    sp = spec.read_lines(spec_text)
    tree = builder.build(project, sp)
    f = tempfile.NamedTemporaryFile(suffix=".xml", delete=False)
    f.close()
    tree.write(f.name, encoding="UTF-8", xml_declaration=True)
    return f.name


class Grid(unittest.TestCase):
    def test_note_types(self):
        self.assertEqual(grid.note_type(12), ("quarter", 0))
        self.assertEqual(grid.note_type(18), ("quarter", 1))
        self.assertEqual(grid.note_type(8, True), ("quarter", 0))          # quarter triplet
        self.assertEqual(grid.note_type(3), ("16th", 0))
        self.assertEqual(grid.note_type(3, U=48), ("64th", 0))
        with self.assertRaises(ValueError):
            grid.note_type(5)

    def test_rests_do_not_straddle_the_half_measure(self):
        self.assertEqual(grid.split_rest(36, 12), [12, 24])                # 3 beats starting on beat 2 -> beat 2, then a half
        self.assertEqual(grid.split_rest(48, 0), [48])
        self.assertEqual(sum(grid.split_rest(42, 6)), 42)

    def test_measure_units(self):
        self.assertEqual(grid.measure_units(3, 4), 36)
        self.assertEqual(grid.measure_units(2, 2), 48)


class Spec(unittest.TestCase):
    def test_round_trip(self):
        text = "C4+E4~/12( r/12 G4*/6t:la- D4/6t) f/6"
        self.assertEqual(spec.format_tokens(spec.parse_tokens(text)), text)

    def test_bad_token_is_named(self):
        with self.assertRaisesRegex(ValueError, "H4/12"):
            spec.parse_tokens("C4/12 H4/12")

    def test_overrides_replace_and_delete(self):
        sp = spec.read_lines("m1 V v1: C4/48\nm1 V v2: E4/48\nm2 V v1: D4/48\n")
        touched = spec.apply_overrides(sp, "m1 V v1: G4/24 G4/24\nm1 V v2: DELETE\n")
        self.assertEqual(sp[(1, "V")], {1: "G4/24 G4/24"})
        self.assertEqual(sp[(2, "V")], {1: "D4/48"})
        self.assertEqual(len(touched), 2)

    def test_overrides_reject_typos_before_building(self):
        with self.assertRaises(ValueError):
            spec.apply_overrides(spec.read_lines(""), "m1 V v1: C4/x\n")

    def test_unmatched_slurs_are_dropped_and_matched_kept(self):
        sp = spec.read_lines("m1 V v1: C4/24( D4/24\nm2 V v1: E4/24) F4/24(\nm3 V v1: G4/48\n")
        self.assertEqual(spec.sanitize_slurs(sp, 3, ["V"]), 1)             # the dangling '(' on F4
        self.assertIn("(", sp[(1, "V")][1])
        self.assertNotIn("(", sp[(2, "V")][1])

    def test_whole_measure_rest_and_total(self):
        self.assertEqual(spec.parse_tokens("R"), "R")
        self.assertEqual(spec.total(spec.parse_tokens("C4/12 r/12 D4/24")), 48)


class Builder(unittest.TestCase):
    TEXT = ("m1 V v1: C4/24 D4~/12 D4/12\nm1 RH v1: C5+E5/48\nm1 LH v1: C3/48\n"
            "m2 V v1: D4/24 r/24\nm2 RH v1: R\nm2 LH v1: R\n"
            "m3 V v1: r/8t E4/8t F4/8t G4/24\nm3 RH v1: R\nm3 LH v1: R\n")

    def test_clean_score_passes_structure_checks(self):
        self.assertEqual(checks.structure(built(self.TEXT)), [])

    def test_short_bar_and_dangling_tie_are_reported(self):
        problems = checks.structure(built(self.TEXT.replace("G4/24", "G4/12").replace("D4/24 r/24", "D4~/24 r/24")))
        self.assertTrue(any("bar is 36/48" in p for p in problems), problems)
        self.assertTrue(any("tie" in p for p in problems), problems)

    def test_tie_across_bars_is_paired_automatically(self):
        text = "m1 V v1: C4/36 D4~/12\nm2 V v1: D4/48\nm3 V v1: R\n" + "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH"))
        root = ET.parse(built(text)).getroot()
        ties = [(m.get("number"), t.get("type")) for m in root.find("part").findall("measure") for t in m.iter("tie")]
        self.assertEqual(ties, [("1", "start"), ("2", "stop")])
        self.assertEqual(checks.structure(built(text)), [])

    def test_triplets_get_a_bracket_and_time_modification(self):
        root = ET.parse(built(self.TEXT)).getroot()
        m3 = root.find("part").findall("measure")[2]
        self.assertEqual(len(list(m3.iter("time-modification"))), 3)
        self.assertEqual([t.get("type") for t in m3.iter("tuplet")], ["start", "stop"])

    def test_meter_key_and_repeat_maps(self):
        project = dict(PROJECT, time=[[1, [4, 4]], [3, [3, 4]]], key=[[1, 0], [2, -3]],
                       barlines={"2": {"right": {"style": "light-heavy", "repeat": "backward"}}})
        text = ("m1 V v1: R\nm2 V v1: R\nm3 V v1: C4/36\n" + "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH")))
        root = ET.parse(built(text, project)).getroot()
        ms = root.find("part").findall("measure")
        self.assertEqual(ms[1].findtext("attributes/key/fifths"), "-3")
        self.assertEqual(ms[2].findtext("attributes/time/beats"), "3")
        self.assertEqual(ms[1].find("barline/repeat").get("direction"), "backward")
        self.assertEqual(checks.structure(built(text, project)), [])

    def test_dyad_measures_split_into_two_voices(self):
        project = dict(PROJECT, staves=[dict(PROJECT["staves"][0], dyad=[1])] + PROJECT["staves"][1:])
        text = "m1 V v1: C4+E4/48\n" + "".join(f"m{n} {s} v1: R\n" for n in (1,) for s in ("RH", "LH")) + "m2 V v1: R\nm3 V v1: R\n"
        root = ET.parse(built(text, project)).getroot()
        voices = {n.findtext("voice") for n in root.find("part").find("measure").findall("note")}
        self.assertEqual(voices, {"1", "2"})

    def test_double_sharp_and_double_flat_get_alter_two(self):
        text = "m1 V v1: F##3/24 Bbb3/24\nm2 V v1: R\nm3 V v1: R\n" + "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH"))
        self.assertEqual(spec.format_tokens(spec.parse_tokens("F##3/24 Bbb3/24")), "F##3/24 Bbb3/24")
        root = ET.parse(built(text)).getroot()
        alters = [n.findtext("pitch/alter") for n in root.find("part").find("measure").findall("note")]
        self.assertEqual(alters, ["2", "-2"])
        self.assertEqual(checks._pn(root.find("part").find("measure").find("note")), "F##3")

    def test_clef_octave_change_for_tenor_staff(self):
        project = dict(PROJECT, staves=[dict(PROJECT["staves"][0], clef="G8")] + PROJECT["staves"][1:])
        root = ET.parse(built("m1 V v1: R\n", project)).getroot()
        self.assertEqual(root.find("part").find("measure").findtext("attributes/clef/clef-octave-change"), "-1")


class Checks(unittest.TestCase):
    def test_staff_step_and_clef(self):
        # bottom line y=100, line gap 4: a head at y=100 sits on the bottom line, y=98 in the first space
        self.assertEqual(checks.staff_step(100, 100, 4), 0)
        self.assertEqual(checks.staff_step(98, 100, 4), 1)
        self.assertEqual(checks.name(checks.pitch_from_step(0, "T")), "E4")
        self.assertEqual(checks.name(checks.pitch_from_step(0, "B")), "G2")
        self.assertEqual(checks.name(checks.pitch_from_step(2, "T", g_octave=3)), "G3")   # tenor 8vb clef

    def test_key_defaults(self):
        self.assertEqual({k: v for k, v in checks.key_defaults(-3).items() if v}, {"E": -1, "A": -1, "B": -1})
        self.assertEqual({k: v for k, v in checks.key_defaults(2).items() if v}, {"F": 1, "C": 1})

    def test_compare_reports_pitch_and_spelling_differences_and_honours_skipped_stacks(self):
        pdf = {1: {"voc": [("C", 4, 0)]}, 2: {"voc": [("D", 4, 0)]}, 3: {"voc": [("E", 4, 0)]}}
        xml = {1: {"voc": [("C", 4, 0)]}, 2: {"voc": [("E", 4, 0)]}}
        self.assertEqual(checks.compare(pdf, xml, skip_stacks=[2], nmeas=2), [])                      # stack 2 was a phantom
        xml_sharp = {1: {"voc": [("C", 4, 1)]}}
        self.assertTrue(any("accidentals" in p for p in checks.compare({1: {"voc": [("C", 4, 0)]}}, xml_sharp, nmeas=1)))
        self.assertTrue(any("PDF only" in p for p in checks.compare({1: {"voc": [("C", 4, 0)]}}, {1: {"voc": [("D", 4, 0)]}}, nmeas=1)))


class Omr(unittest.TestCase):
    def test_roles_and_names(self):
        self.assertEqual(omr.staff_roles(4, 2), ["voc", "voc", "rh", "lh"])
        self.assertEqual(omr.staff_roles(3, 0), ["voc", "voc", "voc"])
        self.assertEqual(omr.default_staff_names(2), ["V2", "VOICE"])      # lowest vocal staff is the main VOICE
        self.assertEqual(omr.default_staff_names(1), ["VOICE"])
        self.assertEqual(omr.default_staff_names(0), [])                   # a piano-only system has no vocal staff


LAYOUT = [{"page": 1, "width_ratio": 1.0, "systems": [
    {"first_stack": 1, "stacks": [(0, 100)] * 4, "part_ids": [1], "part_staves": [[1]]},
    {"first_stack": 5, "stacks": [(0, 100)] * 4, "part_ids": [1], "part_staves": [[1]]},
    {"first_stack": 9, "stacks": [(0, 100)] * 4, "part_ids": [1], "part_staves": [[1]]}]}]


def xml_with_bars(totals, divisions=4):
    """One part, one voice, a measure per entry of `totals` (quarters); pitched unless the total is negative."""
    parts = ['<score-partwise><part id="P1">']
    for i, q in enumerate(totals, 1):
        attrs = f'<attributes><divisions>{divisions}</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef number="1"><sign>G</sign></clef></attributes>' if i == 1 else ""
        notes = f'<note><pitch><step>C</step><octave>4</octave></pitch><duration>{int(abs(q) * divisions)}</duration><voice>1</voice></note>'
        parts.append(f'<measure number="{i}">{attrs}{notes}</measure>')
    parts.append("</part></score-partwise>")
    f = tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False)
    f.write("".join(parts))
    f.close()
    return f.name


class Triage(unittest.TestCase):
    def test_clean_output_is_convert(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT)
        self.assertEqual(m["irregular"], 0)
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "convert")

    def test_many_bad_bars_skip_and_the_spot_check_is_reported(self):
        m = triage.analyze(xml_with_bars([3, 5, 4, 3, 5, 3, 4, 4, 3, 5, 3, 5]), LAYOUT)
        kind, reasons = triage.verdict({"kind": "vector"}, m)
        self.assertEqual(kind, "skip")
        self.assertTrue(any("first two systems" in r for r in reasons), reasons)
        self.assertEqual(m["spot_measures"], 8)

    def test_moderate_irregularity_is_risky_not_skip(self):
        m = triage.analyze(xml_with_bars([4, 4, 3, 4, 4, 4, 4, 4, 4, 4, 5, 4]), LAYOUT)
        self.assertAlmostEqual(m["irregular_frac"], 2 / 12, places=2)
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "risky")

    def test_missed_meter_change_is_recognised(self):
        # eight bars of 3 quarters in a 4/4 score: a meter change Audiveris did not see
        m = triage.analyze(xml_with_bars([4, 4, 3, 3, 3, 3, 3, 3, 3, 3, 4, 4]), LAYOUT)
        self.assertEqual(m["meter_runs"][0][:2], [3, 10])
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "skip")

    def test_low_resolution_scan_is_skipped_even_if_the_output_looks_clean(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT)
        kind, reasons = triage.verdict({"kind": "scan", "min_dpi": 72}, m)
        self.assertEqual(kind, "skip")
        self.assertIn("72 dpi", reasons[0])

    def test_scan_is_risky_because_pitches_cannot_be_machine_checked(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT)
        kind, reasons = triage.verdict({"kind": "scan", "min_dpi": 300}, m)
        self.assertEqual(kind, "risky")
        self.assertTrue(any("by eye" in r for r in reasons))

    def test_fatal_log_lines_skip(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT, "java.lang.Exception: Error in reaching step PAGE")
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "skip")

    def test_extra_movement_is_flagged_not_called_a_layout_mismatch(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT, extra_xml=[xml_with_bars([4] * 6)])
        kind, reasons = triage.verdict({"kind": "vector"}, m)
        self.assertEqual(kind, "risky")
        self.assertTrue(any("2 movements" in r for r in reasons), reasons)

    def test_page_spec_ranges(self):
        self.assertEqual(triage.page_spec([2, 3, 4, 6, 8, 9]), "2-4,6,8-9")
        self.assertEqual(triage.page_spec([5]), "5")


class ReviewTests(unittest.TestCase):
    def test_columns_merge_displaced_heads(self):
        self.assertEqual(review.columns([10, 14, 40, 70, 73], 8), 3)
        self.assertEqual(review.columns([], 8), 0)

    def test_spec_onsets_ignore_rests_and_rest_voices(self):
        self.assertEqual(review.spec_onsets({1: "C4/12 r/12 D4+F4/24", 2: "R"}), {0, 24})

    def test_rhythm_flags_catch_a_missing_note(self):
        sp = spec.read_lines("m1 V v1: C4/12 D4/12 E4/24\n")
        pos = {1: [("voc", ("p", 0), x, 3, 6.0) for x in (10, 30, 50, 70)]}
        flags = review.rhythm_flags(sp, ["V"], {"V": "voc"}, lambda n: n, 1, pos, lambda it: 4.0)
        self.assertIn(1, flags)
        pos[1].pop()
        self.assertEqual(review.rhythm_flags(sp, ["V"], {"V": "voc"}, lambda n: n, 1, pos, lambda it: 4.0), {})

    def test_tuplet_flags_compare_numerals(self):
        sp = spec.read_lines("m1 V v1: C4/4t D4/4t E4/4t F4/12 r/12\n")
        self.assertEqual(review.spec_tuplet_groups(sp, ["V"], 1), 1)
        self.assertEqual(review.tuplet_flags(sp, ["V"], lambda n: n, 1, {1: 1}), {})
        self.assertIn(1, review.tuplet_flags(sp, ["V"], lambda n: n, 1, {1: 0}))

    def test_merge_and_review_pack(self):
        self.assertEqual(review.merge({1: ["a"]}, {1: ["b"], 2: ["c"]}), {1: ["a", "b"], 2: ["c"]})
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.html"
            review.write_review(p, "T", {2: ["x < y"]}, lambda n: ["m2 V v1: C4/48"], lambda n: None)
            text = p.read_text()
            self.assertIn("Measure 2", text)
            self.assertIn("x &lt; y", text)


class BudgetTests(unittest.TestCase):
    def test_evaluate_limits(self):
        st = {"started": 0, "rounds": 0}
        self.assertEqual(budget.evaluate(st, 50, 3, now=10 * 60), (False, ""))
        self.assertTrue(budget.evaluate(st, 50, 3, now=46 * 60)[0])
        self.assertTrue(budget.evaluate({"started": 0, "rounds": 6}, 50, 3, now=60)[0])
        self.assertTrue(budget.evaluate(st, 40, 11, now=60)[0])       # 27% of measures overridden
        self.assertFalse(budget.evaluate(st, 40, 10, now=60)[0])      # exactly 25%
        self.assertFalse(budget.evaluate({"started": 0, "rounds": 6, "extra_rounds": 3}, 50, 3, now=60)[0])

    def test_park_keeps_work_and_lists_open_measures(self):
        with tempfile.TemporaryDirectory() as d:
            st = budget.start(d, now=0)
            st["flagged"] = {"7": ["rhythm: x"]}
            budget.park(d, st, "time budget used", now=50 * 60)
            self.assertEqual(budget.load(d)["state"], "parked")
            self.assertIn("m7: rhythm: x", (Path(d) / "PARKED.md").read_text())
            budget.resume(d, budget.load(d), 30, 3)
            self.assertEqual(budget.load(d)["state"], "active")
            self.assertFalse((Path(d) / "PARKED.md").exists())

    def test_count_override_measures(self):
        self.assertEqual(budget.count_override_measures("# c\nm3 V v1: C4/48\nm3 V v2: DELETE\nm9 V v1: R\n"), 2)


SHEET = """<?xml version="1.0"?><sheet><picture width="1000" height="1000"/>
<system id="1">
  <stack id="0" left="100" right="300" special="PICKUP"/>
  <stack id="1" left="300" right="500" repeat="LEFT"/>
  <stack id="2" left="500" right="700" repeat="RIGHT"/>
  <stack id="3" left="700" right="900"/>
  <sig><inters>
    <clef shape="G_CLEF" kind="TREBLE" staff="1"><bounds x="110" y="0" w="20" h="50"/></clef>
    <key fifths="-1" staff="1"><bounds x="140" y="0" w="10" h="30"/></key>
    <time-pair time-rational="2/4" staff="1"><bounds x="170" y="0" w="20" h="50"/></time-pair>
    <head><bounds x="220" y="0" w="10" h="10"/></head><head><bounds x="320" y="0" w="10" h="10"/></head>
    <head><bounds x="520" y="0" w="10" h="10"/></head><head><bounds x="720" y="0" w="10" h="10"/></head>
    <time-pair time-rational="3/4" staff="1"><bounds x="850" y="0" w="20" h="50"/></time-pair>
    <ending shape="ENDING_WRL"><bounds x="500" y="0" w="200" h="60"/><left-leg/><right-leg/></ending>
    <ending shape="ENDING"><bounds x="700" y="0" w="200" h="60"/><left-leg/></ending>
    <ending shape="ENDING"><bounds x="100" y="0" w="500" h="3"/></ending>
  </inters></sig>
</system></sheet>"""


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        (Path(self.d.name) / "sheet#1").mkdir()
        (Path(self.d.name) / "sheet#1" / "sheet#1.xml").write_text(SHEET)
        self.layout = [{"page": 1, "width_ratio": 1, "systems": [{"stacks": [(100, 300), (300, 500), (500, 700), (700, 900)], "first_stack": 1}]}]

    def tearDown(self):
        self.d.cleanup()

    def test_features_read_pickup_repeats_endings_and_changes(self):
        per, events, _ = structure.features(self.d.name, self.layout)
        self.assertTrue(per[1]["pickup"])
        self.assertEqual(per[2]["repeat"], "LEFT")
        self.assertEqual(per[3]["repeat"], "RIGHT")
        self.assertEqual((per[3]["ending_start"], per[3]["ending_stop"]), (1, (1, "stop")))
        self.assertEqual(per[4]["ending_stop"], (2, "discontinue"))      # the legless line is not an ending
        times = [(e["stack"], e["value"]) for e in events if e["kind"] == "time"]
        self.assertEqual(times, [(1, (2, 4)), (5, (3, 4))])              # shown after the last note of stack 4: applies from the next bar

    def test_to_project_converts_to_score_numbers_and_applies_safely(self):
        per, events, _ = structure.features(self.d.name, self.layout)
        project = {"skip_stacks": [], "staves": [{"key": "VOICE", "clef": "G"}]}
        prop = structure.to_project(per, events, project, structure.staff_resolver(project))
        self.assertEqual(prop["pickups"], [1])
        self.assertEqual(prop["barlines"]["3"]["right"], {"style": "light-heavy", "repeat": "backward", "ending": [1, "stop"]})
        self.assertEqual(prop["time"], [[1, [2, 4]], [5, [3, 4]]])
        structure.apply(project, prop)
        self.assertEqual(project["pickups"], [1])
        self.assertNotIn("time", project)                                 # meter reads are reported, not applied
        self.assertIn("no second ending", " ".join(structure.to_project({**per, 3: {"ending_stop": (1, "stop")}, 4: {}}, [], project)["notes"]))

    def test_phantom_stack_shifts_score_numbers(self):
        prop = structure.to_project({1: {}, 2: {}, 3: {"repeat": "RIGHT"}}, [], {"skip_stacks": [2], "staves": []})
        self.assertIn("2", prop["barlines"])


class TextTests(unittest.TestCase):
    def test_is_chord(self):
        for c in ("Am", "Bb7", "Ebmaj7", "Em7b5", "C/E", "F#m7b5"):
            self.assertTrue(text.is_chord(c), c)
        for c in ("The", "I", "Moderately", "Rizzo:"):
            self.assertFalse(text.is_chord(c), c)

    def test_lyric_syntax_from_musicxml(self):
        xml = ET.fromstring("<note><lyric number='1'><syllabic>begin</syllabic><text>neigh</text></lyric>"
                            "<lyric number='2'><syllabic>single</syllabic><text>\ufb02irt</text></lyric></note>")
        self.assertEqual(spec._lyric_of(xml), "neigh-|flirt")

    def test_override_keeps_lyrics_when_note_count_matches(self):
        sp = spec.read_lines("m1 V v1: C4/24:la D4/24:-la\nm2 V v1: C4/48:x\n")
        lost = []
        spec.apply_overrides(sp, "m1 V v1: E4/24 F4/24\nm2 V v1: C4/24 D4/24\n", lost)
        self.assertEqual(sp[(1, "V")][1], "E4/24:la F4/24:-la")
        self.assertEqual(lost, [(2, "V", 1)])                       # note count changed: the lyric is reported, not guessed

    def test_verse_text_glues_syllables(self):
        self.assertEqual(text.verse_text(["I", "neigh-", "-bor-", "-hood", "thinks"]), "I neighborhood thinks")

    def test_chord_marks_and_gaps(self):
        project = {"skip_stacks": [2], "staves": [{"key": "VOICE"}], "marks": [{"m": 1, "kind": "words", "text": "Slow"}]}
        marks = text.chord_marks([(1, 0, "Am"), (3, 12, "D7"), (9, 0, "C")], project)
        self.assertEqual([(m["m"], m.get("offset", 0), m["text"]) for m in marks if m["kind"] == "chord"], [(1, 0, "Am"), (2, 12, "D7"), (8, 0, "C")])
        self.assertEqual(text.chord_gaps(marks + [{"m": 3, "kind": "chord"}], 9), [(4, 7)])

    def test_chords_from_sheet_positions_them_on_the_beat(self):
        sheet = ("<sheet><picture width='1000' height='1000'/><system id='1'>"
                 "<stack id='0' left='100' right='500'><slot id='1' x-offset='20' time-offset='0'/><slot id='2' x-offset='200' time-offset='1/4'/></stack>"
                 "<sig><inters><chord-name value='Dm7'><bounds x='305' y='0' w='30' h='10'/></chord-name>"
                 "<chord-name value='Hello'><bounds x='150' y='0' w='30' h='10'/></chord-name></inters></sig></system></sheet>")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sheet#1").mkdir()
            (Path(d) / "sheet#1" / "sheet#1.xml").write_text(sheet)
            layout = [{"page": 1, "systems": [{"first_stack": 1}]}]
            self.assertEqual(text.chords_from_sheet(d, layout, 12), ([(1, 12, "Dm7")], ["Hello"]))


if __name__ == "__main__":
    unittest.main()

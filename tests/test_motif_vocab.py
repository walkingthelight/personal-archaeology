"""Motif vocabulary v3 (Addendum 4): decisions D1-D7 on synthetic data, plus checks of the written
draft files when they exist. No API calls; nothing is written to any index."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pa import cardtext  # noqa: E402
from pa import motif_origin as mo  # noqa: E402
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

OUT = paths.ARCHIVE_INDEX
FILES = {n: OUT / n for n in ("motif_vocabulary_v3_draft.json", "motif_candidates.json",
                              "tagging_vocabulary_block_draft.txt", "motif_vocabulary_skeleton_v2.json")}
HAVE_DATA = all(p.exists() for p in FILES.values())


def effective(term):
    """The definition the written draft must carry: an Addendum 9 override supersedes an earlier one."""
    return mv.OVERRIDES_ADDENDUM_9.get(term) or mv.OVERRIDES[term]["definition"]


def vocab_entry(term, parent=None):
    return {"term": term, "definition": f"def of {term}", "parent": parent, "co_tag_parent": bool(parent),
            "confidence": "high", "notes": "reviewer note", "count": 9, "status": "active"}


class Migrate(unittest.TestCase):
    parents = {"pantheon-of-selves": "identity-instability",
               "missed-diagnosis-right-thing-wrong-time": "late-life-diagnosis"}

    def test_renames_and_merges(self):
        new, info = mv.migrate_motifs(["gray-area-diagnosis", "x", "generational-preservation-loss", "painting-from-the-ex"], self.parents)
        self.assertEqual(new, ["late-life-diagnosis", "x", "preserving-loss", "men-who-leave-us-become-myth"])
        self.assertEqual(info["gained_parents"], [])

    def test_duplicate_destination_collapses(self):
        new, _ = mv.migrate_motifs(["crowd-of-selves", "pantheon-of-selves", "identity-instability"], self.parents)
        self.assertEqual(new, ["pantheon-of-selves", "identity-instability"])

    def test_parent_gained_once_and_only_when_missing(self):
        new, info = mv.migrate_motifs(["adhd-grief", "gray-area-diagnosis"], self.parents)
        self.assertEqual(new, ["missed-diagnosis-right-thing-wrong-time", "late-life-diagnosis"])
        self.assertEqual(info["gained_parents"], [])
        new, info = mv.migrate_motifs(["crowd-of-selves"], self.parents)
        self.assertEqual(new, ["pantheon-of-selves", "identity-instability"])
        self.assertEqual(info["gained_parents"], ["identity-instability"])

    def test_idempotent(self):
        for tags in (["crowd-of-selves", "adhd-grief", "a"], ["gray-area-diagnosis"], ["a", "b"]):
            once, _ = mv.migrate_motifs(tags, self.parents)
            twice, info = mv.migrate_motifs(once, self.parents)
            self.assertEqual(once, twice)
            self.assertFalse(info["changed"])


class Block(unittest.TestCase):
    def test_sorted_and_clean(self):
        vocab = [vocab_entry("zeta"), vocab_entry("alpha"), vocab_entry("child", parent="alpha")]
        block = mv.render_block(vocab)
        lines = block.splitlines()
        self.assertEqual([l.split(":")[0] for l in lines], ["alpha", "child", "zeta"])
        self.assertNotIn("sub-case of", block)  # Addendum 5: the wording lives in the definition
        for banned in ("reviewer note", "high", "count"):
            self.assertNotIn(banned, block)

    def test_inactive_excluded(self):
        v = vocab_entry("gone")
        v["status"] = "candidate"
        self.assertEqual(mv.render_block([vocab_entry("a"), v]), "a: def of a\n")


class Validate(unittest.TestCase):
    def test_duplicate_and_mismatch_reported(self):
        files = [("c1.json", {}, [{"term": "a", "definition": "d"}, {"term": "a", "definition": "d"}])]
        _e, problems = mv.validate_drafts(files, ["a", "b"])
        self.assertTrue(any("duplicate" in p for p in problems))
        self.assertTrue(any("not in drafts" in p for p in problems))

    def test_invalid_json_fails_loudly(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(mv.VocabError):
                mv.load_drafts([bad])


@unittest.skipUnless(HAVE_DATA, "draft files not built yet")
class WrittenDrafts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vocab = json.loads(FILES["motif_vocabulary_v3_draft.json"].read_text(encoding="utf-8"))
        cls.cands = json.loads(FILES["motif_candidates.json"].read_text(encoding="utf-8"))
        cls.block = FILES["tagging_vocabulary_block_draft.txt"].read_text(encoding="utf-8")
        cls.terms = {v["term"] for v in cls.vocab}

    def test_186_active_no_null_definitions(self):
        self.assertEqual(len(self.vocab), mv.EXPECTED_ACTIVE)
        self.assertEqual(len(self.terms), mv.EXPECTED_ACTIVE)
        self.assertTrue(all(v["status"] == "active" and v["definition"] for v in self.vocab))

    def test_parents_exist_and_co_tag(self):
        for v in self.vocab:
            if v["parent"]:
                self.assertIn(v["parent"], self.terms)
                self.assertTrue(v["co_tag_parent"])
        self.assertEqual({v["term"]: v["parent"] for v in self.vocab if v["parent"]}, TestParents)

    def test_merged_away_and_candidates_not_active(self):
        self.assertFalse(mv.MERGED_AWAY & self.terms)
        self.assertEqual({c["term"] for c in self.cands}, set(mv.CANDIDATES) | {n["term"] for n in mv.NEW_CANDIDATES})
        self.assertFalse(set(mv.CANDIDATES) & self.terms)
        self.assertFalse(set(mv.RENAMES) & self.terms)

    def test_survivor_definitions_are_literal(self):
        by = {v["term"]: v for v in self.vocab}
        for t, d in mv.SURVIVOR_DEFINITIONS.items():
            self.assertEqual(by[t]["definition"], d)
        for t, o in mv.OVERRIDES.items():
            self.assertEqual(by[t]["definition"], effective(t))
            self.assertRegex(by[t]["notes"], r"overridden 2026-10-(09|12)|rewritten 2026-10-09")
        self.assertTrue(by["pantheon-of-selves"]["definition"].endswith("The pipeline adds identity-instability automatically."))
        self.assertTrue(by["missed-diagnosis-right-thing-wrong-time"]["definition"].endswith(
            "The pipeline adds late-life-diagnosis automatically."))
        self.assertEqual(by["adhd-water-level-canal"]["confidence"], "medium")
        self.assertEqual(by["pantheon-of-selves"]["previous_names"], ["crowd-of-selves"])
        self.assertEqual(by["pantheon-of-selves"]["merged_from"], ["crowd-of-selves"])

    def test_no_definition_starts_with_a_specific_form_of(self):
        self.assertFalse([v["term"] for v in self.vocab if v["definition"].startswith("A specific form of")])
        self.assertNotIn("sub-case of", self.block)

    def test_block_is_exactly_the_active_terms(self):
        lines = self.block.splitlines()
        self.assertEqual([l.split(":")[0] for l in lines], sorted(self.terms))
        self.assertFalse(any(c in self.block for c in mv.CANDIDATES))
        self.assertEqual(self.block, mv.render_block(self.vocab))

    def test_skeleton_untouched_and_199(self):
        self.assertEqual(len(json.loads(FILES["motif_vocabulary_skeleton_v2.json"].read_text(encoding="utf-8"))), 199)


class DistinctSources(unittest.TestCase):
    def test_shared_source_counts_once(self):
        self.assertEqual(mv.distinct_sources([("a", ["s1"]), ("b", ["s1"])]), (1, 0))

    def test_card_with_two_sources_counts_twice(self):
        self.assertEqual(mv.distinct_sources([("a", ["s1", "s2"])]), (2, 0))

    def test_unresolved_card_is_its_own_source(self):
        self.assertEqual(mv.distinct_sources([("a", []), ("b", []), ("c", ["s1"])]), (3, 2))


class CardSourceParsing(unittest.TestCase):
    CARD = ("Idea Date: 2020-01-02\nCard Created Date: 2026-01-01\n\n# T\n\n## Summary\nS\n\n## Source Files\n"
            "- `1` | livejournal | whole | n | source-uid:0629d297-2baa-5a00-8c97-8d23e95cfc2e\n"
            "- `x.txt` | unknown | whole | n\n\n## Open Questions\n1. q\n")

    def test_uids_and_lines(self):
        self.assertEqual(cardtext.source_uids(self.CARD), ["0629d297-2baa-5a00-8c97-8d23e95cfc2e"])
        self.assertEqual(len(cardtext.source_lines(self.CARD)), 2)
        self.assertEqual(cardtext.header_field(self.CARD, "Idea Date"), "2020-01-02")


class OriginHelpers(unittest.TestCase):
    def test_keywords(self):
        self.assertEqual(mo.keywords("little-charges"), ["little", "charges"])
        self.assertEqual(mo.keywords("no-boom-noting-vs-wanting"), ["boom", "noting", "wanting"])
        k = mo.keywords("four-33-as-active-engagement")
        for want in ("four", "active", "engagement", "4'33", "4:33", "433"):
            self.assertIn(want, k)
        self.assertNotIn("33", k)

    def test_earliest_by_idea_date_unknown_last(self):
        cards = [{"path": "b", "idea_date": "unknown"}, {"path": "c", "idea_date": "2020-05-01"},
                 {"path": "a", "idea_date": "2019-02-03"}]
        ordered, earliest, tie = mo.order_cards(cards)
        self.assertEqual([c["path"] for c in ordered], ["a", "c", "b"])
        self.assertEqual((earliest, tie), (["a"], False))

    def test_tie_marks_all(self):
        cards = [{"path": "x", "idea_date": "2019-02-03"}, {"path": "y", "idea_date": "2019-02-03"}, {"path": "z", "idea_date": "2020-01-01"}]
        _o, earliest, tie = mo.order_cards(cards)
        self.assertEqual((earliest, tie), (["x", "y"], True))

    def test_all_unknown_has_no_earliest(self):
        self.assertEqual(mo.order_cards([{"path": "a", "idea_date": None}])[1], [])

    def test_screens(self):
        f = mo.screen_flags("He was undiagnosed until his Adderall prescription")
        self.assertEqual(f, {"ADHD": False, "diagnos": True, "medication": True})
        self.assertEqual(mo.screen_group({"ADHD": False, "diagnos": False, "medication": True}), 0)
        self.assertEqual(mo.screen_group(f), 1)
        self.assertEqual(mo.screen_group({"ADHD": True, "diagnos": True, "medication": False}), 2)


TestParents = {"pantheon-of-selves": "identity-instability",
               "missed-diagnosis-right-thing-wrong-time": "late-life-diagnosis"}


@unittest.skipUnless(HAVE_DATA and (OUT / "tags_index_reconciled.json").exists(), "index not available")
class MigrationDryRun(unittest.TestCase):
    def test_idempotent_on_the_live_index_and_no_orphans(self):
        index = json.loads((OUT / "tags_index_reconciled.json").read_text(encoding="utf-8"))
        vocab = json.loads(FILES["motif_vocabulary_v3_draft.json"].read_text(encoding="utf-8"))
        cands = json.loads(FILES["motif_candidates.json"].read_text(encoding="utf-8"))
        rep = mv.migration_report(index, vocab, cands)  # raises if not idempotent
        self.assertEqual(rep["orphans"], {})
        self.assertEqual(rep["post_migration_counts_match_vocabulary"], {})
        parents = mv.parent_map(vocab)
        migrated = {p: dict(v, motifs=mv.migrate_motifs(v["motifs"], parents)[0]) for p, v in index.items()}
        self.assertEqual(sum(mv.migrate_motifs(v["motifs"], parents)[1]["changed"] for v in migrated.values()), 0)
        # candidates stay on their cards
        for c in cands:
            if c["card_path"]:  # a candidate with no tagged cards (remakes-vs-revivals) has none to keep
                self.assertIn(c["term"], migrated[c["card_path"]]["motifs"])


class Addendum7(unittest.TestCase):
    SEVEN = ["little-charges", "powerleveling", "no-boom-noting-vs-wanting", "no-could-no-try",
             "that-which-you-manifest-lies-in-front-of-you", "thermostat-theory", "four-33-as-active-engagement"]

    def test_seven_overrides_are_registered_with_origin_notes(self):
        for t in self.SEVEN:
            self.assertIn(t, mv.OVERRIDES)
            self.assertIn("overridden 2026-10-12", mv.OVERRIDES[t]["note"])
            self.assertIn("origin card", mv.OVERRIDES[t]["note"])
        self.assertTrue(mv.OVERRIDES["powerleveling"]["definition"].startswith("The writer treats standing or identity as a level"))
        self.assertIn("heterogeneous", mv.OVERRIDES["no-could-no-try"]["note"])

    @unittest.skipUnless(HAVE_DATA, "draft files not built yet")
    def test_written_draft_carries_the_seven_literal_definitions(self):
        vocab = {v["term"]: v for v in json.loads(FILES["motif_vocabulary_v3_draft.json"].read_text(encoding="utf-8"))}
        block = FILES["tagging_vocabulary_block_draft.txt"].read_text(encoding="utf-8")
        for t in self.SEVEN + ["adhd-water-level-canal", "pantheon-of-selves", "missed-diagnosis-right-thing-wrong-time"]:
            self.assertEqual(vocab[t]["definition"], effective(t))
            self.assertIn(f"{t}: {effective(t)}", block)
        self.assertEqual(len(vocab), 186)

    @unittest.skipUnless(HAVE_DATA, "draft files not built yet")
    def test_hijacking_candidate_record(self):
        cands = {c["term"]: c for c in json.loads(FILES["motif_candidates.json"].read_text(encoding="utf-8"))}
        c = cands["hijacking-the-familiar"]
        self.assertEqual(c["origin_card"], "Hijacking the Familiar (On Allusion, Homage, Parody, and Satire)")
        self.assertTrue(c["proposed_definition_if_promoted"].startswith("The writer uses a recognizable form"))
        self.assertEqual(c["status"], "candidate")
        vocab = {v["term"] for v in json.loads(FILES["motif_vocabulary_v3_draft.json"].read_text(encoding="utf-8"))}
        self.assertNotIn("hijacking-the-familiar", vocab)


class EponymousMatcher(unittest.TestCase):
    def cards(self):
        return [{"title": t, "tokens": mo.title_tokens(t), "removed": r, "path": t} for t, r in (
            ("Thermostat Theory (The Set Point for Happiness)", False), ("On the Thermostat Theory of Mood", False),
            ("The Dog-Shaped Hole", False), ("Hole Dog Shaped Extra", False), ("Unrelated Essay", False),
            ("Little Charges (On Needing to Feel Less Alone)", True))]

    def test_title_tokens_drop_parenthetical_punctuation_and_stopwords(self):
        self.assertEqual(mo.title_tokens("Thermostat Theory (The Set Point for Happiness)"), ["thermostat", "theory"])
        self.assertEqual(mo.title_tokens("4'33\" as Active Engagement"), ["433", "as", "active", "engagement"])
        self.assertEqual(mo.title_tokens("dog-shaped-hole", drop_parenthetical=False), ["dog", "shaped", "hole"])

    def test_exact_contained_close_none(self):
        m = mo.title_tokens("thermostat-theory", drop_parenthetical=False)
        self.assertEqual(mo.match_type(m, mo.title_tokens("Thermostat Theory (The Set Point)")), "exact")
        self.assertEqual(mo.match_type(m, mo.title_tokens("On the Thermostat Theory of Mood")), "contained")
        d = mo.title_tokens("dog-shaped-hole", drop_parenthetical=False)
        self.assertEqual(mo.match_type(d, mo.title_tokens("Hole Dog Shaped")), "close")
        self.assertIsNone(mo.match_type(m, mo.title_tokens("Unrelated Essay")))

    def test_find_matches_orders_exact_first_and_includes_removed_cards(self):
        eps = load_script_for_tests("motif_eponymous_cards")
        hits = eps.find_matches(mo.title_tokens("thermostat-theory", drop_parenthetical=False), self.cards())
        self.assertEqual([t for _c, t in hits], ["exact", "contained"])
        hits = eps.find_matches(mo.title_tokens("little-charges", drop_parenthetical=False), self.cards())
        self.assertEqual([(c["removed"], t) for c, t in hits], [(True, "exact")])
        self.assertEqual(eps.find_matches(mo.title_tokens("no-such-motif", drop_parenthetical=False), self.cards()), [])

    def test_drift_flag_uses_shared_content_words(self):
        self.assertTrue(mo.shares_content_word("The writer weighs breadth against depth", "He compares breadth and depth of interests"))
        self.assertFalse(mo.shares_content_word("The writer weighs breadth against depth", "A card about canal boats"))


def load_script_for_tests(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, ROOT / "py scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if __name__ == "__main__":
    unittest.main()


_A9_NAME = "Tagging and Resonance Prep — Addendum 9 (Approved Definition Overrides).md"


def _a9_text():
    for base in (paths.ARCHIVE / "Briefs and Documentation",):
        f = base / _A9_NAME
        if f.exists():
            return f.read_text(encoding="utf-8")
    return None


class Addendum9(unittest.TestCase):
    def test_37_overrides_match_the_addendum_text_exactly(self):
        text = _a9_text()
        if text is None:
            self.skipTest("Addendum 9 file not found")
        import re
        want = {}
        for blk in re.findall(r"```\n(.*?)```", text, re.S)[:2]:
            for line in blk.strip().splitlines():
                t, d = line.split(" | ", 1)
                want[t.strip()] = d.strip()
        self.assertEqual(len(want), 37)
        self.assertEqual(mv.OVERRIDES_ADDENDUM_9, want)
        self.assertNotIn("process-creation", mv.OVERRIDES_ADDENDUM_9)

    @unittest.skipUnless(HAVE_DATA, "draft files not present")
    def test_written_draft_applies_all_37_and_keeps_the_rest(self):
        vocab = {v["term"]: v for v in json.loads(FILES["motif_vocabulary_v3_draft.json"].read_text(encoding="utf-8"))}
        self.assertEqual(len(vocab), 186)
        self.assertEqual(list(vocab), sorted(vocab))
        for t, d in mv.OVERRIDES_ADDENDUM_9.items():
            self.assertEqual(vocab[t]["definition"], d, t)
            self.assertIn("Addendum 9", vocab[t]["notes"], t)
        for t, o in mv.OVERRIDES.items():
            if t not in mv.OVERRIDES_ADDENDUM_9:
                self.assertEqual(vocab[t]["definition"], o["definition"], t)
        self.assertEqual(vocab["process-creation"]["definition"].startswith("A specific form of"), False)
        for v in vocab.values():
            self.assertFalse(v["definition"].startswith("A specific form of"), v["term"])
            self.assertNotIn("(sub-case of", v["definition"])
        for t in ("missed-diagnosis-right-thing-wrong-time", "pantheon-of-selves"):
            self.assertIn("Narrower than", vocab[t]["definition"])
            self.assertIn("The pipeline adds", vocab[t]["definition"])
            self.assertTrue(vocab[t]["parent"] and vocab[t]["co_tag_parent"])

    @unittest.skipUnless(HAVE_DATA, "draft files not present")
    def test_candidates_are_11_and_remakes_is_cardless_and_not_in_the_vocabulary_or_block(self):
        cands = {c["term"]: c for c in json.loads(FILES["motif_candidates.json"].read_text(encoding="utf-8"))}
        self.assertEqual(len(cands), 11)
        r = cands["remakes-vs-revivals"]
        self.assertIsNone(r["card_path"])
        self.assertTrue(r["origin_card_uid"] and r["proposed_definition_if_promoted"])
        vocab = {v["term"] for v in json.loads(FILES["motif_vocabulary_v3_draft.json"].read_text(encoding="utf-8"))}
        block = FILES["tagging_vocabulary_block_draft.txt"].read_text(encoding="utf-8")
        self.assertNotIn("remakes-vs-revivals", vocab)
        self.assertNotIn("remakes-vs-revivals", block)
        for t in ("cover-charge", "coming-out-as-living-truthfully", "we-rotate-leading-roles"):
            self.assertTrue(cands[t].get("origin_card") or cands[t].get("origin_cards"), t)
            self.assertTrue(cands[t]["proposed_definition_if_promoted"], t)
            self.assertEqual(cands[t]["status"], "candidate")

    def test_origin_uids_exist_in_the_card_uid_index(self):
        if not paths.CARD_UID_INDEX.exists():
            self.skipTest("no card_uid_index")
        live = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()}
        uids = [o["card_uid"] for o in mv.CANDIDATE_EXTRAS["cover-charge"]["origin_cards"]]
        uids += [mv.CANDIDATE_EXTRAS[t]["origin_card_uid"] for t in ("coming-out-as-living-truthfully", "we-rotate-leading-roles")]
        uids += [n["origin_card_uid"] for n in mv.NEW_CANDIDATES]
        for u in uids:
            self.assertIn(u, live)

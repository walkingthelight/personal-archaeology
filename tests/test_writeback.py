"""Resonance write-back (close-out brief, Steps 4-5): the final-list assembly, the reciprocal records, and the extended Phase B apply tool. Synthetic data only."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pa import holds, snapshot_gate, writeback as wb  # noqa: E402

spec = importlib.util.spec_from_file_location("apply", ROOT / "py scripts" / "step2_apply_reciprocal_edits.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

CARD = """Category: Essays
Card Created Date: 2026-08-04
Card Modified Date: 2026-09-01
Card UID: u1

# Card One

## Summary
A summary.

## Source Files
- x | livejournal | whole | n | source-uid:00000000-0000-0000-0000-000000000000

## Open Questions
1. First?
2. Second?
3. Third?
4. Fourth?
5. Fifth?
"""
NOTE = "**Connection to Card Two:** Both say the same specific thing."


def req(eligible=True, sim=0.7, mech="Both say X.", members=("A.md", "B.md"), uids=("ua", "ub")):
    return {"write_back_eligible": eligible, "members": list(members), "card_uids": list(uids), "similarity": sim, "similarity_band": "0.65+",
            "record": {"shared_mechanism": mech, "confidence": "high"}}


class Assemble(unittest.TestCase):
    def test_eligible_minus_holds_minus_likely_duplicates_plus_extras(self):
        reqs = {"p1": req(), "p2": req(sim=0.6), "p3": req(sim=0.5), "p4": req(eligible=False), "p5": req(sim=0.4, uids=("ux", "uy"))}
        pairs, d = wb.assemble(reqs, {"p2"}, {frozenset(("ux", "uy"))}, extras=[{"custom_id": "e1", "members": ["C.md", "D.md"], "card_uids": ["uc", "ud"], "similarity": 0.55,
                                                                                   "band": "0.55-0.60", "shared_mechanism": "Extra."}, {"custom_id": "p2", "members": ["A.md", "B.md"]}])
        self.assertEqual([p["custom_id"] for p in pairs], ["p1", "p3", "e1"])  # p2 held (even as an extra), p4 not eligible, p5 a likely duplicate
        self.assertEqual(d, {"eligible_full_run_confirms": 4, "minus_already_written": 0, "minus_open_pair_holds": 1, "minus_likely_duplicates": 1, "from_the_full_run": 2,
                             "plus_desktop_approved_extras": 1, "final": 3})

    def test_pairs_in_the_applied_ledger_are_never_listed_again(self):
        pairs, d = wb.assemble({"p1": req(), "p2": req(sim=0.6)}, set(), set(), extras=[{"custom_id": "p1", "members": ["A.md", "B.md"]}], written={"p1"})
        self.assertEqual([p["custom_id"] for p in pairs], ["p2"])
        self.assertEqual((d["eligible_full_run_confirms"], d["minus_already_written"], d["final"]), (2, 1, 1))

    def test_load_written_reads_the_ledger_and_tolerates_a_missing_file(self):
        with tempfile.TemporaryDirectory() as dd:
            f = Path(dd) / "ledger.jsonl"
            self.assertEqual(wb.load_written(f), set())
            f.write_text(json.dumps({"pair_id": "p1"}) + "\n" + json.dumps({"pair_id": "p2"}) + "\n")
            self.assertEqual(wb.load_written(f), {"p1", "p2"})

    def test_a_card_level_hold_does_not_block_a_pair_by_itself(self):
        # holds on cards are not consulted here: only pair holds and likely duplicates decide
        pairs, _ = wb.assemble({"p1": req()}, set(), set())
        self.assertEqual(len(pairs), 1)


class Records(unittest.TestCase):
    def test_two_reciprocal_records_in_the_existing_note_format_with_no_quotes(self):
        pairs = [{"custom_id": "p1", "members": ["A.md", "B.md"], "shared_mechanism": "Both  say\nX."}]
        recs, problems = wb.build_records(pairs, {"A.md": "Card One", "B.md": "Card Two"})
        self.assertEqual(problems, [])
        self.assertEqual(recs, [{"target_file": "A.md", "note": "**Connection to Card Two:** Both say X.", "pair_id": "p1"},
                                {"target_file": "B.md", "note": "**Connection to Card One:** Both say X.", "pair_id": "p1"}])

    def test_a_missing_title_is_reported_and_the_pair_is_not_half_written(self):
        recs, problems = wb.build_records([{"custom_id": "p1", "members": ["A.md", "B.md"], "shared_mechanism": "m"}], {"A.md": "Card One"})
        self.assertEqual(recs, [])
        self.assertIn("p1", problems[0])

    def test_open_questions_header_check_and_the_over_eight_report(self):
        self.assertIsNone(wb.oq_structure_problem(CARD))
        self.assertIn("no '## Open Questions'", wb.oq_structure_problem(CARD.replace("## Open Questions", "## Questions")))
        recs = [{"target_file": "A.md", "note": "n"}] * 3 + [{"target_file": "B.md", "note": "n"}]
        self.assertEqual(wb.cards_over(recs, cap=8, existing_items={"A.md": 6, "B.md": 6}), {"A.md": 9})  # reported, never capped


class ApplyTool(unittest.TestCase):
    def test_the_note_goes_at_the_end_of_the_open_questions_list_even_when_a_later_section_follows(self):
        tail = CARD + "\n## Source\nLiveJournal post `1`.\n"
        out = ap.append_open_question(tail, NOTE)
        self.assertIn(f"5. Fifth?\n6. {NOTE}\n\n## Source\nLiveJournal post `1`.\n", out)
        self.assertTrue(ap.only_one_item_added(tail, out))

    def test_a_standard_card_gets_the_same_result_as_before(self):
        out = ap.append_open_question(CARD, NOTE)
        self.assertEqual(out, CARD.rstrip("\n") + f"\n6. {NOTE}\n")

    def test_the_next_number_comes_from_the_list_not_from_numbered_text_elsewhere(self):
        card = CARD.replace("A summary.", "A summary.\n\n1. one\n2. two\n9. nine in the text")
        self.assertIn(f"\n6. {NOTE}", ap.append_open_question(card, NOTE))

    def test_no_header_returns_none(self):
        self.assertIsNone(ap.append_open_question(CARD.replace("## Open Questions", "## Questions"), NOTE))

    def test_the_only_one_item_check_catches_any_other_change(self):
        good = ap.set_modified(ap.append_open_question(CARD, NOTE), "2026-10-14")
        self.assertTrue(ap.only_one_item_added(CARD, good))
        self.assertFalse(ap.only_one_item_added(CARD, good.replace("A summary.", "A changed summary.")))
        self.assertFalse(ap.only_one_item_added(CARD, good + "7. a second item\n"))
        self.assertFalse(ap.only_one_item_added(CARD, CARD))

    def run_tool(self, d, records, *extra):
        cat = Path(d) / "cat"
        (cat / "Essays").mkdir(parents=True, exist_ok=True)
        for name in ("A", "B"):
            f = cat / "Essays" / f"{name}.md"
            if not f.exists():
                f.write_text(CARD, encoding="utf-8")
        inp = Path(d) / "in.jsonl"
        inp.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
        ap.ARCHIVE_ROOT = cat
        sys.argv = ["x", "--input", str(inp), *extra]
        ap.main()
        return cat

    def test_dry_run_is_the_default_and_apply_writes_with_backup_and_the_modified_date_and_is_idempotent(self):
        recs = [{"target_file": "Essays/A.md", "note": NOTE, "pair_id": "p1"}]
        with tempfile.TemporaryDirectory() as d:
            cat = self.run_tool(d, recs)  # no --apply
            self.assertEqual((cat / "Essays/A.md").read_text(), CARD)
            bk = Path(d) / "bk"
            self.run_tool(d, recs, "--apply", "--skip-snapshot-check", "--backup-dir", str(bk), "--bump-modified", "2026-10-14")
            new = (cat / "Essays/A.md").read_text()
            self.assertIn(f"6. {NOTE}", new)
            self.assertIn("Card Modified Date: 2026-10-14", new)
            self.assertEqual((bk / "Essays/A.md").read_text(), CARD)  # backed up first
            self.run_tool(d, recs, "--apply", "--skip-snapshot-check", "--bump-modified", "2026-10-15")
            self.assertEqual((cat / "Essays/A.md").read_text(), new)  # a second run adds nothing and does not touch the date

    def test_a_pair_with_an_open_hold_is_skipped(self):
        recs = [{"target_file": "Essays/A.md", "note": NOTE, "pair_id": "pHELD"}, {"target_file": "Essays/B.md", "note": NOTE.replace("Two", "One"), "pair_id": "pFREE"}]
        with tempfile.TemporaryDirectory() as d:
            hf = Path(d) / "holds.jsonl"
            holds.append([holds.make_row("HELD5", "pair", "pHELD", "l", "r", "b", "o", "d", "s")], hf)
            holds.FILE = hf
            try:
                cat = self.run_tool(d, recs, "--apply", "--skip-snapshot-check", "--check-holds")
            finally:
                holds.FILE = holds.paths.ARCHIVE_INDEX / "not_ready_holds.jsonl"
            self.assertEqual((cat / "Essays/A.md").read_text(), CARD)
            self.assertIn("6. **Connection to Card One:**", (cat / "Essays/B.md").read_text())

    def test_apply_refuses_without_a_fresh_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            orig = snapshot_gate.SNAPSHOT_DIR
            snapshot_gate.SNAPSHOT_DIR = Path(d) / "none"
            try:
                with self.assertRaises(SystemExit) as cm:
                    self.run_tool(d, [{"target_file": "Essays/A.md", "note": NOTE}], "--apply")
                self.assertIn("REFUSED", str(cm.exception))
                self.assertEqual((Path(d) / "cat/Essays/A.md").read_text(), CARD)
            finally:
                snapshot_gate.SNAPSHOT_DIR = orig


if __name__ == "__main__":
    unittest.main()

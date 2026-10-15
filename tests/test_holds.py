"""'Not ready for print' registry and write-back readiness tiers (Carlos, 2026-10-14). Synthetic data only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa import holds, writeback_readiness as wr  # noqa: E402

R = holds.make_row


class Registry(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = Path(self.d.name) / "holds.jsonl"

    def tearDown(self):
        self.d.cleanup()

    def test_append_is_idempotent_and_holds_are_found_by_kind(self):
        rows = [R("HELD5", "pair", "n75_a", "A / B", "why", "Desktop decides", "Desktop", "2026-10-14", "src"),
                R("HANDLE-RERUN", "card", "uid1", "Card One", "why", "rerun", "Desktop", "2026-10-14", "src")]
        self.assertEqual(holds.append(rows, self.f), 2)
        self.assertEqual(holds.append(rows, self.f), 0)  # a second run adds nothing
        self.assertEqual(len(self.f.read_text().splitlines()), 2)
        self.assertTrue(holds.is_held("pair", "n75_a", self.f))
        self.assertFalse(holds.is_held("card", "n75_a", self.f))  # kinds are separate key spaces
        self.assertTrue(holds.is_held("card", "uid1", self.f))

    def test_a_release_is_an_appended_row_and_the_history_stays(self):
        holds.append([R("HELD5", "pair", "n75_a", "A / B", "why", "x", "Desktop", "2026-10-14", "src")], self.f)
        holds.append([holds.release_row("HELD5:n75_a", "Desktop", "pair reread and approved", "2026-10-15")], self.f)
        self.assertFalse(holds.is_held("pair", "n75_a", self.f))
        cur = holds.load(self.f)["HELD5:n75_a"]
        self.assertEqual((cur["status"], cur["released_by"], cur["label"]), ("released", "Desktop", "A / B"))  # the release row inherits the original fields
        self.assertEqual(len(self.f.read_text().splitlines()), 2)  # nothing was rewritten

    def test_partition_skips_only_open_holds(self):
        holds.append([R("G", "pair", "p2", "l", "r", "b", "o", "d", "s")], self.f)
        ready, held = holds.partition(["p1", "p2", "p3"], "pair", lambda x: x, self.f)
        self.assertEqual((ready, held), (["p1", "p3"], ["p2"]))

    def test_group_rows_count_in_the_summary(self):
        holds.append([R("FB-REPLIES", "group", "x", "Facebook replies", "r", "b", "Desktop", "d", "f.jsonl", count=3891)], self.f)
        self.assertEqual(holds.summary(self.f)["FB-REPLIES"]["items"], 3891)

    def test_a_missing_file_is_an_empty_registry(self):
        self.assertEqual(holds.load(Path(self.d.name) / "nope.jsonl"), {})


class Readiness(unittest.TestCase):
    sentences = {"A.md": ["A comment from paladincub21 says the moon is round."], "B.md": []}

    def tier(self, qa, qb, mech, handle_paths, held=None):
        return wr.classify({"quote_a": qa, "quote_b": qb, "shared_mechanism": mech}, ["A.md", "B.md"], handle_paths, lambda p: self.sentences.get(p, []), held)[0]

    def test_tiers(self):
        self.assertEqual(self.tier("the moon is round and bright", "water is wet and clear", "Both describe plain facts.", set()), "ready")
        self.assertEqual(self.tier("the moon is round and bright", "water is wet and clear", "Both describe plain facts.", {"B.md"}), "handle-card-clean")
        self.assertEqual(self.tier("q", "q2", "The commenter says it.", {"A.md"}), "blocked")  # handle word in the mechanism
        self.assertEqual(self.tier("paladincub21 says it", "q2", "m", {"A.md"}), "blocked")  # handle word in a quote
        self.assertEqual(self.tier("the moon is round", "q2", "m", {"A.md"}), "blocked")  # the quote sits inside a handle sentence
        self.assertEqual(self.tier("a", "b", "m", set(), held="Desktop hold list"), "held")


if __name__ == "__main__":
    unittest.main()

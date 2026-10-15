"""Part 9 builder helpers (resonance_shapeb_v3_build.py) and the source-uid gap report on synthetic data. No API calls."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "py scripts"))


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "py scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


b = load("resonance_shapeb_v3_build")
gap = load("source_uid_gap_report")


def fake_manifest():
    m = {}
    for band, sims in (("0.65+", [0.7, 0.8]), ("0.60-0.65", [0.61] * 40), ("0.55-0.60", [0.56] * 35), ("0.50-0.55", [0.51] * 50)):
        for i, s in enumerate(sims):
            m[f"{band}-{i}"] = {"similarity_band": band, "similarity": s, "members": ["a", "b"], "payload": "x" * 200}
    return m


class Pilot(unittest.TestCase):
    def test_max_tokens_is_8192_in_all_request_files(self):
        """Addendum 8 H3: the constant, and the three request files already built from it, carry 8192."""
        self.assertEqual(b.MAX_TOKENS, 8192)
        from pa import paths
        for name in ("resonance_new75_requests_v3.json", "resonance_new75_pilot_requests_v3.json",
                     "resonance_new75_shapeb_requests_v3_sample5.json"):
            f = paths.ARCHIVE_INDEX / name
            if not f.exists():
                self.skipTest(f"{name} not built")
            self.assertEqual({r["params"]["max_tokens"] for r in json.loads(f.read_text())}, {8192})

    def test_bands_deterministic_and_subset(self):
        m = fake_manifest()
        p1, p2 = b.stratified_pilot(m), b.stratified_pilot(m)
        self.assertEqual(p1, p2)
        self.assertTrue(set(p1) <= set(m))
        counts = {band: sum(1 for c in p1 if m[c]["similarity_band"] == band) for band in b.BANDS}
        self.assertEqual(counts, {"0.65+": 2, "0.60-0.65": 30, "0.55-0.60": 30, "0.50-0.55": 30})

    def test_a_different_seed_changes_the_draw(self):
        m = fake_manifest()
        self.assertNotEqual(b.stratified_pilot(m), b.stratified_pilot(m, seed=1))

    def test_subset_assertion_fires(self):
        m = fake_manifest()
        orig = b.random.Random
        try:
            class Bad(orig):
                def sample(self, pop, k):
                    return ["not-in-manifest"] * k
            b.random.Random = Bad
            with self.assertRaises(AssertionError):
                b.stratified_pilot(m)
        finally:
            b.random.Random = orig


class Slices(unittest.TestCase):
    def test_slices_stay_under_the_limit_and_cover_everything(self):
        m = fake_manifest()
        sl = b.manifest_slices(m, limit=5000)
        self.assertGreater(len(sl), 1)
        for s in sl:
            self.assertLessEqual(len(json.dumps(s, ensure_ascii=False, indent=1).encode()), 5000)
        self.assertEqual({k for s in sl for k in s}, set(m))


class Pairs(unittest.TestCase):
    def test_exclusions(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rows = [{"card_a": f"a{i}", "card_b": f"b{i}", "similarity": 0.6, "mutual_nn": True} for i in range(4)]
            (d / "pairs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            flags = [{"card_a": "a0", "card_b": "b0", "kind": "same-source"}, {"card_a": "b1", "card_b": "a1", "kind": "heuristic-identifier-match"}]
            (d / "flags.jsonl").write_text("".join(json.dumps(r) + "\n" for r in flags))
            self.assertEqual(len(b.pair_set(d / "pairs.jsonl", d / "flags.jsonl", True)[0]), 2)
            self.assertEqual(len(b.pair_set(d / "pairs.jsonl", d / "flags.jsonl", False)[0]), 3)

    def test_custom_id_is_order_independent_and_stable(self):
        self.assertEqual(b.custom_id_for("u1", "u2"), b.custom_id_for("u2", "u1"))
        self.assertTrue(b.custom_id_for("u1", "u2").startswith("n75_") and len(b.custom_id_for("u1", "u2")) == 28)


class GapReport(unittest.TestCase):
    def test_gap_lines_split_by_created_date(self):
        card = "Card Created Date: %s\nCard UID: u\n\n# T\n\n## Source Files\n- `1` | livejournal | whole | n | source-uid:aaaaaaaa-0000-0000-0000-000000000001\n- `x.txt` | vlog | whole | n\n"
        rows, total = gap.gap_lines({"Essays/a.md": card % "2026-09-08", "Fiction/b.md": card % "2026-10-03"})
        self.assertEqual(total, 4)
        self.assertEqual([(r[0], r[1], r[2]) for r in rows], [("Essays/a.md", "2026-09-08", "vlog"), ("Fiction/b.md", "2026-10-03", "vlog")])


if __name__ == "__main__":
    unittest.main()

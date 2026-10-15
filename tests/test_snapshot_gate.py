"""Snapshot gate (Carlos, 2026-10-14): no bulk card edit without a recent snapshot that includes the cards and is newer than every card change."""
import datetime
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa import snapshot_gate as sg  # noqa: E402


def make(d, includes_catalog=True, age_hours=1.0, card_age_hours=5.0):
    """A fake archive: a Catalog with one card, and a snapshot directory with a manifest. -> (catalog, snapdir, now_epoch)."""
    now = datetime.datetime.now().timestamp()
    cat, snaps = Path(d) / "Catalog", Path(d) / "snaps"
    (cat / "Essays").mkdir(parents=True)
    (snaps).mkdir()
    card = cat / "Essays" / "A.md"
    card.write_text("x", encoding="utf-8")
    os.utime(card, (now - card_age_hours * 3600,) * 2)
    snap = snaps / "personal_archaeology_snapshot_2026-10-14.tar.zst"
    snap.write_bytes(b"")
    members = (["Catalog"] if includes_catalog else []) + ["Archive Index"]
    m = sg.build_manifest(snap, members, 3, cat, now=datetime.datetime.fromtimestamp(now - age_hours * 3600).astimezone())
    sg.manifest_path_for(snap).write_text(json.dumps(m), encoding="utf-8")
    return cat, snaps, now


class Gate(unittest.TestCase):
    def test_a_fresh_snapshot_that_includes_the_cards_passes(self):
        with tempfile.TemporaryDirectory() as d:
            cat, snaps, now = make(d)
            m = sg.require_snapshot(cat, snaps, now_epoch=now)
            self.assertTrue(m["includes_catalog"])
            self.assertEqual(m["catalog_cards"], 1)

    def test_no_manifest_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(sg.SnapshotRequired):
                sg.require_snapshot(Path(d), Path(d))

    def test_a_snapshot_without_catalog_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            cat, snaps, now = make(d, includes_catalog=False)
            with self.assertRaisesRegex(sg.SnapshotRequired, "does not include Catalog"):
                sg.require_snapshot(cat, snaps, now_epoch=now)

    def test_an_old_snapshot_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            cat, snaps, now = make(d, age_hours=30, card_age_hours=40)
            with self.assertRaisesRegex(sg.SnapshotRequired, "hours old"):
                sg.require_snapshot(cat, snaps, now_epoch=now)

    def test_a_card_changed_after_the_snapshot_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            cat, snaps, now = make(d, age_hours=3, card_age_hours=1)
            with self.assertRaisesRegex(sg.SnapshotRequired, "card changed after"):
                sg.require_snapshot(cat, snaps, now_epoch=now)

    def test_the_newest_manifest_is_used(self):
        with tempfile.TemporaryDirectory() as d:
            cat, snaps, now = make(d)
            (snaps / "personal_archaeology_snapshot_2026-01-01.manifest.json").write_text(json.dumps({"includes_catalog": False, "created_epoch": 0}))
            self.assertTrue(sg.latest_manifest(snaps)["includes_catalog"])  # 2026-10-14 sorts after 2026-01-01


class ApplyRefuses(unittest.TestCase):
    def test_the_apply_script_refuses_without_a_snapshot(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("hca", Path(__file__).resolve().parents[1] / "py scripts" / "handle_correction_apply.py")
        hca = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hca)
        with tempfile.TemporaryDirectory() as d:
            orig = sg.SNAPSHOT_DIR
            sg.SNAPSHOT_DIR = Path(d)  # an empty snapshot directory
            hca.load_plan = lambda: {"c": {"path": "x.md", "status": "change", "edits": [{"n": 1, "section": "summary", "original": "a", "corrected": "b"}]}}
            sys.argv = ["handle_correction_apply.py", "--apply"]
            try:
                self.assertEqual(hca.main(), 1)  # REFUSED before touching anything
            finally:
                sg.SNAPSHOT_DIR = orig


if __name__ == "__main__":
    unittest.main()

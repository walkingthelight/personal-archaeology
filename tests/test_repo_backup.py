"""repo_backup.py: dated git bundles in a sync folder. Uses throwaway git repos in temp folders; touches neither the real repo's data nor iCloud."""
import datetime
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("rb", Path(__file__).resolve().parents[1] / "py scripts" / "repo_backup.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)


def make_repo(d):
    repo = Path(d) / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "T")
    (repo / "a.txt").write_text("one")
    run("add", "."), run("commit", "-q", "-m", "first")
    return repo, run


class Backup(unittest.TestCase):
    def test_write_verify_restore_skip_and_prune(self):
        with tempfile.TemporaryDirectory() as d:
            repo, run = make_repo(d)
            dest = Path(d) / "dest"
            t0 = datetime.datetime(2026, 10, 14, 12, 0, 0)
            p = rb.plan(repo, dest, keep=2, now=t0)
            self.assertEqual(p["action"], "write")
            self.assertRegex(p["name"], rb.NAME_RE)
            final = rb.write_bundle(repo, dest, p["name"])
            self.assertTrue(final.exists())
            self.assertTrue(rb.verify_restore(final, repo))  # a clone of the bundle has the same HEAD and commit count
            self.assertEqual(rb.plan(repo, dest, keep=2, now=t0)["action"], "skip")  # HEAD unchanged: nothing to do
            self.assertEqual(rb.plan(repo, dest, keep=2, force=True, now=t0 + datetime.timedelta(minutes=1))["action"], "write")
            # two more commits -> bundles 2 and 3; with keep=2 the oldest is pruned
            for i, mins in ((2, 5), (3, 10)):
                (repo / "a.txt").write_text(str(i))
                run("commit", "-q", "-am", f"c{i}")
                pl = rb.plan(repo, dest, keep=2, now=t0 + datetime.timedelta(minutes=mins))
                rb.write_bundle(repo, dest, pl["name"])
            pl = rb.plan(repo, dest, keep=2, force=True, now=t0 + datetime.timedelta(minutes=20))
            self.assertEqual(len(pl["prune"]), 2)  # 3 existing + 1 new, keep 2 -> the 2 oldest go
            self.assertEqual(pl["prune"], [b[0] for b in rb.bundles_in(dest)][:2])

    def test_a_bundle_is_never_left_half_written_in_the_destination(self):
        with tempfile.TemporaryDirectory() as d:
            repo, _ = make_repo(d)
            dest = Path(d) / "dest"
            rb.write_bundle(repo, dest, "scripts_repo_2026-10-14_120000_abcdef0.bundle")
            self.assertEqual([f.name for f in dest.iterdir()], ["scripts_repo_2026-10-14_120000_abcdef0.bundle"])  # no temp file beside it

    def test_unrelated_files_in_the_folder_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "README.txt").write_text("x")
            (Path(d) / "other.bundle").write_text("x")
            self.assertEqual(rb.bundles_in(d), [])


if __name__ == "__main__":
    unittest.main()

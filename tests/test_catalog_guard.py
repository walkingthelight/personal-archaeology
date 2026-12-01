"""Journaling summary cards live in Catalog/Journaling/ but are not idea cards: every script that reads the
whole Catalog as idea cards must skip that folder (Carlos, 2026-11-29)."""
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Reads of the whole Catalog root that must skip Journaling/. The two snapshot files are exempt on purpose:
# a backup has to cover the Journaling cards too.
RAW_SCAN = re.compile(r'(?<![\w.])(paths\.CATALOG|IDEAS_DIR|IDEAS|CATALOG|CAT)\.rglob\(([\'"])\*\.md\2\)')
EXEMPT = {"py scripts/project_archive_snapshot.py", "pa/snapshot_gate.py"}
GUARD = ('[_p for _p in {n}.rglob("*.md") if _p.relative_to({n}).parts[0] != "Journaling" and "Card Type: Summary" '
         'not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]')


class Guard(unittest.TestCase):
    def test_no_script_reads_the_whole_catalog_without_skipping_journaling(self):
        bad = []
        for base in ("py scripts", "pa", "tests"):
            for p in (ROOT / base).rglob("*.py"):
                rel = str(p.relative_to(ROOT))
                if rel in EXEMPT or p.name == "test_catalog_guard.py":
                    continue
                for ln, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                    if RAW_SCAN.search(line) and '!= "Journaling"' not in line:
                        bad.append(f"{rel}:{ln}")
        self.assertEqual(bad, [], "unguarded Catalog scans (skip Journaling/ like the others)")

    def test_the_guard_expression_skips_only_the_journaling_folder(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel in ("Essays/A/x.md", "Fiction/y.md", "_TBD/z.md", "top.md", "Conversation/Bryan/idea.md", "Journaling/2024/03_MARCH/j.md",
                        "Journaling/_undated/u.md", "Conversation/Self/summary.md"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("Card Type: Summary\nx" if "summary" in rel else "x")
            got = eval(GUARD.format(n="root"))
            self.assertEqual(sorted(str(p.relative_to(root)) for p in got),
                             ["Conversation/Bryan/idea.md", "Essays/A/x.md", "Fiction/y.md", "_TBD/z.md", "top.md"])


if __name__ == "__main__":
    unittest.main()

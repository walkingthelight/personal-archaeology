"""Script headers and the generated inventory must stay honest.

  * every script/module has valid `Project:` / `Status:` / `Needs:` headers (Python: module docstring;
    shell: comments after the shebang), `Status:` starts with a known word, and `Needs:` mentions every
    third-party package / external program / key / service the code actually uses;
  * INVENTORY.md is exactly what `py scripts/gen_inventory.py` would generate.

If this fails: fix the header it names, or regenerate with  python3 "py scripts/gen_inventory.py".

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("gen_inventory", ROOT / "py scripts" / "gen_inventory.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)


class Headers(unittest.TestCase):
    def test_every_script_has_valid_headers_and_truthful_needs(self):
        self.assertEqual(gen.problems(gen.all_records()), [])

    def test_the_inventory_covers_everything_live(self):
        recs = gen.all_records()
        rels = {r["rel"] for r in recs}
        self.assertIn("py scripts/pa_batch.py", rels)
        self.assertIn("pa/models.py", rels)
        self.assertIn("_shell scripts/setup_env.sh", rels)
        self.assertGreaterEqual(len(recs), 220)


class Inventory(unittest.TestCase):
    def test_inventory_md_is_current(self):
        current = (ROOT / "INVENTORY.md").read_text(encoding="utf-8")
        self.assertEqual(current, gen.render(gen.all_records()),
                         'INVENTORY.md is stale — run: python3 "py scripts/gen_inventory.py"')


if __name__ == "__main__":
    unittest.main()

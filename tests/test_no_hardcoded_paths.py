"""Live code gets archive and drive locations from pa/paths.py, never from string literals.

  * no live script / pa module / lib module has a string literal starting with /Users/carlosdeleon/ or
    /Volumes/ (docstrings excepted; pa/paths.py itself is the one place they live);
  * every `paths.NAME` a script uses exists in pa/paths.py and is imported (`from pa import paths`).

If the first fails: add the location to pa/paths.py (or use an existing constant) instead of writing the path.

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import ast
import glob
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pa import paths  # noqa: E402

LIVE = [Path(p) for pat in ("py scripts/*.py", "py scripts/*/*.py", "pa/**/*.py", "lib/*.py")
        for p in glob.glob(str(ROOT / pat), recursive=True) if "__pycache__" not in p]
# gen_inventory.py compares against the "/Users/carlosdeleon/" prefix as a *string test*, not a location
NOT_LOCATIONS = {"py scripts/gen_inventory.py"}
LITERAL = re.compile(r"^(/Users/carlosdeleon|/Volumes)/")


def docstring_node(tree):
    b = tree.body
    return b[0].value if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) else None


class NoHardcodedPaths(unittest.TestCase):
    def test_no_path_literals_in_live_code(self):
        offenders = []
        for p in LIVE:
            rel = str(p.relative_to(ROOT))
            if rel in NOT_LOCATIONS or rel == "pa/paths.py":
                continue
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
            doc = docstring_node(tree)
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n is not doc \
                        and "\n" not in n.value and LITERAL.match(n.value):
                    offenders.append(f"{rel}:{n.lineno} {n.value[:70]}")
        self.assertEqual(offenders, [], "hardcoded path literal — use pa/paths.py")

    def test_every_paths_reference_exists_and_is_imported(self):
        problems = []
        for p in LIVE:
            rel = str(p.relative_to(ROOT))
            if rel == "pa/paths.py":
                continue
            src = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(src)
            used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
                    and isinstance(n.value, ast.Name) and n.value.id == "paths"}
            if not used:
                continue
            if not re.search(r"(?m)^from pa import .*\bpaths\b", src):
                problems.append(f"{rel}: uses paths.* but does not `from pa import paths`")
            for name in sorted(used):
                if not hasattr(paths, name):
                    problems.append(f"{rel}: paths.{name} does not exist in pa/paths.py")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()

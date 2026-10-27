"""Guards that keep the environment documentation honest. Static checks only — nothing is installed
and no API is called.

  * every third-party package imported by live code is declared in requirements.txt or
    requirements-optional.txt;
  * every non-comment line of requirements.txt is one actually used by live code;
  * no Claude model ID is written as a literal in live code outside pa/models.py;
  * setup_env.sh points at files that exist.

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE = [p for pat in ("py scripts/**/*.py", "pa/**/*.py", "lib/**/*.py") for p in ROOT.glob(pat) if "__pycache__" not in p.parts]
LOCAL = {p.stem for p in ROOT.glob("py scripts/**/*.py")} | {"pa", "lib", "tests", "fakes", "scenarios"}
# import name -> distribution name in requirements files
PIP_NAME = {"PIL": "pillow", "docx": "python-docx"}


def third_party_imports():
    found = {}
    for p in LIVE:
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8", errors="replace"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for m in names:
                if m not in sys.stdlib_module_names and m not in LOCAL:
                    found.setdefault(m, set()).add(str(p.relative_to(ROOT)))
    return found


def declared(path):
    out = set()
    for line in (ROOT / path).read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            out.add(re.split(r"[<>=!~\[ ]", line, 1)[0].lower().replace("_", "-"))
    return out


class Requirements(unittest.TestCase):
    def test_every_third_party_import_is_declared(self):
        decl = declared("requirements.txt") | declared("requirements-optional.txt")
        missing = {m: sorted(f)[:2] for m, f in third_party_imports().items()
                   if PIP_NAME.get(m, m).lower().replace("_", "-") not in decl}
        self.assertEqual(missing, {}, "imported but not in requirements*.txt")

    def test_core_requirements_are_all_used(self):
        used = {PIP_NAME.get(m, m).lower().replace("_", "-") for m in third_party_imports()}
        unused = declared("requirements.txt") - used
        self.assertEqual(unused, set(), "in requirements.txt but never imported by live code")


class Models(unittest.TestCase):
    def test_no_model_id_literals_outside_pa_models(self):
        offenders = []
        for p in LIVE:
            if p.name == "models.py" and p.parent.name == "pa":
                continue
            for node in ast.walk(ast.parse(p.read_text(encoding="utf-8", errors="replace"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch(r"claude-[a-z0-9.\-]+", node.value):
                    offenders.append(f"{p.relative_to(ROOT)}:{node.lineno} {node.value}")
        self.assertEqual(offenders, [], "use pa.models constants instead of model ID literals")

    def test_pinned_values_are_unchanged(self):
        sys.path.insert(0, str(ROOT))
        from pa import models
        self.assertEqual((models.SONNET, models.SONNET_5, models.OPUS, models.OPUS_5), ("claude-sonnet-5-5", "claude-sonnet-5", "claude-opus-5-5", "claude-opus-5"))


class SetupScript(unittest.TestCase):
    def test_setup_script_references_existing_files(self):
        text = (ROOT / "_shell scripts" / "setup_env.sh").read_text(encoding="utf-8")
        names = [n for n in re.findall(r'"\$REPO_DIR/([A-Za-z0-9_.\-]+)"', text) if n.endswith(".txt")]
        self.assertEqual(sorted(names), ["requirements-optional.txt", "requirements.txt"])
        for name in names:        # (.venv is created by the script, so it is not checked)
            self.assertTrue((ROOT / name).exists(), name)


if __name__ == "__main__":
    unittest.main()

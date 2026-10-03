#!/usr/bin/env python3
"""Generate INVENTORY.md from every script's header, so the inventory cannot drift from the code.

Each script carries three header lines (module docstring for Python, comments after the shebang for
shell): `Project:`, `Status:` and `Needs:` (see docs/CONVENTIONS.md #1). This reads them, plus the
first descriptive line of the docstring, and writes a table grouped by project. It also derives each
Python script's real needs from its code (third-party imports, external programs, API key, Ollama,
external drives) so a stale `Needs:` line is caught.

Covers: py scripts/, pa/, lib/, _shell scripts/. `_deprecated/` is summarised by folder.

Usage:
    python3 "py scripts/gen_inventory.py"            # rewrite INVENTORY.md
    python3 "py scripts/gen_inventory.py" --check    # exit 1 (and say why) if INVENTORY.md is stale,
                                                    # a header is missing/invalid, or Needs: lags the code

Project: Shared tooling
Status: active
Needs: stdlib only
"""
import argparse
import ast
import glob
import os
import re
import sys
import warnings
from collections import Counter, defaultdict
from pathlib import Path

warnings.filterwarnings("ignore", category=SyntaxWarning)   # old docstrings with invalid escapes parse fine
REPO = Path(__file__).resolve().parents[1]
STATUS_WORDS = ("active", "blocked", "done", "paused", "dormant", "superseded", "unfinished", "deprecated")
PIP_NAMES = {"PIL": "Pillow", "docx": "python-docx"}
PROGRAMS = ["ffprobe", "ffmpeg", "exiftool", "mediainfo", "pdftoppm", "pdftotext", "pdfinfo", "textutil", "trash",
            "xattr", "ditto", "osascript", "rsync", "tesseract", "demucs", "java", "sips", "SetFile", "qlmanage"]
PLACEHOLDER = "(No description yet.)"


# ------------------------------------------------------------------ discovery

def python_files():
    out = []
    for pat in ("py scripts/*.py", "py scripts/*/*.py", "pa/**/*.py", "lib/*.py"):
        out += [Path(p) for p in glob.glob(str(REPO / pat), recursive=True) if "__pycache__" not in p]
    return sorted(p for p in out if p.read_text(encoding="utf-8").strip())


def shell_files():
    return sorted(Path(p) for p in glob.glob(str(REPO / "_shell scripts/*.sh")))


def local_module_names():
    return {Path(p).stem for p in glob.glob(str(REPO / "py scripts/**/*.py"), recursive=True)} | {"pa", "lib", "tests"}


# ------------------------------------------------------------------ header parsing

def docstring(tree):
    b = tree.body
    if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) and isinstance(b[0].value.value, str):
        return b[0].value.value, b[0].value
    return None, None


def header_fields(text):
    return {k: m.group(1).strip() for k in ("Project", "Status", "Needs")
            if (m := re.search(rf"(?m)^#?\s*{k}:\s*(.+?)\s*$", text))}


def purpose_of(doc, filename):
    """First full sentence of the first descriptive paragraph of the docstring."""
    stem = Path(filename).stem
    for para in re.split(r"\n\s*\n", doc):
        lines = [l.strip() for l in para.splitlines() if l.strip()]
        lines = [l for l in lines if l != PLACEHOLDER and l not in (filename, stem, stem + ".py") and not set(l) <= set("=-_*#")]
        if not lines or re.match(r"^(Project|Status|Needs|Usage|Run|Output|Inputs?)\b[:\s]", lines[0]):
            continue
        text = re.sub(rf"^{re.escape(stem)}(\.py)?\s*[—–:-]\s*", "", " ".join(lines))
        text = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
        return text[:170]
    return ""


def python_record(path):
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    doc, node = docstring(tree)
    fields = header_fields(doc or "")
    consts = [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n is not node]
    hard = any(c.value.startswith("/Users/carlosdeleon/") and "\n" not in c.value for c in consts)
    uses_pa = bool(re.search(r"^\s*from pa(\.| import)|^\s*import pa\b", src, re.M))
    paths = "pa.paths" if uses_pa and not hard else ("both" if uses_pa and hard else ("hardcoded" if hard else "—"))
    if path == REPO / "pa" / "paths.py":
        paths = "defines them"
    elif path.name == "gen_inventory.py":
        paths = "—"      # compares against the "/Users/carlosdeleon/" prefix as a string test, not a location
    return {"path": path, "doc": doc or "", "fields": fields, "purpose": purpose_of(doc or "", path.name),
            "paths": paths, "lines": src.count("\n") + 1, "kind": "py"}


def shell_record(path):
    text = path.read_text(encoding="utf-8")
    purpose = ""
    for line in text.splitlines()[1:12]:
        s = line.lstrip("#").strip()
        if line.startswith("#") and s and not re.match(r"^(Project|Status|Needs|Usage)\b", s) and not set(s) <= set("=-_*"):
            purpose = re.sub(r"^[\w.\-]+\.sh\s+[—–-]\s+", "", s)[:150]
            break
    return {"path": path, "doc": "", "fields": header_fields("\n".join(text.splitlines()[:25])), "purpose": purpose,
            "paths": "—", "lines": text.count("\n") + 1, "kind": "sh"}


# ------------------------------------------------------------------ needs derivation (Python)

def derive_needs(path):
    """List of tokens a truthful `Needs:` line must mention: pip packages, programs, key/service flags.
    (This file's own PROGRAMS table would read as usage, so it is exempt.)"""
    if path.name == "gen_inventory.py":
        return []
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    doc, node = docstring(tree)
    local = local_module_names()
    pip, strs = set(), []
    for n in ast.walk(tree):
        mods = []
        if isinstance(n, ast.Import):
            mods = [a.name.split(".")[0] for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            mods = [n.module.split(".")[0]]
        for m in mods:
            if m not in sys.stdlib_module_names and m not in local:
                pip.add(PIP_NAMES.get(m, m))
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n is not node and len(n.value) <= 300:
            strs.append(n.value)
    tokens = sorted(pip, key=str.lower)
    for s in strs:
        first = s.split()[0] if s.split() else ""
        for p in PROGRAMS:
            if (s == p or s.endswith("/" + p) or first == p or first.endswith("/" + p)) and p not in tokens:
                tokens.append(p)
    if any("Audiveris" in s for s in strs):
        tokens.append("Audiveris")
    if any(re.search(r"MuseScore|mscore", s) for s in strs):
        tokens.append("MuseScore")
    if any(t.lower() == "anthropic" for t in pip) or "pa.batch" in src or "from pa.passes" in src:
        tokens.append("ANTHROPIC_API_KEY")
    if any("11434" in s or "ollama" in s.lower() for s in strs):
        tokens.append("Ollama")
    for vol in sorted({m for s in strs for m in re.findall(r"/Volumes/([A-Za-z0-9_ \-]+)", s)}):
        tokens.append(vol)
    return tokens


# ------------------------------------------------------------------ build

def all_records():
    recs = [python_record(p) for p in python_files()] + [shell_record(p) for p in shell_files()]
    for r in recs:
        r["rel"] = str(r["path"].relative_to(REPO))
    return recs


def problems(recs):
    out = []
    for r in recs:
        f = r["fields"]
        for k in ("Project", "Status", "Needs"):
            if k not in f:
                out.append(f"{r['rel']}: missing `{k}:` header")
        if "Status" in f and f["Status"].split()[0].rstrip("(,;:") not in STATUS_WORDS:
            out.append(f"{r['rel']}: Status must start with one of {STATUS_WORDS}, got {f['Status']!r}")
        if r["kind"] == "py" and "Needs" in f:
            missing = [t for t in derive_needs(r["path"]) if t.lower() not in f["Needs"].lower()]
            if missing:
                out.append(f"{r['rel']}: `Needs:` does not mention {missing} (found in the code)")
    return out


def render(recs):
    by_project = defaultdict(list)
    for r in recs:
        by_project[r["fields"].get("Project", "(no Project header)")].append(r)
    counts = Counter(r["fields"].get("Status", "?").split()[0].rstrip("(,;:") for r in recs)
    dep = Counter()
    for p in glob.glob(str(REPO / "_deprecated/**/*"), recursive=True):
        if os.path.isfile(p) and "__pycache__" not in p and not p.endswith((".gitkeep", "README.md")):
            dep[Path(p).relative_to(REPO / "_deprecated").parts[0]] += 1
    lines = [
        "# Script inventory",
        "",
        "**Generated** by `py scripts/gen_inventory.py` from each script's header — do not edit by hand. "
        "To change a row, edit that script's `Project:` / `Status:` / `Needs:` header (or its docstring's first line) and regenerate. "
        "`python3 \"py scripts/gen_inventory.py\" --check` (run by the test suite) fails if this file is stale.",
        "",
        "Status values: `active`, `blocked`, `done` (re-runnable / one-shot / finished experiment), `paused`, `dormant`, `superseded`, "
        "`unfinished`. Statuses were assigned in the 2026-09-30 script review (see `docs/review/`) and are the owner's to adjust. "
        "**Paths:** `pa.paths` = reads locations from `pa/paths.py` (enforced by `tests/test_no_hardcoded_paths.py`); `hardcoded` would mean absolute paths in the code. "
        "`Needs:` is derived from the code (third-party imports, external programs, API key, Ollama, drives) and checked against the header.",
        "",
        f"**{len(recs)} scripts and modules** — " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))) + ".",
        "",
    ]
    for project in sorted(by_project):
        lines += [f"## {project}", "", "| Script | Status | What it does | Needs | Paths |", "|---|---|---|---|---:|"]
        for r in sorted(by_project[project], key=lambda r: r["rel"]):
            f = r["fields"]
            cell = lambda s: (s or "").replace("|", "\\|")
            lines.append(f"| `{r['rel']}` | {cell(f.get('Status', '?'))} | {cell(r['purpose']) or '—'} | {cell(f.get('Needs', '?'))} | {r['paths']} |")
        lines.append("")
    undescribed = sorted(r["rel"] for r in recs if not r["purpose"])
    if undescribed:
        lines += [f"**{len(undescribed)} scripts have no description yet** (their docstring holds only the header lines — add a first "
                  "sentence saying what the script does, then regenerate): " + ", ".join(f"`{u}`" for u in undescribed), ""]
    lines += ["## Retired (`_deprecated/`)", "", "Nothing is deleted; see `_deprecated/README.md` for why each group was retired.", "",
              "| Folder | Files |", "|---|---:|"]
    lines += [f"| `{k}/` | {v} |" for k, v in sorted(dep.items())]
    lines += ["", "Test fixtures, tests and docs are not inventoried here: see `README.md`.", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="fail if INVENTORY.md is stale or a header is missing/invalid")
    args = ap.parse_args()
    recs = all_records()
    probs = problems(recs)
    text = render(recs)
    target = REPO / "INVENTORY.md"
    if args.check:
        stale = not target.exists() or target.read_text(encoding="utf-8") != text
        for p in probs:
            print("PROBLEM:", p)
        if stale:
            print("PROBLEM: INVENTORY.md is stale — run: python3 \"py scripts/gen_inventory.py\"")
        sys.exit(1 if (probs or stale) else 0)
    target.write_text(text, encoding="utf-8")
    print(f"Wrote {target} ({len(recs)} scripts/modules, {len(probs)} header problem(s))")
    for p in probs:
        print("  PROBLEM:", p)


if __name__ == "__main__":
    main()

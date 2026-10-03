#!/usr/bin/env python3
"""
prepare_filing.py

Per-project venvs under:
  /Users/carlosdeleon/_Python Working Folder/VirtualEnviron/<project-name>/

This version correctly supports force_rebuild=True with a safe two-hop rebuild:
  - If already inside the venv → hop to host python → rebuild → re-exec into venv
  - If not inside the venv → rebuild directly → re-exec into venv

It also detects IDLE/GUI and uses subprocess.run instead of os.execve
to avoid output disappearing in GUI environments.

Usage in other scripts:
    from prepare_filing import ensure_venv
    ensure_venv(project_name="dupe_report", force_rebuild=True)

Project: Environment
Status: dormant
Needs: stdlib only
"""

from __future__ import annotations
import os
import sys
import shutil
import subprocess
import venv
from pathlib import Path
from typing import Iterable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402


# --------------------------------------------------------------------
# FIXED LOCATIONS (per your architecture)
# --------------------------------------------------------------------
SCRIPTS_HOME = (paths.REPO_ROOT / "Scripts").resolve()
VENVS_HOME   = (paths.REPO_ROOT / "VirtualEnviron").resolve()

# --------------------------------------------------------------------
# DEFAULT DEPENDENCIES (for filing/dupe-report projects)
# --------------------------------------------------------------------
DEFAULT_DEPS = [
    "pandas>=2.0",
    "openpyxl>=3.1",
    "tqdm>=4.66",
    "send2trash>=1.8",
]


# --------------------------------------------------------------------
# UTILS
# --------------------------------------------------------------------
def _venv_python(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def _safe_rmtree(path: Path) -> None:
    """Remove a venv folder completely."""
    if not path.exists():
        return
    def onerror(func, p, exc_info):
        try:
            os.chmod(p, 0o700)
            func(p)
        except Exception:
            pass
    shutil.rmtree(path, onerror=onerror)


def _create_venv(venv_dir: Path, python_executable: Optional[str]) -> None:
    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    if python_executable and Path(python_executable).resolve() != Path(sys.executable).resolve():
        _run([python_executable, "-m", "venv", str(venv_dir)])
    else:
        venv.EnvBuilder(with_pip=True, clear=False, symlinks=True, upgrade=False).create(venv_dir)


def _pip_upgrade_core(python: Path) -> None:
    _run([str(python), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])


def _pip_install(python: Path, deps: list[str]) -> None:
    if deps:
        _run([str(python), "-m", "pip", "install", "--upgrade-strategy", "only-if-needed", "--upgrade", *deps])


def _pip_install_requirements(python: Path, req_file: Path) -> None:
    _run([str(python), "-m", "pip", "pip", "install", "--upgrade", "-r", str(req_file)])


def _host_python_path() -> Path:
    """Return the 'base' (non-venv) Python interpreter."""
    base = Path(sys.base_prefix)
    if os.name == "nt":
        candidates = [base / "python.exe", base / "Scripts" / "python.exe"]
    else:
        candidates = [base / "bin" / "python3", base / "bin" / "python"]
    for c in candidates:
        if c.exists():
            return c
    return Path(sys.executable).resolve()


def _in_interactive_gui() -> bool:
    """Detect IDLE or GUI context where stdin isn't a tty."""
    try:
        return not sys.stdin.isatty()
    except Exception:
        return True


def _reexec(python: Path, script_path: Path) -> None:
    """
    Re-launch the script under a different interpreter.
    Terminal -> execve
    IDLE/GUI -> subprocess.run + exit
    """
    env = os.environ.copy()
    if _in_interactive_gui():
        subprocess.run([str(python), str(script_path)], check=True, env=env)
        sys.exit(0)
    else:
        os.execve(str(python), [str(python), str(script_path)], env)


# --------------------------------------------------------------------
# MAIN ENTRY
# --------------------------------------------------------------------
def ensure_venv(
    *,
    project_name: Optional[str] = None,
    deps: Optional[Iterable[str]] = None,
    requirements_file: Optional[str | Path] = None,
    python_executable: Optional[str] = None,
    force_rebuild: bool = False,
) -> None:
    """
    Safe venv bootstrap with optional forced rebuild.

    If already inside the target venv:
      - force_rebuild=False  => ensure deps, continue
      - force_rebuild=True   => hop to host Python to rebuild

    If not inside target venv:
      => delete + recreate + re-exec
    """

    # Pick a name if none given
    if project_name is None:
        script = Path(sys.argv[0]).name or "default_project"
        project_name = Path(script).stem

    venv_dir = (VENVS_HOME / project_name).resolve()
    vpy = _venv_python(venv_dir)
    current = Path(sys.executable).resolve()

    print(f"[prepare_filing] Project: {project_name}")
    print(f"[prepare_filing] Venv:    {venv_dir}")

    # ✅ FIXED symlink-robust detection: compare sys.prefix to the target venv dir
    inside_target_venv = (Path(sys.prefix).resolve() == venv_dir.resolve())

    if inside_target_venv:
        if not force_rebuild:
            print("[prepare_filing] Already inside target venv; ensuring pip & deps…")
            _pip_upgrade_core(current)
            final = list(deps) if deps is not None else list(DEFAULT_DEPS)
            _pip_install(current, final)
            print(f"[prepare_filing] Ready (inside): {venv_dir}")
            return

        # --- safe two-hop rebuild ---
        print("[prepare_filing] Forced rebuild requested; hopping to host Python…")
        host_py = _host_python_path()
        script_path = Path(sys.argv[0]).resolve()
        _reexec(host_py, script_path)

    # --- Now: not inside venv → perform rebuild ---
    if venv_dir.exists():
        print("[prepare_filing] Removing existing venv…")
        _safe_rmtree(venv_dir)

    print("[prepare_filing] Creating venv…")
    _create_venv(venv_dir, python_executable)

    vpy = _venv_python(venv_dir)
    print("[prepare_filing] Upgrading pip/setuptools/wheel…")
    _pip_upgrade_core(vpy)

    final = list(deps) if deps is not None else list(DEFAULT_DEPS)
    print(f"[prepare_filing] Installing deps: {' '.join(final)}")
    _pip_install(vpy, final)

    print(f"[prepare_filing] Re-execing under: {vpy}")
    script_path = Path(sys.argv[0]).resolve()
    _reexec(vpy, script_path)


# --------------------------------------------------------------------
if __name__ == "__main__":
    ensure_venv(force_rebuild=True)
    print("[prepare_filing] Environment ready.")

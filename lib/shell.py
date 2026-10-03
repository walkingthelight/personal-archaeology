"""
shell.py — Subprocess wrappers, tool detection, venv bootstrap.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: stdlib only
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple


def run_cmd(
    args: List[str],
    *,
    timeout: Optional[int] = None,
    capture: bool = True,
) -> Tuple[int, str, str, bool]:
    """
    Run a command. Returns (returncode, stdout, stderr, timed_out).
    timed_out=True means a subprocess.TimeoutExpired was caught.
    """
    try:
        p = subprocess.run(
            args,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            text=True,
            timeout=timeout,
        )
        return p.returncode, p.stdout or "", p.stderr or "", False
    except subprocess.TimeoutExpired as e:
        out = e.stdout if isinstance(e.stdout, str) else ""
        err = e.stderr if isinstance(e.stderr, str) else ""
        return 124, out, err, True


def run_simple(args: List[str]) -> Tuple[int, str, str]:
    """Simplified wrapper that doesn't handle timeouts. Returns (rc, stdout, stderr)."""
    rc, out, err, _ = run_cmd(args)
    return rc, out, err


def which_exists(cmd: str) -> bool:
    """Return True if cmd is found in PATH."""
    return subprocess.call(
        ["/usr/bin/which", cmd],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) == 0


def resolve_tool(explicit: str) -> str:
    """
    Resolve a binary:
    1. If the explicit path exists as a file, use it.
    2. Else try PATH lookup.
    3. Else raise SystemExit with a helpful message.
    """
    p = Path(explicit).expanduser()
    if p.exists() and p.is_file():
        return str(p)
    found = shutil.which(explicit)
    if found:
        return found
    raise SystemExit(
        f"Tool not found: {explicit}\n"
        "Fix: provide the full path or ensure it is on PATH."
    )


# ---------------------------------------------------------------------------
# Venv bootstrap helpers (extracted from prepare_filing.py)
# ---------------------------------------------------------------------------

DEFAULT_VENVS_HOME = Path(__file__).resolve().parents[1] / "VirtualEnviron"   # <repo>/VirtualEnviron (gitignored)
DEFAULT_DEPS = [
    "pandas>=2.0",
    "openpyxl>=3.1",
    "tqdm>=4.66",
    "send2trash>=1.8",
]


def _venv_python(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _safe_rmtree(path: Path) -> None:
    if not path.exists():
        return
    import shutil as _shutil

    def onerror(func, p, exc_info):
        try:
            os.chmod(p, 0o700)
            func(p)
        except Exception:
            pass
    _shutil.rmtree(path, onerror=onerror)


def _host_python_path() -> Path:
    base = Path(sys.base_prefix)
    candidates = (
        [base / "bin" / "python3", base / "bin" / "python"]
        if os.name != "nt"
        else [base / "python.exe", base / "Scripts" / "python.exe"]
    )
    for c in candidates:
        if c.exists():
            return c
    return Path(sys.executable).resolve()


def _in_interactive_gui() -> bool:
    try:
        return not sys.stdin.isatty()
    except Exception:
        return True


def _reexec(python: Path, script_path: Path) -> None:
    env = os.environ.copy()
    if _in_interactive_gui():
        subprocess.run([str(python), str(script_path)], check=True, env=env)
        sys.exit(0)
    else:
        os.execve(str(python), [str(python), str(script_path)], env)


def ensure_venv(
    *,
    project_name: Optional[str] = None,
    deps: Optional[list[str]] = None,
    venvs_home: Path = DEFAULT_VENVS_HOME,
    python_executable: Optional[str] = None,
    force_rebuild: bool = False,
) -> None:
    """
    Ensure a per-project venv exists and is active.
    If not already inside the target venv, creates/rebuilds it then re-execs.
    """
    import venv as _venv

    if project_name is None:
        project_name = Path(sys.argv[0]).stem or "default_project"

    venv_dir = (venvs_home / project_name).resolve()
    vpy = _venv_python(venv_dir)
    current = Path(sys.executable).resolve()
    inside = Path(sys.prefix).resolve() == venv_dir

    print(f"[shell.ensure_venv] project={project_name}  venv={venv_dir}")

    if inside:
        if not force_rebuild:
            subprocess.run([str(current), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"], check=True)
            subprocess.run([str(current), "-m", "pip", "install", "--upgrade-strategy", "only-if-needed", "--upgrade",
                            *(deps or DEFAULT_DEPS)], check=True)
            return
        print("[shell.ensure_venv] forced rebuild — hopping to host python…")
        _reexec(_host_python_path(), Path(sys.argv[0]).resolve())

    if venv_dir.exists():
        _safe_rmtree(venv_dir)

    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    if python_executable and Path(python_executable).resolve() != current:
        subprocess.run([python_executable, "-m", "venv", str(venv_dir)], check=True)
    else:
        _venv.EnvBuilder(with_pip=True, symlinks=True).create(venv_dir)

    vpy = _venv_python(venv_dir)
    subprocess.run([str(vpy), "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"], check=True)
    subprocess.run([str(vpy), "-m", "pip", "install", "--upgrade-strategy", "only-if-needed", "--upgrade",
                    *(deps or DEFAULT_DEPS)], check=True)

    _reexec(vpy, Path(sys.argv[0]).resolve())

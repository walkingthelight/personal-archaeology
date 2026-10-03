"""
fs.py — File walking, text I/O, path helpers.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: stdlib only
"""
from __future__ import annotations

import csv
import os
import shutil
from pathlib import Path
from typing import Iterable


_JUNK = {".DS_Store", "__MACOSX"}
_JUNK_PREFIX = "._"


def iter_files(
    root: Path,
    *,
    exts: Iterable[str] | None = None,
    follow_symlinks: bool = False,
    skip_names: set[str] | None = None,
    skip_dirs: set[str] | None = None,
    skip_self: Path | None = None,
    exclude_names: set[str] | None = None,
) -> Iterable[Path]:
    """
    Recursively walk root, yielding real files.

    - exts:          if given, only yield files with these extensions (no leading dot needed)
    - follow_symlinks: pass-through to os.walk
    - skip_names:    filenames to skip (added to the default macOS junk set)
    - skip_dirs:     directory names to skip anywhere in path
    - skip_self:     a single file path to exclude (useful for skipping the calling script)
    - exclude_names: alias for skip_names (for callers using the export_video_metadata style)
    """
    skip_n = _JUNK | (skip_names or set()) | (exclude_names or set())
    skip_d = set(skip_dirs or set())
    exts_norm = {e.lower().lstrip(".") for e in (exts or [])}

    for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
        dirnames[:] = [d for d in dirnames if d not in skip_n and d not in skip_d and not d.startswith(".")]
        for fn in filenames:
            if fn in skip_n or fn.startswith(_JUNK_PREFIX):
                continue
            p = Path(dirpath) / fn
            if not p.is_file():
                continue
            if p.is_symlink() and not follow_symlinks:
                continue
            if skip_self:
                try:
                    if p.resolve() == skip_self.resolve():
                        continue
                except Exception:
                    pass
            if exts_norm and p.suffix.lower().lstrip(".") not in exts_norm:
                continue
            yield p


def read_text(path: Path, encoding: str = "utf-8-sig") -> str:
    return path.read_text(encoding=encoding)


def read_text_preserve_lines(path: Path, encoding: str = "utf-8-sig") -> tuple[str, int]:
    """Returns (text, line_count)."""
    raw = path.read_text(encoding=encoding)
    line_count = raw.count("\n") + 1 if raw else 0
    return raw, line_count


def write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding, newline="\n")


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def mirrored_output_path(
    src: Path,
    input_root: Path,
    output_root: Path,
    prefix: str = "",
    suffix: str = "",
) -> Path:
    """
    Mirror src's path from input_root into output_root, optionally adding a
    prefix or suffix to the filename stem.
    """
    rel = src.resolve().relative_to(input_root.resolve())
    name = f"{prefix}{src.stem}{suffix}{src.suffix}"
    return (output_root / rel.parent / name).resolve()


def load_csv_rows(path: Path, encoding: str = "utf-8-sig") -> list[dict[str, str]]:
    """Read a CSV file, returning a list of row dicts."""
    with path.open("r", encoding=encoding, newline="") as f:
        return list(csv.DictReader(f))


def safe_relative(path: Path, root: Path) -> Path:
    """relative_to with a safe fallback to filename-only."""
    try:
        return path.resolve().relative_to(root.resolve())
    except Exception:
        return Path(path.name)


def safe_copy(src: Path, dst: Path, *, overwrite: bool = False) -> None:
    """Copy src -> dst, creating parent dirs. Raises FileExistsError if dst exists and not overwrite."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and not overwrite:
        raise FileExistsError(f"Destination exists: {dst}")
    shutil.copy2(src, dst)


def move_cross_device(src: Path, dst: Path, *, overwrite: bool = False) -> None:
    """
    Move src -> dst safely across volumes (shutil.move handles copy+delete).
    Raises FileExistsError if dst exists and not overwrite.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if not overwrite:
            raise FileExistsError(f"Target exists: {dst}")
        dst.unlink()
    shutil.move(str(src), str(dst))


def next_numbered_backup(path: Path) -> Path:
    """Return path (1), path (2), … until a non-existent candidate is found."""
    stem, suffix = path.stem, path.suffix
    i = 1
    while True:
        candidate = path.with_name(f"{stem} ({i}){suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def unique_dest_path(path: Path, *, sep: str = "_") -> Path:
    """
    Return path unchanged if it doesn't exist, otherwise return
    path with a numeric suffix (stem_1.ext, stem_2.ext, …).
    Used by shell-style scripts that prefer underscore separators.
    """
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    i = 1
    while True:
        candidate = parent / f"{stem}{sep}{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def find_incomplete_transcripts(
    root: Path,
    *,
    pattern: str = r'[.!?…]["\')\]}’”]*$',
) -> list[tuple[str, Path, str]]:
    """
    Walk root for *.txt files whose last non-empty line doesn't end like a sentence.
    Returns list of (status, path, tail_snippet) where status is
    "LIKELY_INCOMPLETE" or "EMPTY_OR_WHITESPACE".
    Mirrors find_incomplete_transcripts.sh.
    """
    import re
    end_re = re.compile(pattern)
    results: list[tuple[str, Path, str]] = []

    for p in sorted(root.rglob("*.txt")):
        if not p.is_file():
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue

        non_empty = [l for l in lines if l.strip()]
        if not non_empty:
            results.append(("EMPTY_OR_WHITESPACE", p, ""))
            continue

        last = non_empty[-1].rstrip()
        if not end_re.search(last):
            snippet = last[-120:] if len(last) > 120 else last
            results.append(("LIKELY_INCOMPLETE", p, snippet))

    return results


def filter_unique_by_stem(
    dir1_files: list[Path],
    dir2_files: list[Path],
    *,
    normalize_fn=None,
) -> list[Path]:
    """
    Return files from dir2 whose normalized stem is NOT present in dir1.
    normalize_fn(stem: str) -> str; defaults to stripping all dots and lowercasing.
    Mirrors the logic of copy_unique_dir2.sh.
    """
    if normalize_fn is None:
        def normalize_fn(s: str) -> str:
            return s.replace(".", "").lower()

    dir1_keys = {normalize_fn(p.stem) for p in dir1_files}
    seen: dict[str, Path] = {}
    for p in dir2_files:
        key = normalize_fn(p.stem)
        if key not in seen:
            seen[key] = p

    return [p for key, p in seen.items() if key not in dir1_keys]

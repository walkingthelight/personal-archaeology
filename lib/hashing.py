"""
hashing.py — Checksums, file fingerprinting, deduplication helpers.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: stdlib only
"""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CHUNK = 1024 * 1024  # 1 MiB


def sha256(path: Path, chunk_size: int = CHUNK) -> str:
    """Full SHA-256 of a file. Returns hex digest."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_prefix(path: Path, prefix_chars: int = 16, chunk_size: int = CHUNK) -> str:
    """Full SHA-256 but returns only the first prefix_chars hex characters (fast fingerprint)."""
    return sha256(path, chunk_size)[:prefix_chars]


def sha256_fast(path: Path, head_bytes: int = 4 * CHUNK, tail_bytes: int = 4 * CHUNK) -> str:
    """
    Fast head+tail signature. Includes file size in the digest.
    Not proof of equality — use as a filter before sha256().
    """
    size = _safe_size(path)
    if size < 0:
        raise OSError(f"Could not stat: {path}")

    h = hashlib.sha256()
    h.update(str(size).encode())
    h.update(b"\0")

    with path.open("rb") as f:
        h.update(f.read(min(head_bytes, size)))
        if size > head_bytes:
            f.seek(max(0, size - tail_bytes))
            h.update(f.read(min(tail_bytes, size)))

    return h.hexdigest()


def hash_file(path: Path, algo: str = "sha256", chunk_size: int = CHUNK) -> str:
    """Generic hash using any hashlib algorithm name."""
    h = hashlib.new(algo)
    with path.open("rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _safe_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except Exception:
        return -1


def pick_keep_candidate(paths: List[Path]) -> Path:
    """
    Heuristic: from a group of identical-content files, keep the one with the
    most-recent mtime; break ties by shortest path string.
    """
    def key(p: Path):
        st = p.stat()
        return (st.st_mtime, -len(str(p)))
    return sorted(paths, key=key, reverse=True)[0]


def group_by_hash(
    paths: List[Path],
    algo: str = "sha256",
    *,
    size_filter: bool = True,
) -> Dict[str, List[Path]]:
    """
    Return a dict mapping hash -> [paths] for groups that share the same hash.
    If size_filter=True (default), skips hashing files with unique sizes first
    (faster for large collections).
    """
    from collections import defaultdict

    candidates: List[Path]
    if size_filter:
        by_size: Dict[int, List[Path]] = defaultdict(list)
        for p in paths:
            try:
                by_size[p.stat().st_size].append(p)
            except OSError:
                continue
        candidates = [p for group in by_size.values() if len(group) > 1 for p in group]
    else:
        candidates = list(paths)

    groups: Dict[str, List[Path]] = defaultdict(list)
    for p in candidates:
        try:
            groups[hash_file(p, algo)].append(p)
        except Exception:
            pass
    return {h: ps for h, ps in groups.items() if len(ps) > 1}


def hash_records_parallel(
    records: List[dict],
    *,
    mode: str = "full",
    max_workers: int = 8,
    head_bytes: int = 4 * CHUNK,
    tail_bytes: int = 4 * CHUNK,
    path_key: str = "path",
) -> Tuple[Dict[str, List[dict]], List[dict]]:
    """
    Hash a list of record dicts in parallel.

    mode: "fast" (head+tail) or "full" (sha256)
    path_key: the dict key that contains the file path string.

    Returns (index: digest -> [records], errors: [{path, error}])
    """
    index: Dict[str, List[dict]] = {}
    errors: List[dict] = []

    def work(rec: dict) -> Tuple[str, dict]:
        p = Path(rec[path_key])
        digest = sha256_fast(p, head_bytes=head_bytes, tail_bytes=tail_bytes) if mode == "fast" else sha256(p)
        return digest, rec

    total = len(records)
    done = 0
    step = max(1, total // 50)

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        fut_map = {ex.submit(work, r): r for r in records}
        for fut in as_completed(fut_map):
            try:
                digest, rec = fut.result()
                rec2 = dict(rec)
                rec2["digest"] = digest
                index.setdefault(digest, []).append(rec2)
            except Exception as e:
                r = fut_map[fut]
                errors.append({"path": r.get(path_key, ""), "error": repr(e)})
            done += 1
            if done % step == 0 or done == total:
                print(f"  {mode} hashing: {done}/{total}")

    return index, errors


def hash_files_parallel(
    files: List[Path],
    *,
    max_workers: int = 8,
) -> Tuple[Dict[str, List[dict]], List[dict]]:
    """
    Hash a list of Path objects in parallel (full SHA-256).
    Returns (hash_index: digest -> [records], errors)
    where each record has: hash, path, filename, size_bytes, mtime (ISO string).
    """
    from datetime import datetime

    records = [{"path": str(p), "filename": p.name} for p in files]
    index_raw, errors = hash_records_parallel(records, mode="full", max_workers=max_workers)

    index: Dict[str, List[dict]] = {}
    for digest, recs in index_raw.items():
        enriched = []
        for rec in recs:
            p = Path(rec["path"])
            try:
                st = p.stat()
                size = st.st_size
                mtime = datetime.fromtimestamp(st.st_mtime).isoformat(sep=" ", timespec="seconds")
            except Exception:
                size = -1
                mtime = ""
            enriched.append({
                "hash": digest,
                "path": rec["path"],
                "filename": rec["filename"],
                "size_bytes": size,
                "mtime": mtime,
            })
        index[digest] = enriched

    return index, errors


# ---------------------------------------------------------------------------
# Persistent hash index  (mirrors move_photo_archive_v1.sh pattern)
# ---------------------------------------------------------------------------

class HashIndex:
    """
    A persistent, append-only SHA-256 index file.
    Format: one line per file → "<hex>  <absolute_path>"  (shasum -a 256 style).

    Usage:
        idx = HashIndex(Path("/archive/.hashindex_sha256.txt"))
        idx.load()
        if not idx.has(digest):
            idx.add(digest, path)
            idx.flush()
    """

    def __init__(self, index_path: Path) -> None:
        self.index_path = index_path
        self._entries: Dict[str, str] = {}   # digest -> path string
        self._dirty: List[str] = []           # lines to append

    def load(self) -> None:
        """Load existing index from disk (idempotent)."""
        self._entries = {}
        if not self.index_path.exists():
            return
        with self.index_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line:
                    continue
                parts = line.split("  ", 1)
                if len(parts) == 2:
                    self._entries[parts[0]] = parts[1]

    def has(self, digest: str) -> bool:
        return digest in self._entries

    def has_path(self, path: Path) -> bool:
        return str(path) in self._entries.values()

    def add(self, digest: str, path: Path) -> None:
        self._entries[digest] = str(path)
        self._dirty.append(f"{digest}  {path}\n")

    def flush(self) -> None:
        """Append any new entries to the index file."""
        if not self._dirty:
            return
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        with self.index_path.open("a", encoding="utf-8") as f:
            f.writelines(self._dirty)
        self._dirty.clear()

    def update_from_directory(
        self,
        root: Path,
        *,
        skip_extensions: set[str] | None = None,
        skip_names: set[str] | None = None,
        progress_every: int = 100,
    ) -> Dict[str, int]:
        """
        Walk root, hash any file not yet in the index, and append new entries.
        Returns counts: {new, seen, skipped_ext}.
        """
        from .fs import iter_files

        counts: Dict[str, int] = {"new": 0, "seen": 0, "skipped_ext": 0}
        skip_ext = {e.lower().lstrip(".") for e in (skip_extensions or set())}
        skip_n = skip_names or set()

        for p in iter_files(root, skip_names=skip_n):
            if skip_ext and p.suffix.lower().lstrip(".") in skip_ext:
                counts["skipped_ext"] += 1
                continue
            if self.has_path(p):
                counts["seen"] += 1
                continue
            try:
                digest = sha256(p)
                self.add(digest, p)
                counts["new"] += 1
            except Exception:
                pass
            total = sum(counts.values())
            if progress_every and total % progress_every == 0:
                print(f"  index update: {total} processed, {counts['new']} new")

        self.flush()
        return counts

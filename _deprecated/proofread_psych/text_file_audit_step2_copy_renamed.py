#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/text_file_audit_step2_copy_renamed.py. Not maintained; may reference paths or services that no longer exist.
"""
Text_File-Audit (Step 2): Copy + rename from mapping CSV, skipping confirmed duplicates.

Inputs:
- Mapping CSV: /.../_renamed/Text_File-Audit_mapping_CD   (expects CSV format)
- Column B: File Path
- Column C: New Filename
- Column D: Comments (skip rows containing "Duplicate", case-insensitive)

Behavior:
- Copies each non-duplicate file into _renamed, preserving subfolder structure relative to _Raw
- Renames the file to the "New Filename" value
- Never overwrites a different file. If destination exists:
    - if identical bytes: skip
    - else: writes with suffix _COPY1, _COPY2, ...
- Creates an audit log CSV in _renamed
"""

from __future__ import annotations

import csv
import hashlib
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


RAW_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_Raw")
DEST_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_renamed")
MAPPING_PATH = DEST_ROOT / "Text_File-Audit_mapping_CD"  # if your file has .csv, add it here

DUPLICATE_MARKER = "duplicate"  # case-insensitive match

LOG_PATH = DEST_ROOT / "Text_File-Audit_copy_log.csv"


def sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def load_rows(mapping_file: Path) -> list[dict[str, str]]:
    if not mapping_file.exists():
        # Common gotcha: user saved it as .csv
        alt = mapping_file.with_suffix(".csv")
        if alt.exists():
            mapping_file = alt
        else:
            raise FileNotFoundError(
                f"Mapping file not found:\n  {mapping_file}\n"
                f"Also checked:\n  {alt}\n"
                "If the mapping is a Google Sheets export, ensure it is saved as CSV."
            )

    with mapping_file.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)

    if not rows:
        raise ValueError("Mapping CSV is empty.")

    # Expect header row with these names, but we’ll also support “just columns A-D”.
    header = [c.strip() for c in rows[0]]

    data: list[dict[str, str]] = []

    # Case 1: has recognizable headers
    header_map = {name.lower(): idx for idx, name in enumerate(header)}
    has_headers = (
        any("file path" in h.lower() for h in header)
        and any("new filename" in h.lower() for h in header)
    )

    if has_headers:
        # Find best matches
        def idx_for(substr: str) -> int:
            for i, h in enumerate(header):
                if substr in h.lower():
                    return i
            raise KeyError(substr)

        i_path = idx_for("file path")
        i_new = idx_for("new filename")
        # Comments might be absent; default to empty
        i_comments = None
        for i, h in enumerate(header):
            if "comment" in h.lower():
                i_comments = i
                break

        for r in rows[1:]:
            if not r or all(not c.strip() for c in r):
                continue
            file_path = r[i_path].strip() if i_path < len(r) else ""
            new_name = r[i_new].strip() if i_new < len(r) else ""
            comments = r[i_comments].strip() if (i_comments is not None and i_comments < len(r)) else ""
            data.append({"file_path": file_path, "new_filename": new_name, "comments": comments})
        return data

    # Case 2: assume Column B/C/D = indexes 1/2/3, with row 1 being header
    # If your sheet has no header row, you can delete the header line and it will still work
    for r in rows[1:]:
        if not r or all(not c.strip() for c in r):
            continue
        file_path = r[1].strip() if len(r) > 1 else ""
        new_name = r[2].strip() if len(r) > 2 else ""
        comments = r[3].strip() if len(r) > 3 else ""
        data.append({"file_path": file_path, "new_filename": new_name, "comments": comments})
    return data


def dest_path_for(source_path: Path, new_filename: str) -> Path:
    """
    Mirror folder structure relative to RAW_ROOT, but rename the file.
    """
    rel = source_path.resolve().relative_to(RAW_ROOT.resolve())
    return (DEST_ROOT / rel.parent / new_filename).resolve()


def resolve_collision(dest: Path, src: Path) -> tuple[Path, str]:
    """
    If dest exists:
      - if identical bytes: return dest, "SKIP_IDENTICAL"
      - else: return a new filename with suffix, "COLLISION_RENAMED"
    """
    if not dest.exists():
        return dest, "OK"

    # If dest exists, compare hashes
    try:
        if sha256(dest) == sha256(src):
            return dest, "SKIP_IDENTICAL"
    except Exception:
        # If hashing fails, fall back to collision renaming.
        pass

    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent

    for n in range(1, 10_000):
        candidate = parent / f"{stem}_COPY{n}{suffix}"
        if not candidate.exists():
            return candidate, "COLLISION_RENAMED"

    raise RuntimeError(f"Could not resolve collision for: {dest}")


def main() -> None:
    rows = load_rows(MAPPING_PATH)

    ensure_parent(LOG_PATH)

    copied = 0
    skipped_dup = 0
    skipped_blank = 0
    skipped_missing = 0
    skipped_identical = 0
    collisions = 0
    errors = 0

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with LOG_PATH.open("w", encoding="utf-8", newline="") as logf:
        w = csv.writer(logf)
        w.writerow([
            "Timestamp",
            "Status",
            "SourcePath",
            "DestPath",
            "NewFilename",
            "Comments",
            "Detail",
        ])

        for i, r in enumerate(rows, start=2):
            src_s = (r.get("file_path") or "").strip()
            new_name = (r.get("new_filename") or "").strip()
            comments = (r.get("comments") or "").strip()

            if not src_s:
                skipped_blank += 1
                w.writerow([now, "SKIP_NO_SOURCE", "", "", new_name, comments, f"Row {i}"])
                continue

            if DUPLICATE_MARKER in comments.lower():
                skipped_dup += 1
                w.writerow([now, "SKIP_DUPLICATE", src_s, "", new_name, comments, f"Row {i}"])
                continue

            if not new_name:
                skipped_blank += 1
                w.writerow([now, "SKIP_NO_NEWNAME", src_s, "", "", comments, f"Row {i}"])
                continue

            src = Path(src_s)
            if not src.exists():
                skipped_missing += 1
                w.writerow([now, "SKIP_MISSING_SOURCE", src_s, "", new_name, comments, f"Row {i}"])
                continue

            try:
                dest = dest_path_for(src, new_name)
            except Exception as e:
                errors += 1
                w.writerow([now, "ERROR_RELATIVE_PATH", src_s, "", new_name, comments, f"Row {i}: {e}"])
                continue

            try:
                ensure_parent(dest)
                final_dest, status = resolve_collision(dest, src)

                if status == "SKIP_IDENTICAL":
                    skipped_identical += 1
                    w.writerow([now, status, str(src), str(final_dest), new_name, comments, f"Row {i}"])
                    continue

                if status == "COLLISION_RENAMED":
                    collisions += 1

                shutil.copy2(src, final_dest)
                copied += 1
                w.writerow([now, status, str(src), str(final_dest), new_name, comments, f"Row {i}"])
            except Exception as e:
                errors += 1
                w.writerow([now, "ERROR_COPY", str(src), str(dest), new_name, comments, f"Row {i}: {e}"])

    print("Done.")
    print(f"Mapping file: {MAPPING_PATH} (or .csv)")
    print(f"Destination:  {DEST_ROOT}")
    print(f"Log file:     {LOG_PATH}")
    print()
    print(f"Copied:               {copied}")
    print(f"Skipped (Duplicate):  {skipped_dup}")
    print(f"Skipped (Blank):      {skipped_blank}")
    print(f"Skipped (Missing):    {skipped_missing}")
    print(f"Skipped (Identical):  {skipped_identical}")
    print(f"Collisions renamed:   {collisions}")
    print(f"Errors:               {errors}")


if __name__ == "__main__":
    main()

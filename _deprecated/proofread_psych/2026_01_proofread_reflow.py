#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/2026_01_proofread_reflow.py. Not maintained; may reference paths or services that no longer exist.
"""
Reflow already-proofread files (P_*.txt) into 4-sentence paragraphs, no API.

Assumptions:
- Current P_ files are in "one sentence per non-empty line" format.
- Blank lines are preserved as paragraph breaks and reset the 4-sentence counter.

Behavior:
- Recursively scans output root for P_*.txt
- Skips anything under _rejected
- Writes reflowed text either:
  - in place (default), OR
  - to a separate output root preserving structure

Safety:
- --dry-run prints what would happen without writing.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable


OUTPUT_PREFIX = "P_"
REJECTED_DIRNAME = "_rejected"


DEFAULT_PROOFREAD_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_reflow")


def iter_p_files(root: Path) -> Iterable[Path]:
    for p in root.rglob(f"{OUTPUT_PREFIX}*.txt"):
        if not p.is_file():
            continue
        # skip rejected subtree
        if REJECTED_DIRNAME in p.parts:
            continue
        yield p


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")

def format_into_4_sentence_paragraphs(sentence_per_line_text: str) -> str:
    """
    Mechanical reflow.

    Input assumption:
    - Each non-empty line is one sentence (already proofread under that contract).

    Output:
    - Paragraph 1: sentences 1–4 joined with spaces on ONE line
    - Blank line
    - Paragraph 2: sentences 5–8 joined with spaces on ONE line
    - Blank line
    - ...repeat...
    - Final paragraph may contain 1–3 sentences
    - Exactly one trailing newline at end of file

    Notes:
    - All blank/whitespace-only lines in the input are ignored for counting/grouping.
      Paragraph structure is imposed purely by the 4-sentence counter.
    """
    lines = sentence_per_line_text.splitlines()

    # Collect sentences (non-empty lines) in order
    sentences: list[str] = []
    for line in lines:
        s = line.strip()
        if s:
            sentences.append(s)

    # Group into blocks of 4 and join
    out_lines: list[str] = []
    for i in range(0, len(sentences), 4):
        block = sentences[i : i + 4]
        out_lines.append(" ".join(block))
        # Add a blank line after each block EXCEPT the last one
        if i + 4 < len(sentences):
            out_lines.append("")

    return "\n".join(out_lines).rstrip() + "\n"

def compute_destination(src: Path, in_root: Path, out_root: Path) -> Path:
    rel = src.resolve().relative_to(in_root.resolve())
    return (out_root / rel).resolve()


def main() -> None:
    ap = argparse.ArgumentParser(prog="2026_01_proofread_reflow_existing")
    ap.add_argument("--proofread-root", type=Path, default=DEFAULT_PROOFREAD_ROOT)
    ap.add_argument(
        "--output-root",
        type=Path,
        default=None,
        help="If set, write reflowed files here (mirrored structure). If omitted, overwrite in place.",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    in_root: Path = args.proofread_root
    out_root: Path | None = args.output_root

    files = list(iter_p_files(in_root))
    if not files:
        print(f"No {OUTPUT_PREFIX}*.txt files found under: {in_root}")
        return

    changed = 0
    for src in files:
        original = read_text(src)
        reflowed = format_into_4_sentence_paragraphs(original)

        # Skip if already reflowed (no change)
        if reflowed == original:
            continue

        dst = src if out_root is None else compute_destination(src, in_root, out_root)

        if args.dry_run:
            print(f"[DRY_RUN] Would write: {dst}")
        else:
            write_text(dst, reflowed)

        changed += 1

    mode = "DRY RUN" if args.dry_run else "WRITE"
    print(f"{mode} complete. Files scanned: {len(files)} | Files changed: {changed}")
    if out_root is not None:
        print(f"Output root: {out_root}")


if __name__ == "__main__":
    main()

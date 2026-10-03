"""
naming.py — Filename normalization, title-casing, string cleaning.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: stdlib only
"""
from __future__ import annotations

import re

_SMALL = {"the", "a", "an", "and", "but", "or", "for", "nor", "on", "at", "to", "from", "by", "of", "in"}


def human_title_case(text: str) -> str:
    """Title-case with small-word handling (articles, conjunctions, prepositions stay lowercase)."""
    words = text.split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i not in (0, len(words) - 1) and lw in _SMALL:
            out.append(lw)
        else:
            out.append(lw.capitalize())
    return " ".join(out)


def normalize_name(name: str) -> str:
    """
    Collapse punctuation and whitespace for loose duplicate detection.
    Lower-cases, strips punctuation, collapses whitespace.
    """
    s = name.lower()
    s = re.sub(r"[\s\-_\.]+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    return " ".join(s.split())


def clean_filename(filename: str, *, title_case: bool = True) -> str:
    """
    Sanitise a filename stem:
    - strip leading/trailing whitespace and underscores
    - collapse internal runs of spaces/underscores/hyphens
    - optionally apply human_title_case
    """
    stem = re.sub(r"[\s_\-]+", " ", filename.strip().strip("_"))
    return human_title_case(stem) if title_case else stem


def insert_dash_between(part_a: str, part_b: str) -> str:
    """Return 'part_a - part_b' (Artist — Title style)."""
    return f"{part_a} - {part_b}"


def choose_artist_title(stem: str) -> tuple[str, str] | tuple[None, None]:
    """
    Try to split a filename stem into (artist, title) on ' - '.
    Returns (None, None) if the pattern isn't found.
    """
    parts = stem.split(" - ", 1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return None, None


def strip_leading_numbers(name: str) -> str:
    """
    Remove leading digits and trailing spaces from a filename stem.
    e.g. "01 Symphony No 5.pdf" → "Symphony No 5.pdf"
    Mirrors strip_leading_numbers_from_pdfs.sh behaviour.
    """
    return re.sub(r"^\d+\s*", "", name)

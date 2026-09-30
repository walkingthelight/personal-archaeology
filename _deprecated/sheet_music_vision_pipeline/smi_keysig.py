# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_keysig.py. Not maintained; may reference paths or services that no longer exist.
"""Key-signature helpers: parse a key name from free text, map to forScore's
keysf (sharps/flats, -7..7) and keymi (0=major, 1=minor) keywords.
"""
import re

MAJOR_KEYS = {
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
    "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7,
}
MINOR_KEYS = {
    "A": 0, "E": 1, "B": 2, "F#": 3, "C#": 4, "G#": 5, "D#": 6, "A#": 7,
    "D": -1, "G": -2, "C": -3, "F": -4, "Bb": -5, "Eb": -6, "Ab": -7,
}

FLAT_WORDS = {"flat": "b", "-flat": "b"}
SHARP_WORDS = {"sharp": "#", "-sharp": "#"}

# explicit "<letter><accidental?> <mode word>" e.g. "F# Minor", "B Flat Maj", "Ab Major"
EXPLICIT_RE = re.compile(
    r"\b([A-Ga-g])\s*(#|b\b|-?flat|-?sharp)?\s*(maj(?:or)?|min(?:or)?)\b",
    re.IGNORECASE,
)
# bare parenthetical shorthand e.g. "(Eb)" "(bb)" "(c)" "(F#)" -- assume major
PAREN_RE = re.compile(r"\(([A-Ga-g])(b|#)?\)")


def _normalize_letter(letter: str, accidental: str | None) -> str:
    letter = letter.upper()
    if not accidental:
        return letter
    a = accidental.lower()
    if a in ("b",) or a in FLAT_WORDS.values() or "flat" in a:
        return letter + "b"
    if a in ("#",) or "sharp" in a:
        return letter + "#"
    return letter


def parse_key(text: str) -> tuple[str, bool] | None:
    """Returns (note_name, is_minor) or None if no key found in text."""
    m = EXPLICIT_RE.search(text)
    if m:
        letter, accidental, mode = m.groups()
        note = _normalize_letter(letter, accidental)
        is_minor = mode.lower().startswith("min")
        table = MINOR_KEYS if is_minor else MAJOR_KEYS
        if note in table:
            return note, is_minor
        return None
    m = PAREN_RE.search(text)
    if m:
        letter, accidental = m.groups()
        note = _normalize_letter(letter, accidental)
        if note in MAJOR_KEYS:
            return note, False
    return None


def key_to_forscore(note: str, is_minor: bool) -> tuple[int, int] | None:
    table = MINOR_KEYS if is_minor else MAJOR_KEYS
    if note not in table:
        return None
    return table[note], (1 if is_minor else 0)


def key_display(note: str, is_minor: bool) -> str:
    return f"{note}m" if is_minor else note

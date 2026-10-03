"""Shared parsing for plain-text, field-labelled model output.

Personal Archaeology batch passes ask the model for plain text in the form
`field: value`, deliberately not JSON (forced-JSON with adaptive thinking caused a
runaway-thinking failure in an earlier project). A long value can run the model's own
line break together with the next label on the same line ("...choice., shape: day-narrative"),
so labels are located anywhere in the text and each value is the slice up to the next
label, rather than one anchored regex per line.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import re
from functools import lru_cache


@lru_cache(maxsize=None)
def _marker_re(fields):
    return re.compile(r"(?<![a-zA-Z_])(" + "|".join(fields) + r")\s*:\s*", re.IGNORECASE)


def scan_fields(text, fields):
    """Return {field: value} for each label found in `text`, in order of appearance.

    Only the first occurrence of a label counts. Labels match case-insensitively and are
    returned lower-cased. A value runs to the next label (or end of text), stripped, with a
    trailing comma/whitespace run removed (leftover before a same-line next label).
    `fields` is a sequence of label names; absent labels are simply missing from the result.
    """
    ordered = []
    seen = set()
    for m in _marker_re(tuple(fields)).finditer(text):
        field = m.group(1).lower()
        if field in seen:
            continue
        seen.add(field)
        ordered.append((field, m.start(), m.end()))
    ordered.sort(key=lambda t: t[1])

    values = {}
    for i, (field, _start, val_start) in enumerate(ordered):
        val_end = ordered[i + 1][1] if i + 1 < len(ordered) else len(text)
        raw_val = text[val_start:val_end].strip()
        raw_val = re.sub(r"[,\s]+$", "", raw_val)
        values[field] = raw_val
    return values


def missing_fields(values, fields):
    """Labels from `fields` (in the given order) absent from `values`."""
    return [f for f in fields if f not in values]

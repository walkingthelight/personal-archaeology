"""Essay-Worthy Backlog Scoring (Part C): scores each essay-worthy post on coherence,
completeness and clarity and suggests a category/title.

One post per call, single block of `field: value` lines. Request-building (the prompt) stays
in py scripts/essay_scoring_build_requests.py; this module only says where the files are and
how to read the answer.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import re

from pa import paths
from pa.batch.parsing import missing_fields, scan_fields
from pa.batch.spec import PassSpec

FIELDS = [
    "coherence",
    "completeness",
    "clarity",
    "summary",
    "shape",
    "quote_density",
    "suggested_category",
    "suggested_title",
]

VALID_SHAPES = {
    "single-thesis-essay",
    "day-narrative",
    "meme-or-qa-format",
    "quote-heavy",
    "punditry",
    "other",
}


def parse_response_text(text):
    """Returns (record_dict, list_of_problems). record_dict is None if any required field is
    entirely missing (not just malformed)."""
    values = scan_fields(text, FIELDS)
    missing = missing_fields(values, FIELDS)
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = dict(values)

    for f in ("coherence", "completeness", "clarity"):
        try:
            n = int(re.match(r"\d+", record[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {record[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    try:
        qd = int(re.match(r"\d+", record["quote_density"]).group())
    except (AttributeError, ValueError):
        problems.append(f"quote_density not parseable as int: {record['quote_density']!r}")
        qd = None
    if qd is not None and not (0 <= qd <= 100):
        problems.append(f"quote_density out of 0-100 range: {qd}")
    record["quote_density"] = qd

    shape_norm = record["shape"].strip().lower()
    if shape_norm not in VALID_SHAPES:
        problems.append(f"shape not in valid set: {record['shape']!r}")
    record["shape"] = shape_norm

    if None in (record["coherence"], record["completeness"], record["clarity"]):
        record["composite"] = None
    else:
        record["composite"] = record["coherence"] + record["completeness"] + record["clarity"]

    return record, problems


SPEC = PassSpec(
    name="essay_scoring",
    data_dir=paths.EXCAVATION_TOOLS / "treasure_map",
    parse=parse_response_text,
)

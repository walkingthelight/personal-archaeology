"""Fiction Scoring pass (vignette + character-concept buckets): scores each piece on plot,
characters, setting, development and wit (1-5, each with a justification) and drafts a
catalog card (title, summary, detailed description, five open questions) in the same call.
One piece per call; output is `field: value` lines.

Every quoted span in detailed_description is verified verbatim against the source post
(pa/batch/quotes.py). Request-building (the prompt) stays in
py scripts/fiction_scoring_build_requests.py. (development/wit as standalone axes were later
retired in favour of the SDW triad — this pass records what was actually asked.)

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import re

from pa import paths
from pa.batch.parsing import missing_fields, scan_fields
from pa.batch.quotes import quote_postcheck
from pa.batch.spec import PassSpec
from pa.passes.common import treasuremap_sources

SCORE_FIELDS = ["plot", "characters", "setting", "development", "wit"]
JUSTIFICATION_FIELDS = [f"{f}_justification" for f in SCORE_FIELDS]
OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]

FIELDS = ["title", "category", "summary"]
for _f in SCORE_FIELDS:
    FIELDS.append(_f)
    FIELDS.append(f"{_f}_justification")
FIELDS.append("detailed_description")
FIELDS.extend(OPEN_QUESTION_FIELDS)


def parse_response_text(text):
    """Returns (record_dict, list_of_problems). record_dict is None if any required field is
    entirely missing (not just malformed)."""
    values = scan_fields(text, FIELDS)
    missing = missing_fields(values, FIELDS)
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = dict(values)

    for f in SCORE_FIELDS:
        try:
            n = int(re.match(r"\d+", record[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {record[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    if record["category"].strip().lower() != "fiction":
        problems.append(f"category not 'Fiction': {record['category']!r}")

    for f in ("title", "summary", "detailed_description", *JUSTIFICATION_FIELDS, *OPEN_QUESTION_FIELDS):
        if not record[f].strip():
            problems.append(f"{f} is empty")

    return record, problems


SPEC = PassSpec(
    name="fiction_scoring",
    data_dir=paths.ARCHIVE_INDEX,
    parse=parse_response_text,
    load_context=treasuremap_sources,
    postcheck=quote_postcheck("detailed_description"),
    flagged_style="lines",
)

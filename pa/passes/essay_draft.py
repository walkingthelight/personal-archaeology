"""Essay Draft pass: drafts a catalog card (title, summary, detailed description, five open
questions) for each scored-worthy essay. One post per call; output is `field: value` lines.

Every quoted span in detailed_description is verified verbatim against the source post
(pa/batch/quotes.py). Request-building (the prompt) stays in
py scripts/essay_draft_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
from pa import paths
from pa.batch.parsing import missing_fields, scan_fields
from pa.batch.quotes import quote_postcheck
from pa.batch.spec import PassSpec
from pa.passes.common import treasuremap_sources

OPEN_QUESTION_FIELDS = [f"open_question_{i}" for i in range(1, 6)]
FIELDS = ["title", "summary", "detailed_description", *OPEN_QUESTION_FIELDS]


def parse_response_text(text):
    """Returns (record_dict, list_of_problems). record_dict is None if any required field is
    entirely missing (not just malformed)."""
    values = scan_fields(text, FIELDS)
    missing = missing_fields(values, FIELDS)
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = dict(values)
    for f in FIELDS:
        if not record[f].strip():
            problems.append(f"{f} is empty")
    return record, problems


SPEC = PassSpec(
    name="essay_draft",
    data_dir=paths.ARCHIVE_INDEX,
    parse=parse_response_text,
    load_context=treasuremap_sources,
    postcheck=quote_postcheck("detailed_description"),
    flagged_style="lines",
)

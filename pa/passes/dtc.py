"""Draft+Tag Combined (DTC) pass: one call per raw entry that drafts a catalog card AND tags it.

Track-aware: fiction_full / essay_full / reduced each expect a different field set; the
manifest's "track" for each custom_id says which (the runner passes it as `meta`).
Lessons from the earlier tagging pass are built in rather than rediscovered:
- a response containing more than one ===ENTRY: marker is rejected outright (the model
  corrected itself mid-answer and left its uncorrected first draft in place);
- only "core" fields are required — motif/person candidate slots are optional (a model that
  has finished listing candidates sometimes just stops);
- category / shape / status are validated against real enums, not just presence;
- motifs and proposed candidates must be *shaped* like lowercase-hyphenated tags, never a
  sentence, title or name; lineage and candidate fields use "|", not a comma.
provenance is never parsed from the model: it is known from which source file an entry came
from and is injected in dtc_build_index.py.

Request-building (the prompt) stays in py scripts/dtc_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import re

from pa import paths
from pa.batch.parsing import scan_fields
from pa.batch.spec import PassSpec

SHAPE_VALUES = {"single-thesis-essay", "day-narrative", "quote-heavy", "meme-or-qa-format", "punditry", "other"}
STATUS_RE = re.compile(r"^(standalone|flagged-for-review|cross-ref-pending|superseded-by:.+)$")
MOTIF_SHAPE_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

DRAFT_COMMON_FIELDS = ["title", "summary", "detailed_description"] + [f"open_question_{i}" for i in range(1, 6)]

FICTION_RUBRIC_FIELDS = ["plot", "plot_justification", "characters", "characters_justification",
                         "setting", "setting_justification", "development", "development_justification",
                         "wit", "wit_justification"]
ESSAY_RUBRIC_FIELDS = ["coherence", "completeness", "clarity"]

TAG_COMMON_FIELDS = ["category", "quality_structure", "quality_developed", "quality_wit",
                     "motifs", "lineage", "status", "persons"]

MOTIF_CANDIDATE_FIELDS = [f"motif_candidate_{i}" for i in range(1, 6)]
PERSON_CANDIDATE_FIELDS = [f"person_candidate_{i}" for i in range(1, 9)]
CANDIDATE_FIELDS = MOTIF_CANDIDATE_FIELDS + PERSON_CANDIDATE_FIELDS

TRACK_FIELDS = {
    "fiction_full": DRAFT_COMMON_FIELDS + FICTION_RUBRIC_FIELDS + TAG_COMMON_FIELDS + CANDIDATE_FIELDS,
    "essay_full": DRAFT_COMMON_FIELDS + ESSAY_RUBRIC_FIELDS + TAG_COMMON_FIELDS + ["shape"] + CANDIDATE_FIELDS,
    "reduced": DRAFT_COMMON_FIELDS + TAG_COMMON_FIELDS + CANDIDATE_FIELDS,
}

TRACK_QUALITY_INT_FIELDS = {
    "fiction_full": ["plot", "characters", "setting", "development", "wit", "quality_structure", "quality_developed", "quality_wit"],
    "essay_full": ["coherence", "completeness", "clarity", "quality_structure", "quality_developed", "quality_wit"],
    "reduced": ["quality_structure", "quality_developed", "quality_wit"],
}


def valid_categories(catalog_dir=None):
    """'Essays: <subfolder>' / 'Fiction: <subfolder>' for every subfolder of the live catalog."""
    catalog_dir = catalog_dir or paths.CATALOG
    out = set()
    for top_level in ("Fiction", "Essays"):
        top_dir = catalog_dir / top_level
        if not top_dir.is_dir():
            continue
        for sub in top_dir.iterdir():
            if sub.is_dir():
                out.add(f"{top_level}: {sub.name}")
    return out


# Read once at import, as the original did. Tests replace this with a fixed set.
VALID_CATEGORIES = valid_categories()


def split_list(raw, sep=","):
    raw = raw.strip()
    if not raw or raw.lower() in ("none", "n/a", "null"):
        return []
    return [item.strip() for item in raw.split(sep) if item.strip()]


def parse_motif_candidates(values):
    return [v for f in MOTIF_CANDIDATE_FIELDS if (v := values.get(f, "").strip()) and v.lower() not in ("none", "n/a", "null")]


def parse_person_candidates(values):
    out = []
    for f in PERSON_CANDIDATE_FIELDS:
        raw = values.get(f, "").strip()
        if not raw or raw.lower() in ("none", "n/a", "null"):
            continue
        if "|" in raw:
            name, context = raw.split("|", 1)
            out.append({"name_as_written": name.strip(), "context_snippet": context.strip()})
        else:
            out.append({"name_as_written": raw, "context_snippet": ""})
    return out


def parse_response_text(text, track):
    if text.count("===ENTRY:") > 1:
        return None, ["response contains more than one ===ENTRY: block — likely mid-answer self-correction, discarding entirely"]

    fields = TRACK_FIELDS[track]
    values = scan_fields(text, fields)

    core_fields = [f for f in fields if f not in CANDIDATE_FIELDS]
    missing = [f for f in core_fields if f not in values]
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = {"track": track}

    for f in ("title", "summary", "detailed_description"):
        record[f] = values[f].strip()
        if not record[f]:
            problems.append(f"{f} is empty")

    for i in range(1, 6):
        f = f"open_question_{i}"
        record[f] = values[f].strip()
        if not record[f]:
            problems.append(f"{f} is empty")

    if track == "fiction_full":
        for f in ("plot_justification", "characters_justification", "setting_justification",
                  "development_justification", "wit_justification"):
            record[f] = values[f].strip()

    for f in TRACK_QUALITY_INT_FIELDS[track]:
        try:
            n = int(re.match(r"\d+", values[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {values[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    record["category"] = values["category"].strip()
    if not record["category"]:
        problems.append("category is empty")
    elif record["category"] not in VALID_CATEGORIES:
        problems.append(f"category not a recognized value: {record['category']!r}")

    if track == "essay_full":
        shape_raw = values["shape"].strip()
        record["shape"] = None if shape_raw.lower() in ("n/a", "none", "") else shape_raw
        if record["shape"] is not None and record["shape"] not in SHAPE_VALUES:
            problems.append(f"shape not a recognized value: {record['shape']!r}")
    else:
        record["shape"] = None

    record["motifs"] = split_list(values["motifs"])
    bad_motif_shape = [m for m in record["motifs"] if not MOTIF_SHAPE_RE.match(m)]
    if bad_motif_shape:
        problems.append(f"motifs not shaped like hyphenated tags: {bad_motif_shape}")

    record["lineage"] = split_list(values["lineage"], sep="|")

    record["status"] = values["status"].strip()
    if not record["status"]:
        problems.append("status is empty")
    elif not STATUS_RE.match(record["status"]):
        problems.append(f"status not a recognized value: {record['status']!r}")

    record["persons"] = split_list(values["persons"])

    record["motif_candidates"] = parse_motif_candidates(values)
    bad_candidate_shape = [m for m in record["motif_candidates"] if not MOTIF_SHAPE_RE.match(m)]
    if bad_candidate_shape:
        problems.append(f"motif_candidates not shaped like hyphenated tags: {bad_candidate_shape}")

    record["person_candidates"] = parse_person_candidates(values)

    return record, problems


def parse(text, meta):
    """Runner entry point: `meta` is this custom_id's manifest entry (carries the track)."""
    return parse_response_text(text, meta["track"])


SPEC = PassSpec(
    name="dtc",
    data_dir=paths.ARCHIVE_INDEX,
    parse=parse,
    parse_needs_meta=True,
    flagged_style="lines",
    retry_max_tokens=16000,
)

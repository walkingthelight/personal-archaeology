"""JTI Entry Tagging pass (catalog cards only): one call per card that tags it — category,
quality scores, shape, motifs, provenance, lineage, status, persons — and proposes new
motif/person candidates.

No quote-verbatim check here (unlike the drafting passes): this pass doesn't ask the model to
quote the source, only to classify against reference lists. Validation: required fields present,
quality scores 1-5 ints, and category/shape/status/provenance checked against their real closed
enums (a handful of responses leaked raw model reasoning into these fields on the full
3,082-entry run). A response containing more than one ===ENTRY: block is rejected outright: the
model caught itself mid-answer and restarted, and the contamination isn't reliably confined to
fields after the restart marker.

Request-building (the prompt) stays in py scripts/tag_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import re

from pa import paths
from pa.batch.parsing import scan_fields
from pa.batch.spec import PassSpec

SHAPE_VALUES = {"single-thesis-essay", "day-narrative", "quote-heavy", "meme-or-qa-format", "punditry", "other"}
PROVENANCE_VALUES = {"livejournal", "dayone", "ohlife", "gkeep", "vlog", "chat-pitch"}
STATUS_RE = re.compile(r"^(standalone|flagged-for-review|cross-ref-pending|superseded-by:.+)$")


def valid_categories(catalog_dir=None):
    """{'Fiction: Speculative & Game Premises', ...} — read live from the real folder names."""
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

MOTIF_CANDIDATE_FIELDS = [f"motif_candidate_{i}" for i in range(1, 6)]
PERSON_CANDIDATE_FIELDS = [f"person_candidate_{i}" for i in range(1, 9)]

FIELDS = [
    "category",
    "quality_structure",
    "quality_developed",
    "quality_wit",
    "shape",
    "motifs",
    "provenance",
    "lineage",
    "status",
    "persons",
    *MOTIF_CANDIDATE_FIELDS,
    *PERSON_CANDIDATE_FIELDS,
]

QUALITY_FIELDS = ["quality_structure", "quality_developed", "quality_wit"]


def split_list(raw, sep=","):
    raw = raw.strip()
    if not raw or raw.lower() in ("none", "n/a", "null"):
        return []
    return [item.strip() for item in raw.split(sep) if item.strip()]


def parse_motif_candidates(values):
    out = []
    for f in MOTIF_CANDIDATE_FIELDS:
        raw = values.get(f, "").strip()
        if raw and raw.lower() not in ("none", "n/a", "null"):
            out.append(raw)
    return out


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


def parse_response_text(text):
    """Returns (record_dict, list_of_problems). record_dict is None if any required field is
    entirely missing (not just malformed), or if the response contains more than one
    ===ENTRY:...=== marker."""
    if text.count("===ENTRY:") > 1:
        return None, ["response contains more than one ===ENTRY: block — likely mid-answer self-correction, discarding entirely"]

    values = scan_fields(text, FIELDS)

    # Candidate slots are optional in practice: a model that's done listing real candidates
    # sometimes stops instead of writing "none" into every unused slot (confirmed on real
    # entries with a clean end_turn — not truncation). Only the core schema fields are required.
    core_fields = [f for f in FIELDS if f not in MOTIF_CANDIDATE_FIELDS and f not in PERSON_CANDIDATE_FIELDS]
    missing = [f for f in core_fields if f not in values]
    if missing:
        return None, [f"missing field(s): {missing}"]

    problems = []
    record = {}

    record["category"] = values["category"].strip()
    if not record["category"]:
        problems.append("category is empty")
    elif record["category"] not in VALID_CATEGORIES:
        problems.append(f"category not a recognized value: {record['category']!r}")

    for f in QUALITY_FIELDS:
        try:
            n = int(re.match(r"\d+", values[f]).group())
        except (AttributeError, ValueError):
            problems.append(f"{f} not parseable as int: {values[f]!r}")
            n = None
        if n is not None and not (1 <= n <= 5):
            problems.append(f"{f} out of 1-5 range: {n}")
        record[f] = n

    shape_raw = values["shape"].strip()
    record["shape"] = None if shape_raw.lower() in ("n/a", "none", "") else shape_raw
    if record["shape"] is not None and record["shape"] not in SHAPE_VALUES:
        problems.append(f"shape not a recognized value: {record['shape']!r}")

    record["motifs"] = split_list(values["motifs"])
    record["provenance"] = split_list(values["provenance"])
    if not record["provenance"]:
        problems.append("provenance is empty")
    else:
        bad_provenance = [p for p in record["provenance"] if p not in PROVENANCE_VALUES]
        if bad_provenance:
            problems.append(f"provenance not recognized: {bad_provenance}")
    record["lineage"] = split_list(values["lineage"], sep="|")

    record["status"] = values["status"].strip()
    if not record["status"]:
        problems.append("status is empty")
    elif not STATUS_RE.match(record["status"]):
        problems.append(f"status not a recognized value: {record['status']!r}")

    record["persons"] = split_list(values["persons"])
    record["motif_candidates"] = parse_motif_candidates(values)
    record["person_candidates"] = parse_person_candidates(values)

    return record, problems


SPEC = PassSpec(
    name="tag",
    data_dir=paths.ARCHIVE_INDEX,
    parse=parse_response_text,
    flagged_style="lines",
    retry_max_tokens=4096,
)

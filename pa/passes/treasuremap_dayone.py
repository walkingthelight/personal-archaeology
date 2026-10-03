"""Day One treasure-map triage (second source under the same taxonomy): every call scores exactly
one, already-known entry, so there is no ambiguity about which entry a block belongs to — the
`===ENTRY:…===` header carries no information and is frequently dropped by the model. Returns the
single parsed block, or None if nothing matched.

Label extraction searches for the known label strings rather than trusting comma/line structure
(robust against stray placeholder text, leaked reasoning, and wrong-keyword annotations seen in
practice). Two patterns: a strict one requiring the literal `classification:` keyword — preferred
because it skips over a "false start" preamble — and a lenient fallback for the rarer case where
the keyword never appears.

Request-building (the prompt) stays in py scripts/treasuremap_dayone_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json
import re

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec

KNOWN_LABELS = [
    "character-concept",
    "premise",
    "story-idea",
    "vignette",
    "essay-worthy",
    "poetry-lyrics",
]
LABEL_RE = {label: re.compile(re.escape(label), re.IGNORECASE) for label in KNOWN_LABELS}

STRICT_RE = re.compile(
    r"classification:\s*(.+?)\s*\n"
    r"(?:excerpt:\s*(.+?)\s*\n)?"
    r"rationale:\s*(.+?)\Z",
    re.DOTALL,
)
LENIENT_RE = re.compile(
    r"(?:===ENTRY:[0-9A-Fa-f\-]+===\s*\n)?"
    r"(.+?)\s*\n"
    r"(?:excerpt:\s*(.+?)\s*\n)?"
    r"rationale:\s*(.+?)\Z",
    re.DOTALL,
)


def extract_labels(raw):
    """Pull known label strings out of whatever noisy text sits where the label list should be."""
    if raw.strip().lower() == "none":
        return []
    found = [label for label in KNOWN_LABELS if LABEL_RE[label].search(raw)]
    if found:
        return found
    # Nothing recognized — a naive split so *something* is recorded for manual inspection.
    return [part.strip() for part in raw.split(",") if part.strip()]


def parse_response_text(text):
    text = text.strip()
    m = STRICT_RE.search(text)
    if not m:
        m = LENIENT_RE.search(text)
    if not m:
        return None
    classification_raw, excerpt_raw, rationale_raw = m.groups()
    excerpt = excerpt_raw.strip().strip('"') if excerpt_raw else None
    return {
        "classification": extract_labels(classification_raw),
        "excerpt": excerpt,
        "rationale": rationale_raw.strip(),
    }


SPEC = PassSpec(
    name="dayone",
    data_dir=paths.EXCAVATION_TOOLS / "treasure_map" / "dayone",
)


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("parsed", {})
        acc.setdefault("errors", [])
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "type": result_type})
            return
        acc["parsed"][custom_id] = parse_response_text(runner.message_text(message))

    def finish(acc, manifest, state, out):
        parsed = acc.get("parsed", {})
        errors = acc.get("errors", [])
        requested_ids = set(parsed.keys()) | {e["custom_id"] for e in errors}
        errored_ids = {e["custom_id"] for e in errors}
        missing = [cid for cid in sorted(requested_ids)   # sorted: the original iterated a set (order varied run to run)
                   if parsed.get(cid) is None and cid not in errored_ids]

        out(f"Succeeded calls: {len(parsed)}")
        out(f"Errored calls: {len(errors)}")
        out(f"Missing blocks: {len(missing)}")
        if missing:
            out(f"First few missing custom_ids: {missing[:5]}")

        result = {"parsed": parsed, "errors": errors, "missing": missing}
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"Wrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)

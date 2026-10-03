"""Facebook Cataloguing tagging + drafting pass: one call per unit of Facebook text that classifies it
(Essay / Fiction / Journaling / Vignette / Premise / Monologue / Poetry-Lyrics / none), quotes its
evidence, and drafts a card when warranted. One unit per call; answer is `===UID:…===` then
`field: value` lines with `quotes:` and `open_questions:` sub-lists.

Safeguards applied here (from `Facebook Cataloguing — Tagging Pass — Spec for Code.md` §7):
- reject multi-marker / self-correcting responses outright (more than one ===UID: marker, or a
  restated classification line) rather than keep the first occurrence;
- validate classification against the real tag enum and reason against {reposted, filler};
- mechanically verify every per-tag quote against the unit's own source text — strict match, then
  relaxed (punctuation/newline formatting), then ellipsis-joined compressed quotes segment by
  segment (legitimate convention, confirmed on real output). A miss is a hard problem. Quoted
  substrings inside detailed_description are checked too but only produce informational notes
  (naive quote-pair extraction is unreliable on nested/short quotes; every miss found traced to
  that artifact, never a fabrication);
- anti-truncation: every requested uid must yield a parsed record;
- real per-unit token usage from the batch result, not estimated.

NOTE: this is a different quote-verification standard from pa/batch/quotes.py (the drafting passes'
single strict-normalized check). They are deliberately not merged.

The default files are the FULL run; the prototype run's files are reachable with the CLI overrides.
Request-building (the prompt) stays in py scripts/facebook_tagging_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json
import re

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec

KNOWN_TAGS = {"Essay", "Fiction", "Journaling", "Vignette", "Premise", "Monologue", "Poetry-Lyrics"}
KNOWN_REASONS = {"reposted", "filler"}

MARKER_RE = re.compile(r"===UID:([0-9a-fA-F-]+)===")
FIELD_LINE_RE = re.compile(
    r"^(classification|reason|rationale|title|summary|detailed_description):\s*(.*)$"
)
QUOTE_LINE_RE = re.compile(r'^\s*([A-Za-z-]+):\s*"(.*)"\s*$')
OPEN_Q_LINE_RE = re.compile(r"^\s*\d+\.\s*(.+)$")
QUOTED_SUBSTRING_RE = re.compile(r'"([^"]{8,})"')


def unescape_quote(s):
    return s.replace('\\"', '"')


def normalize_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def relaxed_normalize(s):
    """Looser match for auditing near-misses: collapses a literal escaped
    "\\n" (the model sometimes writes this instead of a real newline or the
    instructed single-space collapse) to whitespace, folds curly quotes to
    straight, and strips leading/trailing punctuation/quote marks a model
    naturally adds when embedding a fragment into its own sentence (a
    trailing comma where the source had a semicolon, a closing period
    absorbed into the surrounding sentence, etc.) -- not a substitute for
    the strict check, only a second look before calling something a real
    fabrication."""
    s = (s or "").replace("\\n", " ").replace(" / ", " ")
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = normalize_ws(s)
    return s.strip(" .,;:!?\"'—–-").lower()


def parse_block(block_text):
    """Parses one ===UID:...=== block's body into structured fields. Returns
    (record, problems) -- problems is a list of strings, non-fatal issues
    logged rather than silently swallowed."""
    lines = block_text.split("\n")
    record = {
        "classification": None, "reason": None, "quotes": {}, "rationale": None,
        "title": None, "summary": None, "detailed_description": None, "open_questions": [],
    }
    problems = []
    i = 0
    current_multiline_field = None
    multiline_buffer = []

    def flush_multiline():
        if current_multiline_field:
            record[current_multiline_field] = normalize_ws(" ".join(multiline_buffer))

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.lower() == "quotes:":
            flush_multiline()
            current_multiline_field = None
            multiline_buffer = []
            i += 1
            while i < len(lines) and QUOTE_LINE_RE.match(lines[i]):
                m = QUOTE_LINE_RE.match(lines[i])
                tag, quote = m.group(1).strip(), unescape_quote(m.group(2))
                record["quotes"][tag] = quote
                i += 1
            continue

        if stripped.lower() == "open_questions:":
            flush_multiline()
            current_multiline_field = None
            multiline_buffer = []
            i += 1
            while i < len(lines) and (OPEN_Q_LINE_RE.match(lines[i]) or not lines[i].strip()):
                if lines[i].strip():
                    record["open_questions"].append(OPEN_Q_LINE_RE.match(lines[i]).group(1).strip())
                i += 1
            continue

        m = FIELD_LINE_RE.match(line)
        if m:
            flush_multiline()
            field, value = m.group(1), m.group(2)
            if field == "classification":
                record["classification"] = [t.strip() for t in value.split(",")] if value.strip().lower() != "none" else ["none"]
                current_multiline_field = None
            elif field == "reason":
                record["reason"] = value.strip()
                current_multiline_field = None
            elif field == "rationale":
                current_multiline_field = "rationale"
                multiline_buffer = [value]
            elif field == "title":
                current_multiline_field = "title"
                multiline_buffer = [value]
            elif field == "summary":
                current_multiline_field = "summary"
                multiline_buffer = [value]
            elif field == "detailed_description":
                current_multiline_field = "detailed_description"
                multiline_buffer = [value]
            i += 1
            continue

        if current_multiline_field:
            multiline_buffer.append(line)
        elif stripped:
            problems.append(f"unrecognized line: {stripped[:80]!r}")
        i += 1

    flush_multiline()
    return record, problems


ELLIPSIS_RE = re.compile(r"\s*\.\.\.\s*|\s*…\s*")


def is_verified_ellipsis_quote(quote, norm_source, relaxed_source):
    """A quote containing an ellipsis is a legitimate compressed-quote
    convention (elides material between two genuinely verbatim spans, e.g.
    "opening line... closing line") -- confirmed against real full-run
    output, not assumed: every ellipsis-containing quote checked by hand
    had both sides verbatim in source, one had a single-word verbatim-drift
    on an otherwise-real stage direction. Verified only if the quote
    actually contains an ellipsis AND every non-trivial segment (more than
    2 words, so a bare fragment doesn't trivially "verify") is found in the
    source, in either the strict or relaxed sense."""
    if not ELLIPSIS_RE.search(quote):
        return False
    segments = [s.strip() for s in ELLIPSIS_RE.split(quote) if s.strip()]
    if not segments:
        return False
    for seg in segments:
        if len(seg.split()) <= 2:
            continue  # too short to be a meaningful independent check
        if normalize_ws(seg) not in norm_source and relaxed_normalize(seg) not in relaxed_source:
            return False
    return True


def validate_record(record, source_text, problems, quote_audit_notes):
    if record["classification"] is None:
        problems.append("missing classification")
        return
    bad_tags = [t for t in record["classification"] if t != "none" and t not in KNOWN_TAGS]
    if bad_tags:
        problems.append(f"invalid classification tag(s): {bad_tags}")

    is_none = record["classification"] == ["none"]
    if is_none:
        if record["reason"] not in KNOWN_REASONS:
            # sorted: the original formatted the set directly, so the order varied from run to run
            allowed = "{" + ", ".join(repr(x) for x in sorted(KNOWN_REASONS)) + "}"
            problems.append(f"classification=none but reason is {record['reason']!r}, not in {allowed}")
        if record["quotes"]:
            problems.append("classification=none but quotes present")
    else:
        if record["reason"]:  # empty string is a harmless unused template line, not a real value
            problems.append(f"reason present ({record['reason']!r}) but classification is not none")
        for tag in record["classification"]:
            if tag not in record["quotes"]:
                problems.append(f"tag {tag!r} has no quote")

    # Mechanical quote verification -- every quotes: entry, string-matched
    # against the actual source text, full audit not a sample. This is the
    # spec's binding rule (§2's anti-fabrication requirement is stated
    # against these per-tag quotes specifically), so a real miss here is a
    # hard problem, not just an audit note.
    norm_source = normalize_ws(source_text)
    relaxed_source = relaxed_normalize(source_text)
    for tag, quote in record["quotes"].items():
        if normalize_ws(quote) in norm_source:
            continue
        if relaxed_normalize(quote) in relaxed_source:
            quote_audit_notes.append(f"quote for tag {tag!r} matched only after relaxing punctuation/newline formatting: {quote[:80]!r}")
            continue
        if is_verified_ellipsis_quote(quote, norm_source, relaxed_source):
            quote_audit_notes.append(f"quote for tag {tag!r} is an ellipsis-joined compressed quote -- every segment verified independently: {quote[:80]!r}")
            continue
        problems.append(f"QUOTE NOT VERIFIED for tag {tag!r}: {quote[:80]!r}")

    # Same check against quoted substrings inside detailed_description --
    # informational only, not a hard flag. Piloted against this prototype:
    # naive quote-pair regex extraction is genuinely unreliable on prose
    # with nested/short quoted fragments (a quoted single word shorter than
    # the length floor shifts which quote marks the regex treats as a pair,
    # capturing connective narration as a fake "quote") -- every miss found
    # this way traced to that artifact or to punctuation/newline formatting,
    # never to an actual fabrication, confirming the spec's own expectation
    # ("legitimate close paraphrase a naive string-match can't distinguish
    # from quotation... treat a near-miss as something to look at by hand,
    # not an automatic fabrication verdict"). Kept for visibility, not
    # treated as a review-blocking problem.
    if record["detailed_description"]:
        for m in QUOTED_SUBSTRING_RE.finditer(record["detailed_description"]):
            q = m.group(1)
            if normalize_ws(q) in norm_source:
                continue
            if relaxed_normalize(q) in relaxed_source:
                continue
            quote_audit_notes.append(f"description quote near-miss (unverified even relaxed): {q[:80]!r}")

    has_draft = record["title"] is not None
    if has_draft:
        if len(record["open_questions"]) != 5:
            problems.append(f"draft present but open_questions has {len(record['open_questions'])} entries, expected 5")
        if is_none or record["classification"] == ["Journaling"] or "Poetry-Lyrics" in record["classification"]:
            problems.append("draft present but classification table says it shouldn't be (none/Journaling-only/Poetry-Lyrics)")
    else:
        contentful = set(record["classification"] or []) - {"none", "Journaling", "Poetry-Lyrics"}
        if contentful and "Poetry-Lyrics" not in (record["classification"] or []):
            problems.append(f"draft missing but classification {record['classification']} should have triggered one")


def parse_response_text(text, uid, source_text):
    markers = MARKER_RE.findall(text)
    if len(markers) > 1:
        return None, [f"multi-marker response ({len(markers)} markers) -- rejected outright, not first-occurrence-parsed"], []

    if len(markers) == 0:
        # The model frequently drops the ===UID:=== header even though it's
        # asked for -- same known behavior as the Day One treasure-map pass
        # (treasuremap_dayone_fetch_results.py's own comment: "frequently
        # dropped by the model"). Since each call scores exactly one,
        # already-known unit, a missing header carries no real ambiguity --
        # fall back to treating the whole response as the block body,
        # exactly like that precedent's own lenient path. One further
        # wrinkle observed in this prototype: the model occasionally echoes
        # the user turn's own "UID: <uid>" / "DATE: <date>" input-labeling
        # convention instead of the requested ===UID:...=== marker -- strip
        # any such leading echo lines before field parsing, since they're
        # harmless leftover formatting, not a data problem.
        body = re.sub(r"^(UID|DATE|UNIT TEXT):.*\n", "", text, flags=re.MULTILINE)
    else:
        body = text.split("===UID:" + markers[0] + "===", 1)[1]
    # Also reject if a field appears to restate itself (a second "classification:"
    # line after the first, outside the legitimate quotes:/open_questions: blocks)
    class_line_count = len(re.findall(r"^classification:", body, re.MULTILINE))
    if class_line_count > 1:
        return None, [f"classification restated {class_line_count} times -- self-correcting response, rejected"], []

    record, format_notes = parse_block(body)
    problems = []
    quote_audit_notes = list(format_notes)  # e.g. a stray preamble line before the real block -- cosmetic, doesn't corrupt parsed fields
    validate_record(record, source_text, problems, quote_audit_notes)
    record["uid"] = uid
    return record, problems, quote_audit_notes


SPEC = PassSpec(
    name="facebook_tagging_full",
    data_dir=paths.EXCAVATION_TOOLS / "facebook_tagging",
    parsed_file="facebook_tagging_full_parsed.jsonl",
    poll_interval=20,
)
POPULATION_FILE = "facebook_tagging_full_population.jsonl"
REPORT_FILE = "facebook_tagging_full_report.json"


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None,
          population=POPULATION_FILE, report_out=REPORT_FILE):
    """Poll, parse every response with its unit's own source text, print the report, and write the
    JSONL rows (spec.parsed_path) plus the report JSON. population/report_out are file names in
    the pass's data dir (or full paths)."""
    population_path = spec.data_dir / population
    report_path = spec.data_dir / report_out
    pop = {json.loads(l)["uid"]: json.loads(l)["text"] for l in population_path.open(encoding="utf-8")}

    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("records", [])
        acc.setdefault("errors", [])
        acc.setdefault("in_tok", 0)
        acc.setdefault("out_tok", 0)
        uid = manifest[custom_id]["uid"]
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "uid": uid, "type": result_type})
            return
        text = runner.message_text(message)
        usage = message.usage
        acc["in_tok"] += usage.input_tokens
        acc["out_tok"] += usage.output_tokens
        record, problems, quote_audit_notes = parse_response_text(text, uid, pop.get(uid, ""))
        acc["records"].append({
            "uid": uid, "custom_id": custom_id, **manifest[custom_id],
            "record": record, "problems": problems, "quote_audit_notes": quote_audit_notes,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "raw_text": text,
        })

    def finish(acc, manifest, state, out):
        records = acc.get("records", [])
        errors = acc.get("errors", [])
        total_input_tokens, total_output_tokens = acc.get("in_tok", 0), acc.get("out_tok", 0)
        requested_uids = {m["uid"] for m in manifest.values()}
        got_uids = {r["uid"] for r in records} | {e["uid"] for e in errors}
        missing = requested_uids - got_uids

        clean = [r for r in records if not r["problems"]]
        flagged = [r for r in records if r["problems"]]
        drafted = [r for r in records if r["record"] and r["record"].get("title")]
        with_audit_notes = [r for r in records if r["quote_audit_notes"]]

        n = len(records)
        out("")
        out("=== Prototype results ===")
        out(f"Requested: {len(requested_uids)}  Succeeded: {len(records)}  API errors: {len(errors)}  Missing: {len(missing)}")
        out(f"Clean (no problems): {len(clean)}  Flagged for review: {len(flagged)}")
        out(f"Drafted: {len(drafted)} of {n}")
        out(f"Units with a quote-audit note (informational, not a problem): {len(with_audit_notes)}")
        if n:
            out(f"Avg input tokens/unit: {total_input_tokens/n:.0f}  Avg output tokens/unit: {total_output_tokens/n:.0f}")
            out(f"Total input tokens: {total_input_tokens}  Total output tokens: {total_output_tokens}")
        if missing:
            out(f"MISSING uids: {sorted(missing)}")
        if flagged:
            out("\n=== Flagged units (real problems) ===")
            for r in flagged:
                out(f"  {r['uid']} [{r['corpus']}] -> {r['problems']}")
        if with_audit_notes:
            out("\n=== Quote-audit notes (informational -- near-misses that verified once punctuation/formatting was relaxed) ===")
            for r in with_audit_notes:
                out(f"  {r['uid']} [{r['corpus']}] -> {r['quote_audit_notes']}")

        report = {
            "requested": len(requested_uids), "succeeded": len(records), "errors": len(errors),
            "missing": sorted(missing), "clean": len(clean), "flagged": len(flagged), "drafted": len(drafted),
            "units_with_quote_audit_notes": len(with_audit_notes),
            "total_input_tokens": total_input_tokens, "total_output_tokens": total_output_tokens,
            "avg_input_tokens": total_input_tokens / n if n else 0,
            "avg_output_tokens": total_output_tokens / n if n else 0,
        }
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        with spec.parsed_path.open("w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        out(f"\nWrote {spec.parsed_path}")
        out(f"Wrote {report_path}")
        return records

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)


def retry(spec=SPEC, custom_ids=None, client=None, out=print, population=POPULATION_FILE):
    """Re-send units whose record has no classification (genuine generation failures) one at a time,
    re-parse with this module's parser, and merge recoveries into the JSONL in place. SPENDS API
    CREDITS. (`custom_ids` is accepted for CLI symmetry but the failure set is read from the file.)"""
    requests = {r["custom_id"]: r for r in json.loads(spec.requests_path.read_text(encoding="utf-8"))}
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8"))
    pop = {json.loads(l)["uid"]: json.loads(l)["text"] for l in (spec.data_dir / population).open(encoding="utf-8")}
    rows = [json.loads(l) for l in spec.parsed_path.open(encoding="utf-8")]
    by_uid = {r["uid"]: r for r in rows}

    targets = [r for r in rows if not r["record"] or not r["record"].get("classification")]
    out(f"Retrying {len(targets)} genuine generation failures (no classification recovered)")

    client = runner._client(client)
    still_failed = []
    for row in targets:
        uid = row["uid"]
        custom_id = row["custom_id"]
        params = dict(requests[custom_id]["params"])

        response = client.messages.create(**params)
        text = runner.message_text(response)
        record, problems, quote_audit_notes = parse_response_text(text, uid, pop.get(uid, ""))

        ok = bool(record and record.get("classification"))
        out(f"  {uid[:8]} stop_reason={response.stop_reason} output_tokens={response.usage.output_tokens} "
            f"-> {'RECOVERED' if ok else 'still failed'}")

        if ok:
            by_uid[uid] = {
                **row, "record": record, "problems": problems, "quote_audit_notes": quote_audit_notes,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                "raw_text": text, "retried": True,
            }
        else:
            still_failed.append(uid)

    with spec.parsed_path.open("w", encoding="utf-8") as f:
        for uid in by_uid:
            f.write(json.dumps(by_uid[uid], ensure_ascii=False) + "\n")

    out(f"\nRecovered: {len(targets) - len(still_failed)} of {len(targets)}")
    if still_failed:
        out(f"Still failed after retry (left flagged, not further auto-retried): {still_failed}")
    out(f"Wrote {spec.parsed_path}")

"""Facebook Essay Subfolder Classification: two calls per Essay-tagged unit — Call A picks the existing
topic subfolder (and may propose an open-vocabulary sub_label); Call B re-checks already-filed cards
and raises a `misfile_flag` when one looks misfiled. One unit per call; answer is `===UID:…===` then
`field: value` lines.

Gated vocabulary growth applies: a proposed sub_label outside the seed vocabulary is recorded as an
informational note ("NEW sub_label not in seed vocab"), never a failure — a sub-label only becomes a
real subfolder once 3+ independent units converge on it (see the Guidelines). Misfile flags that are
merely negations ("no misfile") are filtered (`is_genuine_misfile`).

The default files are the FULL run (`full_*`); the test wave's are reachable with the CLI overrides.
Request-building (the prompts) stays in py scripts/facebook_essays_subfolder_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json
import re

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec

KNOWN_SUBFOLDERS = {
    "Family, Grief & Memory", "Media & Pop Culture Criticism", "Philosophy & Frameworks",
    "Politics, Law & Society", "Queer Identity & Bear Culture", "Race, Language & Latino Identity",
    "Relationships & Love", "Self & Psychology", "Sports", "Work, Money & Ambition", "Writing, Voice & Craft",
}
SUB_LABEL_SEED_VOCAB = {
    "adhd-neurodivergence", "attachment-relational-psychology", "shame-guilt-self-worth",
    "body-image-size", "anxiety-emotional-regulation", "grief-loss-processing",
    "identity-self-concept", "dating-singleness-psychology", "addiction-recovery-coping",
    "loneliness-isolation",
}

MARKER_RE = re.compile(r"===UID:([0-9a-fA-F-]+)===")
SINGLE_LINE_FIELDS = {"subfolder", "sub_label", "misfile_flag"}
MULTILINE_FIELDS = {"rationale"}
FIELD_LINE_RE = re.compile(r"^(subfolder|sub_label|misfile_flag|rationale):\s*(.*)$")

# Confirmed-real contamination pattern (4/491 in the Call B full run, before
# this prompt tightening): the model sometimes writes a misfile_flag line
# that talks through the possibility and then rejects it -- text present,
# but not a genuine flag. Filtered out of any downstream action list.
NEGATION_RE = re.compile(
    r"\b(no misfile|no clear misfile|no flag needed|so no\b|not a misfile|"
    r"still fits|stays (a )?(defensible|fine)|defensible|"
    r"does not (need|require) (a )?flag)\b",
    re.IGNORECASE,
)


def is_genuine_misfile(text):
    if not text or text.strip().lower() == "none":
        return False  # a second contamination pattern: the model writing the literal word "none" instead of omitting the line
    return not NEGATION_RE.search(text)


def normalize_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_block(block_text):
    lines = block_text.split("\n")
    record = {"subfolder": None, "sub_label": None, "misfile_flag": None, "rationale": None}
    problems = []
    current_field = None
    buffer = []

    def flush():
        if current_field in MULTILINE_FIELDS:
            record[current_field] = normalize_ws(" ".join(buffer))

    for line in lines:
        m = FIELD_LINE_RE.match(line)
        if m:
            flush()
            field, value = m.group(1), m.group(2)
            if field in SINGLE_LINE_FIELDS:
                record[field] = value.strip()
                current_field = None
            else:
                current_field = field
                buffer = [value]
            continue
        if current_field:
            buffer.append(line)
        elif line.strip():
            problems.append(f"unrecognized line: {line.strip()[:80]!r}")
    flush()
    return record, problems


def validate_record(call, record, problems):
    if call == "A":
        if not record["subfolder"]:
            problems.append("missing subfolder")
        elif record["subfolder"] not in KNOWN_SUBFOLDERS:
            problems.append(f"invalid subfolder: {record['subfolder']!r}")

        is_self_psych = record["subfolder"] == "Self & Psychology"
        if is_self_psych and not record["sub_label"]:
            problems.append("subfolder=Self & Psychology but sub_label missing")
        if not is_self_psych and record["sub_label"]:
            problems.append(f"sub_label present ({record['sub_label']!r}) but subfolder is not Self & Psychology")
        if record["misfile_flag"] and not is_genuine_misfile(record["misfile_flag"]):
            problems.append(f"misfile_flag contains self-negating language (informational, not fatal): {record['misfile_flag']!r}")
    else:  # call B
        if not record["sub_label"]:
            problems.append("missing sub_label")
        if record["subfolder"]:
            problems.append(f"unexpected subfolder field in Call B response: {record['subfolder']!r}")

    if record["sub_label"] and record["sub_label"] not in SUB_LABEL_SEED_VOCAB:
        problems.append(f"NEW sub_label not in seed vocab (informational, not fatal): {record['sub_label']!r}")

    if not record["rationale"]:
        problems.append("missing rationale")


def parse_response_text(text, uid, call):
    markers = MARKER_RE.findall(text)
    if len(markers) > 1:
        return None, [f"multi-marker response ({len(markers)} markers) -- rejected outright"]

    if len(markers) == 0:
        # Matches the tagging pass's own observed leniency requirement: the
        # model sometimes drops the ===UID:=== header or echoes the user
        # turn's own labels. Since each call scores exactly one known unit,
        # a missing header carries no ambiguity.
        body = re.sub(r"^(UID|TITLE|SUMMARY|DETAILED DESCRIPTION):.*\n", "", text, flags=re.MULTILINE)
    else:
        body = text.split("===UID:" + markers[0] + "===", 1)[1]

    field_restated = {}
    for field in SINGLE_LINE_FIELDS | MULTILINE_FIELDS:
        count = len(re.findall(rf"^{field}:", body, re.MULTILINE))
        if count > 1:
            field_restated[field] = count
    if field_restated:
        return None, [f"field(s) restated -- self-correcting response, rejected: {field_restated}"]

    record, problems = parse_block(body)
    validate_record(call, record, problems)
    # informational-only problems (new-vocab note) shouldn't block a real flag count downstream --
    # separated at aggregation time by prefix, kept together here for a single human read.
    record["uid"] = uid
    return record, problems


SPEC = PassSpec(
    name="full",
    data_dir=paths.EXCAVATION_TOOLS / "facebook_essays_subfolder",
    parsed_file="full_parsed.jsonl",
    poll_interval=20,
)
REPORT_FILE = "full_report.json"

INFORMATIONAL_MARKERS = ("NEW sub_label not in seed vocab", "self-negating language")


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None,
          report_out=REPORT_FILE):
    """Poll, parse every response, print the report, and write the JSONL rows (spec.parsed_path) and
    the report JSON (a file name in the pass's data dir, or a full path)."""
    report_path = spec.data_dir / report_out

    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("records", [])
        acc.setdefault("errors", [])
        acc.setdefault("in_tok", 0)
        acc.setdefault("out_tok", 0)
        m_entry = manifest[custom_id]
        uid, call = m_entry["uid"], m_entry["call"]
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "uid": uid, "call": call, "type": result_type})
            return
        text = runner.message_text(message)
        usage = message.usage
        acc["in_tok"] += usage.input_tokens
        acc["out_tok"] += usage.output_tokens
        record, problems = parse_response_text(text, uid, call)
        acc["records"].append({
            "uid": uid, "call": call, "custom_id": custom_id, **m_entry,
            "record": record, "problems": problems,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "raw_text": text,
        })

    def finish(acc, manifest, state, out):
        records = acc.get("records", [])
        errors = acc.get("errors", [])
        total_input_tokens, total_output_tokens = acc.get("in_tok", 0), acc.get("out_tok", 0)
        requested = {m["uid"]: m["call"] for m in manifest.values()}
        got_uids = {r["uid"] for r in records} | {e["uid"] for e in errors}
        missing = set(requested) - got_uids

        def real_problems(r):
            return [p for p in r["problems"] if not any(m in p for m in INFORMATIONAL_MARKERS)]

        clean = [r for r in records if not real_problems(r)]
        flagged = [r for r in records if real_problems(r)]
        new_vocab = [r for r in records if r["record"] and any("NEW sub_label" in p for p in r["problems"])]
        call_a = [r for r in records if r["call"] == "A"]
        call_b = [r for r in records if r["call"] == "B"]
        a_self_psych = [r for r in call_a if r["record"] and r["record"].get("subfolder") == "Self & Psychology"]
        a_misfile_flags = [r for r in call_a if r["record"] and is_genuine_misfile(r["record"].get("misfile_flag"))]
        misfile_flags = [r for r in call_b if r["record"] and is_genuine_misfile(r["record"].get("misfile_flag"))]

        n = len(records)
        out("")
        out("=== Test wave results ===")
        out(f"Requested: {len(requested)}  Succeeded: {n}  API errors: {len(errors)}  Missing: {len(missing)}")
        out(f"Call A: {len(call_a)}  Call B: {len(call_b)}")
        out(f"Clean (no real problems): {len(clean)}  Flagged: {len(flagged)}")
        out(f"Call A units landing in Self & Psychology: {len(a_self_psych)} of {len(call_a)}")
        out(f"Proposed sub_labels NOT in the 10-term seed vocab: {len(new_vocab)}")
        out(f"Call A misfile_flags raised (genuine, negation-filtered): {len(a_misfile_flags)}")
        out(f"Call B misfile_flags raised (genuine, negation-filtered): {len(misfile_flags)}")
        if n:
            out(f"Avg input tokens/unit: {total_input_tokens/n:.0f}  Avg output tokens/unit: {total_output_tokens/n:.0f}")
            out(f"Total input tokens: {total_input_tokens}  Total output tokens: {total_output_tokens}")
        if missing:
            out(f"MISSING uids: {sorted(missing)}")
        if flagged:
            out("\n=== Flagged units (real problems) ===")
            for r in flagged:
                out(f"  [{r['call']}] {r['uid']} -> {real_problems(r)}")
        if new_vocab:
            out("\n=== New sub_label proposals (not in seed vocab) ===")
            for r in new_vocab:
                out(f"  [{r['call']}] {r['uid']} -> {r['record']['sub_label']!r}  (rationale: {r['record']['rationale']})")
        if a_misfile_flags:
            out("\n=== Call A misfile_flags (advisory -- corrects the subfolder pick) ===")
            for r in a_misfile_flags:
                out(f"  {r['uid']} (picked {r['record']['subfolder']!r}) -> {r['record']['misfile_flag']}")
        if misfile_flags:
            out("\n=== Call B misfile_flags (advisory) ===")
            for r in misfile_flags:
                out(f"  {r['uid']} [{r.get('filename')}] -> {r['record']['misfile_flag']}")

        report = {
            "requested": len(requested), "succeeded": n, "errors": len(errors), "missing": sorted(missing),
            "call_a": len(call_a), "call_b": len(call_b),
            "clean": len(clean), "flagged": len(flagged),
            "call_a_self_psychology": len(a_self_psych), "new_sub_labels": len(new_vocab),
            "call_a_misfile_flags": len(a_misfile_flags), "call_b_misfile_flags": len(misfile_flags),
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


def retry(spec=SPEC, custom_ids=None, client=None, out=print):
    """Re-send units that got no response (API errors) or whose parse has real problems, one at a time,
    and merge recoveries into the JSONL in place. SPENDS API CREDITS. (`custom_ids` is accepted for CLI
    symmetry; the target set is read from the file and manifest.)"""
    requests = {r["custom_id"]: r for r in json.loads(spec.requests_path.read_text(encoding="utf-8"))}
    manifest = json.loads(spec.manifest_path.read_text(encoding="utf-8"))
    parsed_path = spec.parsed_path
    rows = [json.loads(l) for l in parsed_path.open(encoding="utf-8")] if parsed_path.exists() else []
    by_uid = {r["uid"]: r for r in rows}

    got_uids = set(by_uid)
    requested = {m["uid"]: (cid, m) for cid, m in manifest.items()}
    missing = [(cid, m) for uid, (cid, m) in requested.items() if uid not in got_uids]

    def real_problems(r):
        return [p for p in r["problems"] if "NEW sub_label not in seed vocab" not in p and "self-negating language" not in p]

    malformed = [r for r in rows if real_problems(r)]

    targets = missing + [(r["custom_id"], manifest[r["custom_id"]]) for r in malformed]
    out(f"Retrying {len(missing)} missing (API errors) + {len(malformed)} malformed-parse = {len(targets)} total")

    client = runner._client(client)
    still_failed = []
    for custom_id, m_entry in targets:
        uid, call = m_entry["uid"], m_entry["call"]
        params = dict(requests[custom_id]["params"])

        response = client.messages.create(**params)
        text = runner.message_text(response)
        record, problems = parse_response_text(text, uid, call)

        ok = bool(record and (record.get("subfolder") if call == "A" else record.get("sub_label")))
        out(f"  {uid[:8]} [{call}] stop_reason={response.stop_reason} output_tokens={response.usage.output_tokens} "
            f"-> {'RECOVERED' if ok else 'still failed'}")

        if ok:
            by_uid[uid] = {
                "uid": uid, "call": call, "custom_id": custom_id, **m_entry,
                "record": record, "problems": problems,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                "raw_text": text, "retried": True,
            }
        else:
            still_failed.append(uid)

    with parsed_path.open("w", encoding="utf-8") as f:
        for uid in by_uid:
            f.write(json.dumps(by_uid[uid], ensure_ascii=False) + "\n")

    out(f"\nRecovered: {len(targets) - len(still_failed)} of {len(targets)}")
    if still_failed:
        out(f"Still failed after retry: {still_failed}")
    out(f"Wrote {parsed_path}")

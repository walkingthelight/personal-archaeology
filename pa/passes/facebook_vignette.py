"""Facebook Vignette Subcategory Classification: one call per fiction vignette proposes an open-vocabulary
`proposed_label` (and a rationale) for the vignette's kind; labels are clustered afterwards and a
cluster only becomes a real subfolder at 5+ independently-proposing units (Carlos's threshold for this
pass). One unit per call; answer is `===UID:…===` then `proposed_label:` / `rationale:` lines.

The default files are the FULL run (`vignette_full_*`). Request-building (the prompt) stays in
py scripts/facebook_vignette_build_requests.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json
import re

from pa import paths
from pa.batch import runner
from pa.batch.spec import PassSpec

MARKER_RE = re.compile(r"===UID:([0-9a-fA-F-]+)===")
FIELD_LINE_RE = re.compile(r"^(proposed_label|rationale):\s*(.*)$")


def normalize_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_block(block_text):
    lines = block_text.split("\n")
    record = {"proposed_label": None, "rationale": None}
    problems = []
    current_field = None
    buffer = []
    first_content_line_seen = False

    def flush():
        if current_field == "rationale":
            record["rationale"] = normalize_ws(" ".join(buffer))

    for line in lines:
        m = FIELD_LINE_RE.match(line)
        # Lenient fallback (confirmed real in the prototype, 1/25): the model
        # occasionally drops the "proposed_label:" prefix on an otherwise
        # well-formed response, writing the bare label as the block's first
        # line before a correctly-prefixed "rationale:" line. Treat exactly
        # that one shape as the label rather than flagging a recoverable
        # response as missing data.
        if not m and not first_content_line_seen and line.strip() and record["proposed_label"] is None:
            first_content_line_seen = True
            record["proposed_label"] = line.strip()
            continue
        if line.strip():
            first_content_line_seen = True
        if m:
            flush()
            field, value = m.group(1), m.group(2)
            if field == "proposed_label":
                record["proposed_label"] = value.strip()
                current_field = None
            else:
                current_field = "rationale"
                buffer = [value]
            continue
        if current_field:
            buffer.append(line)
        elif line.strip():
            problems.append(f"unrecognized line: {line.strip()[:80]!r}")
    flush()
    return record, problems


def parse_response_text(text, uid):
    markers = MARKER_RE.findall(text)
    if len(markers) > 1:
        return None, [f"multi-marker response ({len(markers)} markers) -- rejected outright"]

    if len(markers) == 0:
        body = re.sub(r"^(UID|TITLE|SUMMARY|DETAILED DESCRIPTION):.*\n", "", text, flags=re.MULTILINE)
    else:
        body = text.split("===UID:" + markers[0] + "===", 1)[1]

    for field in ("proposed_label", "rationale"):
        count = len(re.findall(rf"^{field}:", body, re.MULTILINE))
        if count > 1:
            return None, [f"{field} restated {count} times -- self-correcting response, rejected"]

    record, problems = parse_block(body)
    if not record["proposed_label"]:
        problems.append("missing proposed_label")
    if not record["rationale"]:
        problems.append("missing rationale")
    record["uid"] = uid
    return record, problems


SPEC = PassSpec(
    name="vignette_full",
    data_dir=paths.EXCAVATION_TOOLS / "facebook_vignette_subcategory",
    parsed_file="vignette_full_parsed.jsonl",
    poll_interval=20,
)
REPORT_FILE = "vignette_full_report.json"


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None,
          report_out=REPORT_FILE):
    """Poll, parse every response, print the report, and write the JSONL rows and the report JSON."""
    report_path = spec.data_dir / report_out

    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("records", [])
        acc.setdefault("errors", [])
        acc.setdefault("in_tok", 0)
        acc.setdefault("out_tok", 0)
        m_entry = manifest[custom_id]
        uid, corpus = m_entry["uid"], m_entry["corpus"]
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "uid": uid, "corpus": corpus, "type": result_type})
            return
        text = runner.message_text(message)
        usage = message.usage
        acc["in_tok"] += usage.input_tokens
        acc["out_tok"] += usage.output_tokens
        record, problems = parse_response_text(text, uid)
        acc["records"].append({
            "uid": uid, "corpus": corpus, "custom_id": custom_id,
            "record": record, "problems": problems,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "raw_text": text,
        })

    def finish(acc, manifest, state, out):
        records = acc.get("records", [])
        errors = acc.get("errors", [])
        total_input_tokens, total_output_tokens = acc.get("in_tok", 0), acc.get("out_tok", 0)
        requested = {m["uid"] for m in manifest.values()}
        got_uids = {r["uid"] for r in records} | {e["uid"] for e in errors}
        missing = requested - got_uids

        clean = [r for r in records if not r["problems"]]
        flagged = [r for r in records if r["problems"]]

        n = len(records)
        out("")
        out("=== Vignette results ===")
        out(f"Requested: {len(requested)}  Succeeded: {n}  API errors: {len(errors)}  Missing: {len(missing)}")
        out(f"Clean: {len(clean)}  Flagged: {len(flagged)}")
        if n:
            out(f"Avg input tokens/unit: {total_input_tokens/n:.0f}  Avg output tokens/unit: {total_output_tokens/n:.0f}")
            out(f"Total input tokens: {total_input_tokens}  Total output tokens: {total_output_tokens}")
        if missing:
            out(f"MISSING uids: {sorted(missing)}")
        if flagged:
            out("\n=== Flagged units ===")
            for r in flagged:
                out(f"  {r['uid']} [{r['corpus']}] -> {r['problems']}")
        out("\n=== Proposed labels ===")
        for r in records:
            if r["record"] and r["record"].get("proposed_label"):
                out(f"  [{r['corpus']}] {r['record']['proposed_label']!r} -- {r['record']['rationale']}")

        report = {
            "requested": len(requested), "succeeded": n, "errors": len(errors), "missing": sorted(missing),
            "clean": len(clean), "flagged": len(flagged),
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

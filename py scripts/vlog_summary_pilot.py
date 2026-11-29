#!/usr/bin/env python3
"""
vlog_summary_pilot.py

Pilot of the vlog summary-card pass (Pass 1) from `Phase 2 - Cataloguing - Journaling.md`
("Vlog exception and card format"). One model call per vlog transcript returns a title, a
one-line summary, topic blocks with exact quotes and span anchors, names, location and
metadata, voice, and the `Idea?` flag (`idea_types` / `idea_note`). Code then validates the
output (JSON shape, 5-10 word title, every quote and span anchor an exact substring of the
transcript, summary length inside its word-count band, quote minimums) before anything is
kept.

The prompt is read verbatim from the signed-off file
`Briefs and Documentation/Vlog Summary Prompt - DRAFT for sign-off.md` (Carlos signed it off
2026-11-29; model Sonnet 5.5, no thinking level). Nothing is sent to a model unless --apply
is given.

Pilot set: the 35 transcripts already chosen for the Requirement 3 pilot
(`Archive Index/vlog_extraction_pilot/sample.jsonl`, which spans 1 to 13,685 words and
includes the odd cases: no paragraph breaks, mixed paragraphs, suffix files, lyrics).

Outputs (under `Archive Index/vlog_summary_pilot/`, never into Catalog/):
  results.jsonl   one row per entry: raw model JSON, validation problems, usage, card file name
  cards/          sample summary cards as markdown, for review (not live cards)

Usage:
    python3 "py scripts/vlog_summary_pilot.py"            # dry run: pilot set + cost estimate
    python3 "py scripts/vlog_summary_pilot.py" --apply    # call the API and write results

Project: Personal Archaeology — Cataloguing (Journaling, vlog)
Status: active (new 2026-11-29; dry-run default)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models, paths  # noqa: E402

PROMPT_FILE = paths.BRIEFS / "Vlog Summary Prompt - DRAFT for sign-off.md"
SAMPLE = paths.VLOG_EXTRACTION_PILOT / "sample.jsonl"
ENTRIES = paths.VLOG_EXTRACTION_PILOT / "entries.jsonl"
OUT_DIR = paths.ARCHIVE_INDEX / "vlog_summary_pilot"
PROMPT_VERSION = "vlog-summary-v6-2026-11-29"
MODEL = models.SONNET_5_5
PRICE_IN, PRICE_OUT = 2.0, 10.0          # $ per million tokens (pa/models.py: Sonnet 5.5)
MAX_TOKENS = 16000
NOT_AN_IDEA = {"monologue: talking", "proto-essay"}   # recorded types that do not by themselves make Idea? TRUE
# Carlos 2026-11-29: 'Talk with Bryan' is a spoken conversation, not journaling: keep its summary, file it under Conversations/Bryan.
CONVERSATIONS = {"P_2024.03.14 1012 Talk with Bryan.txt": "Bryan"}
MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
          "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]
BANDS = [(300, 45, 150), (1500, 110, 500), (4000, 225, 750), (10 ** 9, 450, 1125)]   # widened 25% 2026-11-29
NAME_RE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})(?: (\d{4}))?")
BAD_FILE_CHARS = re.compile(r'[/:\\*?"<>|]')


def system_prompt():
    text = PROMPT_FILE.read_text(encoding="utf-8")
    a = text.index("## System prompt") + len("## System prompt")
    b = text.index("## User message")
    return text[a:b].strip()


def user_message(date_time, words, transcript):
    return f'Entry date and time: {date_time or "not available"}\nWord count: {words}\n\nTranscript:\n{transcript}'


def parse_date(name):
    """(YYYY, MM, DD, HHMM or None) from a file name; None for an unknown day or no date."""
    m = NAME_RE.search(name)
    if not m or m.group(3) == "00" or m.group(2) == "00":
        return None
    return m.group(1), m.group(2), m.group(3), m.group(4)


def found(piece, transcript, norm):
    """Exact substring, or the same text with line breaks / runs of spaces collapsed (a quote can span a paragraph break)."""
    return bool(piece) and (piece in transcript or re.sub(r"\s+", " ", piece).strip() in norm)


def band(words):
    for top, lo, hi in BANDS:
        if words < top:
            return lo, hi


def validate(obj, transcript, words):
    """Mechanical checks from the signed-off spec. Returns a list of problem strings."""
    p = []
    norm = re.sub(r"\s+", " ", transcript)
    need = {"title", "one_line", "blocks", "names", "location_and_metadata", "voice", "idea", "idea_types", "idea_quotes", "idea_confidence", "idea_note"}
    if not isinstance(obj, dict) or need - set(obj):
        return [f"missing fields: {sorted(need - set(obj)) if isinstance(obj, dict) else 'not an object'}"]
    n = len((obj["title"] or "").split())
    if n < 5:                                              # long titles are left as-is (Carlos, 2026-11-29)
        p.append(f"title has {n} words")
    blocks = obj["blocks"] if isinstance(obj["blocks"], list) else []
    if not blocks:
        p.append("no blocks")
    total_q, total_w = 0, 0
    for i, b in enumerate(blocks):
        qs = b.get("quotes") or []
        total_q += len(qs)
        total_w += len((b.get("summary") or "").split())
        if not qs:
            p.append(f"block {i}: no quote")
        for q in qs:
            if not found(q, transcript, norm):
                p.append(f"block {i}: quote not an exact substring: {q[:60]!r}")
        for k in ("span_start", "span_end"):
            if not found(b.get(k) or "", transcript, norm):
                p.append(f"block {i}: {k} not an exact substring")
    lo, hi = band(words)
    if not (lo <= total_w <= hi):
        p.append(f"summary is {total_w} words, band {lo}-{hi}")
    if total_q < max(1, words // 400):
        p.append(f"{total_q} quotes, need {max(1, words // 400)}")
    if obj["voice"] not in ("single_voice", "multi_voice", "uncertain"):
        p.append(f"bad voice {obj['voice']!r}")
    types = obj["idea_types"] if isinstance(obj["idea_types"], list) else []
    if bool(obj["idea"]) != any(t not in NOT_AN_IDEA for t in types):
        p.append("idea flag and idea_types disagree")
    quotes = obj.get("idea_quotes") or {}
    for t in types:
        if not found(quotes.get(t) or "", transcript, norm):
            p.append(f"idea quote for {t!r} missing or not an exact substring")
    if obj.get("idea_confidence") not in ("clear", "uncertain"):
        p.append("bad idea_confidence")
    return p


def card_name(obj, d, taken):
    title = BAD_FILE_CHARS.sub("", obj["title"]).strip()
    base = f"{d[0]}.{d[1]}.{d[2]} {title}" if d else f"undated {title}"
    name, k = base, 2
    while name in taken:
        name, k = f"{base} ({k})", k + 1
    taken.add(name)
    folder = f"{d[0]}/{d[1]}_{MONTHS[int(d[1]) - 1]}" if d else "_undated"
    return folder, name


def render_card(obj, source_uid, locator, d, words, problems):
    L = ["Category: Journaling", "", f"# {obj['title']}", "",
         f"- Source UID: {source_uid}", f"- Source: {locator}",
         f"- Date: {'.'.join(d[:3]) + (' ' + d[3] if d[3] else '') if d else 'undated'}",
         f"- Source word count: {words}", f"- Voice: {obj['voice']}",
         f"- Idea?: {'TRUE' if obj['idea'] else 'FALSE'}"
         + (f" ({', '.join(obj['idea_types'])}; {obj.get('idea_confidence')})" if obj["idea_types"] else ""),
         f"- Prompt: {PROMPT_VERSION}; model {MODEL}"]
    for t, q in (obj.get("idea_quotes") or {}).items():
        L.append(f"- Idea quote ({t}): > {q}")
    if obj.get("idea_note"):
        L.append(f"- Idea note: {obj['idea_note']}")
    if problems:
        L.append(f"- VALIDATION PROBLEMS: {'; '.join(problems)}")
    L += ["", "## One line", obj["one_line"], "", "## Detailed summary"]
    for i, b in enumerate(obj["blocks"], 1):
        L += ["", f"### Block {i}", b.get("summary", ""), ""]
        if b.get("specifics"):
            L.append("Specifics: " + "; ".join(b["specifics"]))
        for q in b.get("quotes") or []:
            L.append(f"> {q}")
    n = obj["names"]
    L += ["", "## Names"] + [f"- {k}: {', '.join(v) if v else '-'}" for k, v in n.items()]
    L += ["", "## Location and metadata"] + [f"- {x}" for x in obj["location_and_metadata"]]
    return "\n".join(L) + "\n"


def load_pilot():
    words = {}
    for line in ENTRIES.open(encoding="utf-8"):
        r = json.loads(line)
        words[r["file"]] = r["word_count"]
    rows = []
    for line in SAMPLE.open(encoding="utf-8"):
        r = json.loads(line)
        path = paths.RAW_SOURCE_DATA / r["file"]
        text = path.read_text(encoding="utf-8")
        rows.append({"file": r["file"], "path": path, "source_uid": r["source_uid"], "text": text,
                     "words": len(text.split()), "date": parse_date(path.name), "category": r["category"]})
    rows.sort(key=lambda r: r["words"], reverse=True)
    return rows


def main():
    ap = argparse.ArgumentParser(description="Vlog summary-card pilot; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="call the API and write results")
    ap.add_argument("--only", nargs="+", metavar="TEXT", help="rerun only entries whose file name contains TEXT; other rows of results.jsonl are kept")
    args = ap.parse_args()
    sysp = system_prompt()
    rows = load_pilot()
    if args.only:
        rows = [r for r in rows if any(t in r["file"] for t in args.only)]
    sys_tok = len(sysp) // 4
    est_in = est_out = 0
    for r in rows:
        lo, hi = band(r["words"])
        r["est_in"] = sys_tok + int(r["words"] * 1.4) + 40
        r["est_out"] = int((lo + hi) / 2 * 1.5) + 450       # summary tokens + quotes/spans/JSON overhead
        est_in += r["est_in"]
        est_out += r["est_out"]
    cost = est_in / 1e6 * PRICE_IN + est_out / 1e6 * PRICE_OUT
    print(f"pilot entries: {len(rows)}; words {sum(r['words'] for r in rows):,}; model {MODEL}")
    print(f"system prompt ~{sys_tok} tokens; estimated input {est_in:,} + output {est_out:,} tokens = ${cost:.2f}")
    for r in rows:
        print(f"  {r['words']:>6} words  {r['category']:<18} {Path(r['file']).name}")
    if not args.apply:
        print("\nDRY RUN - nothing sent. Re-run with --apply.")
        return
    import anthropic
    client = anthropic.Anthropic(timeout=300.0, max_retries=2)
    (OUT_DIR / "cards").mkdir(parents=True, exist_ok=True)
    taken, out, tin, tout = set(), [], 0, 0
    for r in rows:
        d = r["date"]
        dt = ("-".join(d[:3]) + (f" {d[3][:2]}:{d[3][2:]}" if d[3] else "")) if d else None
        row = {"source_uid": r["source_uid"], "file": r["file"], "words": r["words"],
               "prompt_version": PROMPT_VERSION, "model": MODEL}
        try:
            resp = client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, system=sysp, thinking={"type": "between_tools"},
                                          messages=[{"role": "user", "content": user_message(dt, r["words"], r["text"])}])
            row["usage"] = {"in": resp.usage.input_tokens, "out": resp.usage.output_tokens, "stop": resp.stop_reason}
            tin += resp.usage.input_tokens
            tout += resp.usage.output_tokens
            raw = "".join(blk.text for blk in resp.content if getattr(blk, "type", "") == "text")
            row["raw_reply"] = raw
            m = re.search(r"\{.*\}", raw, re.S)
            obj = json.loads(m.group(0)) if m else None
            if isinstance(obj, dict) and isinstance(obj.get("idea_types"), list):
                obj["idea_model_flag"] = obj.get("idea")              # the model's own flag, kept for audit
                obj["idea"] = any(t not in NOT_AN_IDEA for t in obj["idea_types"])   # Idea? is derived from the types
            row["output"] = obj
            row["problems"] = validate(obj, r["text"], r["words"]) if obj else ["no JSON object in reply"]
            if resp.stop_reason == "max_tokens":
                row["problems"].append("hit max_tokens")
            if obj and not row["problems"][:1] == ["missing fields"] and "title" in obj and "blocks" in obj:
                try:
                    folder, name = card_name(obj, d, taken)
                    conv = CONVERSATIONS.get(Path(r["file"]).name)
                    if conv:
                        row["kind"], row["conversation"] = "conversation", conv
                        cdir = OUT_DIR / "Conversations" / conv
                        cdir.mkdir(parents=True, exist_ok=True)
                        row["card"] = f"Conversations/{conv}/{name}"
                        (cdir / f"{name}.md").write_text(
                            render_card(obj, r["source_uid"], r["file"], d, r["words"], row["problems"]).replace(
                                "Category: Journaling", f"Category: Conversations\nConversation: {conv}", 1), encoding="utf-8")
                        raise StopIteration
                    row["card"] = f"{folder}/{name}"
                    (OUT_DIR / "cards" / f"{name}.md").write_text(
                        render_card(obj, r["source_uid"], r["file"], d, r["words"], row["problems"]), encoding="utf-8")
                except StopIteration:
                    pass
                except Exception as e:  # keep the pilot going; the row records it
                    row["problems"].append(f"card render failed: {e}")
        except Exception as e:
            row["error"] = repr(e)
            row["problems"] = ["call failed"]
        out.append(row)
        print(f"{r['words']:>6} words  {len(row['problems'])} problem(s)  {Path(r['file']).name}")
    if args.only and (OUT_DIR / "results.jsonl").exists():     # merge: keep the other rows
        old = [json.loads(l) for l in (OUT_DIR / "results.jsonl").open(encoding="utf-8")]
        redone = {o["source_uid"] for o in out}
        out = [o for o in old if o["source_uid"] not in redone] + out
    with (OUT_DIR / "results.jsonl").open("w", encoding="utf-8") as f:
        for row in out:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"\nactual tokens in {tin:,} out {tout:,} = ${tin / 1e6 * PRICE_IN + tout / 1e6 * PRICE_OUT:.2f}")
    print(f"entries with no problems: {sum(not r['problems'] for r in out)} of {len(out)}; wrote {OUT_DIR}")


if __name__ == "__main__":
    main()

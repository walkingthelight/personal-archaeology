#!/usr/bin/env python3
"""Handle correction, plan (Resonance close-out brief, Step 1). REPORT ONLY: reads the batch results, parses and mechanically verifies every proposed edit,
and writes the plan and the review files for Desktop. NOTHING IS APPLIED and no card is changed.

Reads (Archive Index/): handle_correction_batch_state_2026-10.json, handle_correction_manifest_2026-10.json, the cards. Fetches the batch results once and keeps
the raw file handle_correction_raw_results_2026-10.jsonl (a re-run reads that file instead of calling the API).

Writes (Archive Index/): handle_correction_plan_2026-10.md (+ _partN, at most 240 KB each) and handle_correction_plan_2026-10.json (+ _partN),
handle_correction_review_2026-10_partNN.md: for Desktop's read, in full: EVERY Open Question edit, EVERY Summary edit, EVERY card in needs_desktop_review,
and a reproducible random 25% of the remaining edits (seed recorded).

Usage:
    python3 handle_correction_plan.py [--force]

Project: Personal Archaeology — resonance close-out
Status: active (report only)
Needs: ANTHROPIC_API_KEY (only to fetch the results the first time)
"""
import argparse
import collections
import hashlib
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402
from pa.passes import handle_correction as hc  # noqa: E402

AI = paths.ARCHIVE_INDEX
RAW = AI / "handle_correction_raw_results_2026-10.jsonl"
SEED = 20261014
CHUNK = 240_000
IN_PER_M, OUT_PER_M = 2.00, 10.00


def fetch_raw():
    import anthropic
    bid = json.loads((AI / "handle_correction_batch_state_2026-10.json").read_text(encoding="utf-8"))["batch_id"]
    c = anthropic.Anthropic()
    b = c.messages.batches.retrieve(bid)
    if b.processing_status != "ended":
        raise SystemExit(f"batch {bid} is {b.processing_status}, not ended")
    with RAW.open("w", encoding="utf-8") as f:
        for r in c.messages.batches.results(bid):
            f.write(r.model_dump_json() + "\n")


def classify(card_text, response_text, max_edits=hc.MAX_EDITS):
    """-> (status, parsed, failures). status: no-change | change | needs_desktop_review."""
    parsed = hc.parse_response(response_text, max_edits=max_edits)
    fails = hc.verify(card_text, parsed)
    if fails:
        return "needs_desktop_review", parsed, fails
    return parsed["result"], parsed, []


def draw_random(items, fraction=0.25, seed=SEED):
    """A reproducible random fraction of `items` (sorted first so the draw does not depend on input order)."""
    items = sorted(items)
    return sorted(random.Random(seed).sample(items, round(len(items) * fraction)))


def write_chunked(stem, ext, blocks, header=""):
    names, cur, size, n = [], [header], len(header.encode()), 1
    for b in blocks + [None]:
        if b is None or (size + len(b.encode()) > CHUNK and len(cur) > 1):
            name = f"{stem}_part{n:02d}.{ext}"
            (AI / name).write_text("".join(cur), encoding="utf-8")
            names.append(name)
            cur, size, n = [header], len(header.encode()), n + 1
        if b:
            cur.append(b)
            size += len(b.encode())
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--raise-cap", action="append", default=[], metavar="TITLE=N",
                    help="allow N edits (instead of 6) for the card with this title, e.g. 'Every Cut Is a Lie=8' (Desktop's gate decision)")
    args = ap.parse_args()
    caps = {t.rsplit("=", 1)[0]: int(t.rsplit("=", 1)[1]) for t in args.raise_cap}
    plan_md = AI / "handle_correction_plan_2026-10.md"
    if plan_md.exists() and not args.force:
        print("plan exists; use --force")
        return 1
    if not RAW.exists():
        fetch_raw()
    man = json.loads((AI / "handle_correction_manifest_2026-10.json").read_text(encoding="utf-8"))
    raw = {}
    for l in RAW.open(encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            raw[r["custom_id"]] = r["result"]
    records, usage_in, usage_out, stops = {}, [], [], collections.Counter()
    for cid, m in man.items():
        res = raw.get(cid)
        card_text = (paths.CATALOG / m["path"]).read_text(encoding="utf-8")
        if res is None or res["type"] != "succeeded":
            records[cid] = {"path": m["path"], "status": "needs_desktop_review", "failures": [f"no usable result: {res and res['type']}"], "edits": [], "response": ""}
            continue
        msg = res["message"]
        text = "".join(b.get("text", "") for b in msg["content"] if b["type"] == "text")
        usage_in.append(msg["usage"]["input_tokens"])
        usage_out.append(msg["usage"]["output_tokens"])
        stops[msg["stop_reason"]] += 1
        title_ = Path(m["path"]).stem
        status, parsed, fails = classify(card_text, text, max_edits=next((n for t, n in caps.items() if title_.startswith(t) or t in title_), hc.MAX_EDITS))
        if msg["stop_reason"] != "end_turn":
            status, fails = "needs_desktop_review", fails + [f"stop_reason {msg['stop_reason']}"]
        if hashlib.sha256(card_text.encode("utf-8")).hexdigest() != m["card_sha256"]:
            status, fails = "needs_desktop_review", fails + ["card text changed since the request"]
        records[cid] = {"path": m["path"], "card_uid": m["card_uid"], "status": status, "failures": fails, "edits": parsed["edits"], "response": text}
    cnt = collections.Counter(r["status"] for r in records.values())
    edits = [(cid, e) for cid, r in records.items() if r["status"] == "change" for e in r["edits"]]
    by_sec = collections.Counter("question" if e["section"].startswith("question_") else e["section"] for _c, e in edits)

    def eblock(cid, e):
        r = records[cid]
        return (f"### {r['path'].rsplit('/', 1)[-1][:-3]} | `{cid}` | edit {e['n']} ({e['section']})\n\n- **Original:** {e['original']}\n- **Corrected:** {e['corrected']}\n\n")

    def cblock(cid):
        r = records[cid]
        s = f"### NEEDS DESKTOP REVIEW: {r['path'].rsplit('/', 1)[-1][:-3]} | `{cid}`\n\n" + "".join(f"- Failure: {f}\n" for f in r["failures"])
        for e in r["edits"]:
            s += f"- edit {e['n']} ({e['section']}):\n  - Original: {e['original']}\n  - Corrected: {e['corrected']}\n"
        return s + f"- Model response:\n\n```\n{r['response'][:3000]}\n```\n\n"

    must = [(c, e) for c, e in edits if e["section"].startswith("question_") or e["section"] == "summary"]
    rest = [(c, e) for c, e in edits if not (e["section"].startswith("question_") or e["section"] == "summary")]
    key = lambda ce: f"{ce[0]}|{ce[1]['n']}"  # noqa: E731
    pick = set(draw_random([key(x) for x in rest]))
    sample = [x for x in rest if key(x) in pick]
    review_blocks = ([f"## Every Open Question edit ({sum(1 for _c, e in must if e['section'].startswith('question_'))})\n\n"] + [eblock(c, e) for c, e in must if e["section"].startswith("question_")]
                     + [f"## Every Summary edit ({sum(1 for _c, e in must if e['section'] == 'summary')})\n\n"] + [eblock(c, e) for c, e in must if e["section"] == "summary"]
                     + [f"## Every card in needs_desktop_review ({cnt['needs_desktop_review']})\n\n"] + [cblock(c) for c, r in records.items() if r["status"] == "needs_desktop_review"]
                     + [f"## Random 25% of the remaining (Detailed Description) edits: {len(sample)} of {len(rest)} (seed {SEED})\n\n"] + [eblock(c, e) for c, e in sample])
    rev_names = write_chunked("handle_correction_review_2026-10", "md", review_blocks, "# Handle correction: Desktop's review sample (close-out brief, Step 1)\n\nNothing is applied until Desktop says go.\n\n")
    plan_blocks = [f"- `{cid}` | {r['status']} | {r['path'].rsplit('/', 1)[-1][:-3]}" + (f" | {len(r['edits'])} edit(s)" if r["edits"] else "") + "\n" for cid, r in sorted(records.items(), key=lambda kv: kv[1]["path"])]
    cost = (sum(usage_in) / 1e6 * IN_PER_M + sum(usage_out) / 1e6 * OUT_PER_M) * 0.5
    head = (f"# Handle correction plan (close-out brief, Step 1): DRY RUN, nothing applied\n\nCards judged {len(records)}: no-change {cnt['no-change']}, change {cnt['change']}, "
            f"needs_desktop_review {cnt['needs_desktop_review']}. Edits total {len(edits)} (by section: {dict(by_sec)}). Cost ${cost:.2f}. Stop reasons {dict(stops)}. "
            f"Output tokens median {int(statistics.median(usage_out)) if usage_out else 0}, max {max(usage_out) if usage_out else 0}. Review sample seed {SEED}. "
            f"Full edits are in the JSON twin; the review files hold what Desktop must read.\n\n")
    card_names = write_chunked("handle_correction_plan_2026-10_cards", "md", plan_blocks, "# Handle correction plan: every card and its status\n\n")
    plan_md.write_text(head + "Per-card status: " + ", ".join(f"`{n}`" for n in card_names) + ".\nReview files for Desktop: " + ", ".join(f"`{n}`" for n in rev_names) + ".\n", encoding="utf-8")
    plan_names = [plan_md.name] + card_names
    json_names, cur, n_ = [], {}, 1
    for c in sorted(records):
        trial = json.dumps({**cur, c: records[c]}, ensure_ascii=False, indent=1)
        if cur and len(trial.encode("utf-8")) > CHUNK:
            name = f"handle_correction_plan_2026-10_part{n_:02d}.json"
            (AI / name).write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
            json_names.append(name)
            cur, n_ = {}, n_ + 1
        cur[c] = records[c]
    if cur:
        name = f"handle_correction_plan_2026-10_part{n_:02d}.json"
        (AI / name).write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
        json_names.append(name)
    print(head)
    for n in plan_names + rev_names + json_names:
        p = AI / n
        print(f"{n}: {p.stat().st_size:,} bytes" if p.exists() else f"{n}: renamed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

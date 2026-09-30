#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_full_run.py. Not maintained; may reference paths or services that no longer exist.
"""Full-library sheet music analysis via the Claude Batch API. ANALYSIS ONLY —
no files are renamed or modified.

Subcommands:
  prepare  — render pages, build request chunks + manifest (local only, no API)
  submit   — submit unsubmitted chunks as message batches
  status   — print processing status of all batches
  collect  — fetch results of ended batches, write report
  watch    — poll until all batches end, then collect
  report   — regenerate full_report.md / needs_review.md from full_results.json
             (no API calls; use after hand-editing full_results.json, or to
             pick up a reformatted report layout)
"""

import base64
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

from smi_pilot_inventory import (
    MODEL, OUTPUT_SCHEMA, RULES, TAG_VOCABULARY,
    extract_text, forscore_fields, page_count, render_pages, sanitize_filename,
)

LIBRARY = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/Sheet Music"
EXCLUDE_DIRS = {"_possible dupes"}
PROJECT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/sheet_music_inventory"
)
RUN_DIR = PROJECT_DIR / "full_run"
CHUNK_DIR = RUN_DIR / "chunks"
MANIFEST = RUN_DIR / "manifest.json"
STATE = RUN_DIR / "state.json"
OUT_JSON = RUN_DIR / "full_results.json"
OUT_REPORT = RUN_DIR / "full_report.md"
OUT_LOWCONF = RUN_DIR / "needs_review.md"

CHUNK_MAX_BYTES = 170 * 1024 * 1024  # stay under the 256MB batch limit
CHUNK_MAX_REQS = 500


def list_pdfs() -> list[Path]:
    pdfs = []
    for p in sorted(LIBRARY.rglob("*.pdf")):
        if p.name.startswith("."):
            continue
        if any(part in EXCLUDE_DIRS for part in p.relative_to(LIBRARY).parts):
            continue
        pdfs.append(p)
    return pdfs


def build_request(idx: int, pdf: Path) -> tuple[str, dict | None, str]:
    """Returns (custom_id, request_dict_or_None, note)."""
    cid = f"f{idx:05d}"
    try:
        pages = page_count(pdf)
        look_at = [1, 2] if pages >= 2 else [1]
        if pages >= 20:
            look_at.append(3)
        images = render_pages(pdf, look_at)
        text = extract_text(pdf)
        if not images and not text:
            return cid, None, "unreadable: no renderable pages or text"

        content = []
        for img in images:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.standard_b64encode(img).decode(),
                },
            })
        rel = pdf.relative_to(LIBRARY)
        context_lines = [
            f"Current filename: {pdf.name}",
            f"Folder path hint: {rel.parent if str(rel.parent) != '.' else '(library root)'}",
            f"Total pages in PDF: {pages}",
        ]
        if text:
            context_lines.append(f"Embedded text from pages 1-2:\n{text}")
        content.append({
            "type": "text",
            "text": (
                "Identify this piece of sheet music from the page images and context "
                "above, and fill in the metadata JSON.\n\n"
                "TAG VOCABULARY (closed list — use only these):\n"
                f"{TAG_VOCABULARY}\n\nRULES:\n{RULES}\n\nCONTEXT:\n"
                + "\n".join(context_lines)
            ),
        })
        params = {
            "model": MODEL,
            "max_tokens": 2000,
            "messages": [{"role": "user", "content": content}],
            "output_config": {"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        }
        return cid, {"custom_id": cid, "params": params}, "ok"
    except Exception as e:
        return cid, None, f"prepare error: {type(e).__name__}: {e}"


def cmd_prepare() -> None:
    RUN_DIR.mkdir(exist_ok=True)
    CHUNK_DIR.mkdir(exist_ok=True)
    pdfs = list_pdfs()
    print(f"{len(pdfs)} PDFs in scope", flush=True)
    manifest = {}
    chunk, chunk_bytes, chunk_no, n_ok = [], 0, 0, 0

    def flush():
        nonlocal chunk, chunk_bytes, chunk_no
        if not chunk:
            return
        out = CHUNK_DIR / f"chunk_{chunk_no:03d}.json"
        out.write_text(json.dumps(chunk))
        print(f"wrote {out.name}: {len(chunk)} requests, {chunk_bytes/1e6:.0f}MB", flush=True)
        chunk, chunk_bytes, chunk_no = [], 0, chunk_no + 1

    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, (cid, req, note) in enumerate(
            ex.map(build_request, range(len(pdfs)), pdfs)
        ):
            manifest[cid] = {"path": str(pdfs[i].relative_to(LIBRARY)), "status": note}
            if req is None:
                continue
            size = len(json.dumps(req))
            if chunk and (chunk_bytes + size > CHUNK_MAX_BYTES or len(chunk) >= CHUNK_MAX_REQS):
                flush()
            chunk.append(req)
            chunk_bytes += size
            n_ok += 1
            if (i + 1) % 100 == 0:
                print(f"  prepared {i+1}/{len(pdfs)}", flush=True)
    flush()
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    skipped = [m for m in manifest.values() if m["status"] != "ok"]
    print(f"Done: {n_ok} requests in {chunk_no} chunk(s); {len(skipped)} skipped", flush=True)
    for m in skipped[:20]:
        print(f"  SKIPPED {m['path']}: {m['status']}")


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def cmd_submit() -> None:
    client = anthropic.Anthropic()
    state = load_state()
    for chunk_file in sorted(CHUNK_DIR.glob("chunk_*.json")):
        if chunk_file.name in state:
            print(f"{chunk_file.name}: already submitted as {state[chunk_file.name]}")
            continue
        reqs = json.loads(chunk_file.read_text())
        batch = client.messages.batches.create(requests=reqs)
        state[chunk_file.name] = batch.id
        STATE.write_text(json.dumps(state, indent=1))
        print(f"{chunk_file.name}: submitted {len(reqs)} requests -> {batch.id}", flush=True)


def cmd_status() -> bool:
    client = anthropic.Anthropic()
    state = load_state()
    all_done = bool(state)
    for chunk_name, batch_id in state.items():
        b = client.messages.batches.retrieve(batch_id)
        c = b.request_counts
        print(f"{chunk_name} {batch_id}: {b.processing_status} "
              f"(ok={c.succeeded} err={c.errored} processing={c.processing})", flush=True)
        if b.processing_status != "ended":
            all_done = False
    return all_done


def cmd_collect() -> None:
    client = anthropic.Anthropic()
    state = load_state()
    manifest = json.loads(MANIFEST.read_text())
    results = {}
    total_in = total_out = 0
    for batch_id in state.values():
        b = client.messages.batches.retrieve(batch_id)
        if b.processing_status != "ended":
            print(f"{batch_id} not ended yet; skipping")
            continue
        for res in client.messages.batches.results(batch_id):
            cid = res.custom_id
            if res.result.type == "succeeded":
                msg = res.result.message
                if msg.stop_reason == "refusal":
                    results[cid] = {"error": "refused"}
                    continue
                try:
                    raw = next(bl.text for bl in msg.content if bl.type == "text")
                    r = json.loads(raw)
                    r["tags"] = list(dict.fromkeys(r.get("tags", [])))
                    r["_usage"] = {"in": msg.usage.input_tokens, "out": msg.usage.output_tokens}
                    total_in += msg.usage.input_tokens
                    total_out += msg.usage.output_tokens
                    results[cid] = r
                except Exception as e:
                    results[cid] = {"error": f"parse: {e}"}
            else:
                results[cid] = {"error": res.result.type}

    # proposed renames with per-folder collision handling
    by_folder: dict[str, dict[str, str]] = {}
    for cid in sorted(results):
        r = results[cid]
        if "error" in r:
            continue
        folder = str(Path(manifest[cid]["path"]).parent)
        taken = by_folder.setdefault(folder, {})
        name = sanitize_filename(r["title"])
        if name.lower() in taken:
            comp = r["composers"][0] if r.get("composers") else "Unknown"
            name = sanitize_filename(f"{r['title']} ({comp})")
            n = 2
            while name.lower() in taken:
                name = sanitize_filename(f"{r['title']} ({comp}) {n}")
                n += 1
        taken[name.lower()] = cid
        r["_proposed_name"] = name
        r["_forscore"] = forscore_fields(r)

    all_results = {cid: {**r, "_path": manifest[cid]["path"]} for cid, r in results.items()}
    OUT_JSON.write_text(json.dumps(all_results, indent=1, ensure_ascii=False))
    write_reports(all_results)


# Field labels used in full_report.md. These are the parse anchors for the
# apply step — don't rename them without updating the corresponding parser.
FIELD_LABELS = ["Rename to", "Title", "Author", "Subject", "Keywords", "Notes", "Confidence"]


def write_reports(results: dict) -> None:
    """Render full_report.md / needs_review.md from a {cid: result} dict.

    Each result must carry "_path" (library-relative source path — this is
    the lookup key back to the real file and must not be edited by hand),
    plus "_proposed_name", "_forscore", "confidence", "notes" for successes,
    or "error" for failures. Safe to re-run any time without hitting the API
    (see cmd_report), e.g. after hand-editing full_results.json.
    """
    total_in = sum(r.get("_usage", {}).get("in", 0) for r in results.values())
    total_out = sum(r.get("_usage", {}).get("out", 0) for r in results.values())

    report = ["# Full Library Analysis — DRY RUN (no files modified)\n",
              "# Edit the values below (not the '## path' headers or field labels) to "
              "correct entries before apply.\n"]
    lowconf = ["# Files needing review (confidence < 0.7 or errors)\n"]
    n_ok = n_err = n_low = 0
    for cid in sorted(results):
        r = results[cid]
        path = r["_path"]
        if "error" in r:
            n_err += 1
            lowconf.append(f"- **{path}** — ERROR: {r['error']}")
            continue
        n_ok += 1
        fs = r["_forscore"]
        report.append(f"\n## {path}")
        report.append(f"- Rename to: {r['_proposed_name']}")
        report.append(f"- Title: {fs['Title']}")
        report.append(f"- Author: {fs['Author'] or '—'}")
        report.append(f"- Subject: {fs['Subject']}")
        report.append(f"- Keywords: {fs['Keywords'] or '—'}")
        report.append(f"- Notes: {r.get('notes') or '—'}")
        report.append(f"- Confidence: {r['confidence']:.2f}")
        if r["confidence"] < 0.7:
            n_low += 1
            lowconf.append(f"- **{path}** ({r['confidence']:.2f}) -> `{r['_proposed_name']}` "
                           f"— {r.get('notes') or 'low confidence'}")
    cost = total_in / 1e6 * 2.5 + total_out / 1e6 * 12.5  # Opus 4.8 batch rates
    summary = (f"\n---\nAnalyzed OK: {n_ok} | errors: {n_err} | low-confidence: {n_low}\n"
               f"Tokens: {total_in:,} in / {total_out:,} out — approx batch cost ${cost:.2f}")
    report.append(summary)
    OUT_REPORT.write_text("\n".join(report))
    OUT_LOWCONF.write_text("\n".join(lowconf))
    print(summary)
    print(f"Report: {OUT_REPORT}\nReview list: {OUT_LOWCONF}\nRaw: {OUT_JSON}")


def cmd_report() -> None:
    """Regenerate full_report.md / needs_review.md from full_results.json. No API calls."""
    write_reports(json.loads(OUT_JSON.read_text()))


def cmd_watch() -> None:
    while True:
        if cmd_status():
            print("All batches ended; collecting...")
            cmd_collect()
            return
        time.sleep(300)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"prepare": cmd_prepare, "submit": cmd_submit, "status": cmd_status,
     "collect": cmd_collect, "watch": cmd_watch, "report": cmd_report}[cmd]()

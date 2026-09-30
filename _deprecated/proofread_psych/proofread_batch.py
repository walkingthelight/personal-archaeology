#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/proofread_batch.py. Not maintained; may reference paths or services that no longer exist.
"""
proofread_batch.py — Batch proofreader using Anthropic Batch API.

Improvements over v1/v2:
  - Anthropic Batch API (50% cost discount, async, up to 100K requests/call)
  - Claude Sonnet 4.6 (fast, capable, cost-effective for mechanical proofreading)
  - Structured JSON output (array of corrected sentences) eliminates fragile
    line-count verification
  - Reflow (4-sentence paragraphs) decoupled as a clean post-processing step
"""
import sys
sys.path.insert(0, "/Users/carlosdeleon/_Python Working Folder")

import json
import time
import argparse
from datetime import datetime
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from lib.fs import iter_files, read_text, write_text, mirrored_output_path
from lib.ai_client import ensure_anthropic_key, format_into_4_sentence_paragraphs
from lib.reporting import append_csv_log

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DEFAULT_INPUT_ROOT  = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_proofread/_rejected_v2")
DEFAULT_OUTPUT_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_proofread")
OUTPUT_PREFIX       = "1_"
REJECTED_DIRNAME    = "_rejected"
LOG_FILENAME        = "ProjectProofread_RunLog_v3.csv"

MODEL               = "claude-sonnet-4-6"
MAX_TOKENS          = 8192
POLL_INTERVAL_SEC   = 30

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """\
You are a constrained proofreading engine. Follow these rules exactly.

TASK: Each non-empty line is a single sentence. Proofread each sentence independently.

STRICT CONSTRAINTS:
- Do NOT add, delete, reorder, or merge lines.
- Fix only: spelling, punctuation, capitalization, spacing, minor grammar.
- Preserve the meaning and voice of every sentence exactly.

OUTPUT FORMAT:
Return a JSON array where each element is the corrected version of the corresponding
input sentence. The array must contain exactly as many elements as there are non-empty
lines in the input. Return only the JSON array — no headings, no explanations.\
"""

USER_TEMPLATE = """\
Proofread the following sentences. Return a JSON array with one corrected sentence per element.

{text}\
"""


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------

def find_unprocessed(input_root: Path, output_root: Path) -> list[Path]:
    """Return input .txt files that don't yet have a matching prefixed output."""
    already_done = {
        p.stem.removeprefix(OUTPUT_PREFIX)
        for p in iter_files(output_root, exts=["txt"])
        if p.stem.startswith(OUTPUT_PREFIX)
    }
    return sorted(
        p for p in iter_files(input_root, exts=["txt"])
        if p.stem not in already_done
    )


# ---------------------------------------------------------------------------
# Batch helpers
# ---------------------------------------------------------------------------

def build_request(path: Path, text: str) -> Request:
    return Request(
        custom_id=str(path),
        params=MessageCreateParamsNonStreaming(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": USER_TEMPLATE.format(text=text),
            }],
        ),
    )


# ---------------------------------------------------------------------------
# Result processing
# ---------------------------------------------------------------------------

def parse_sentences(response_text: str, expected: int) -> list[str] | None:
    """
    Parse the JSON array from the model response.
    Strips markdown code fences if present.
    Returns None on parse failure or element-count mismatch.
    """
    text = response_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        end = -1 if lines[-1].strip() == "```" else len(lines)
        text = "\n".join(lines[1:end])

    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        return None

    if not isinstance(result, list) or len(result) != expected:
        return None

    return [str(s) for s in result]


def reconstruct_text(original: str, corrected: list[str]) -> str:
    """
    Slot corrected sentences back into the original line structure,
    preserving blank lines exactly.
    """
    out, idx = [], 0
    for line in original.splitlines():
        if line.strip():
            out.append(corrected[idx] if idx < len(corrected) else line)
            idx += 1
        else:
            out.append("")
    return "\n".join(out)


def write_output(src: Path, input_root: Path, output_root: Path,
                 text: str, *, reflow: bool) -> Path:
    dst = mirrored_output_path(src, input_root, output_root, prefix=OUTPUT_PREFIX)
    final = format_into_4_sentence_paragraphs(text) if reflow else text
    write_text(dst, final)
    return dst


def write_rejected(src: Path, output_root: Path, original: str) -> Path:
    dst = output_root / REJECTED_DIRNAME / src.name
    write_text(dst, original)
    return dst


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Batch proofread journal transcriptions via Anthropic Batch API")
    parser.add_argument("--input",    type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--output",   type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--dry-run",  action="store_true", help="List files without submitting")
    parser.add_argument("--no-reflow", action="store_true", help="Skip 4-sentence paragraph reflow")
    args = parser.parse_args()

    ensure_anthropic_key()
    client = anthropic.Anthropic()

    # Discover files
    files = find_unprocessed(args.input, args.output)
    if not files:
        print("No unprocessed files found.")
        return

    print(f"Found {len(files)} file(s) to process.")
    if args.dry_run:
        for f in files:
            print(f"  {f.name}")
        return

    # Build batch requests
    file_texts: dict[str, str] = {}
    line_counts: dict[str, int] = {}
    requests: list[Request] = []

    for p in files:
        text = read_text(p)
        non_empty_count = sum(1 for l in text.splitlines() if l.strip())
        if non_empty_count == 0:
            print(f"  SKIP (empty): {p.name}")
            continue
        file_texts[str(p)] = text
        line_counts[str(p)] = non_empty_count
        requests.append(build_request(p, text))

    if not requests:
        print("No valid requests to submit.")
        return

    # Submit batch
    print(f"\nSubmitting batch ({len(requests)} requests) to {MODEL}...")
    batch = client.messages.batches.create(requests=requests)
    print(f"Batch ID: {batch.id}  |  Status: {batch.processing_status}")

    # Poll until complete
    while batch.processing_status != "ended":
        time.sleep(POLL_INTERVAL_SEC)
        batch = client.messages.batches.retrieve(batch.id)
        rc = batch.request_counts
        print(f"  [{batch.processing_status}] processing={rc.processing} "
              f"succeeded={rc.succeeded} errored={rc.errored}")

    rc = batch.request_counts
    print(f"\nBatch ended — succeeded: {rc.succeeded}, errored: {rc.errored}")

    # Process results
    log_rows: list[dict] = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for result in client.messages.batches.results(batch.id):
        src = Path(result.custom_id)
        original = file_texts.get(str(src), "")
        expected = line_counts.get(str(src), 0)

        if result.result.type == "errored":
            reason = str(result.result.error)
            print(f"  ERROR   : {src.name}  ({reason})")
            dst = write_rejected(src, args.output, original)
            log_rows.append({"timestamp": now, "file": src.name, "status": "ERROR",
                             "reason": reason, "output": str(dst),
                             "tokens_in": "", "tokens_out": ""})
            continue

        msg = result.result.message
        response_text = next((b.text for b in msg.content if b.type == "text"), "")

        sentences = parse_sentences(response_text, expected)
        if sentences is None:
            reason = f"JSON parse failed or count mismatch (expected {expected})"
            print(f"  REJECTED: {src.name}  ({reason})")
            dst = write_rejected(src, args.output, original)
            log_rows.append({"timestamp": now, "file": src.name, "status": "REJECTED",
                             "reason": reason, "output": str(dst),
                             "tokens_in": msg.usage.input_tokens,
                             "tokens_out": msg.usage.output_tokens})
            continue

        corrected = reconstruct_text(original, sentences)
        dst = write_output(src, args.input, args.output, corrected, reflow=not args.no_reflow)
        print(f"  OK      : {src.name}  →  {dst.name}")
        log_rows.append({"timestamp": now, "file": src.name, "status": "OK",
                         "reason": "", "output": str(dst),
                         "tokens_in": msg.usage.input_tokens,
                         "tokens_out": msg.usage.output_tokens})

    # Write log
    if log_rows:
        log_path = args.output / LOG_FILENAME
        append_csv_log(
            log_path,
            log_rows,
            header=["timestamp", "file", "status", "reason", "output", "tokens_in", "tokens_out"],
        )
        print(f"\nLog appended: {log_path}")


if __name__ == "__main__":
    main()

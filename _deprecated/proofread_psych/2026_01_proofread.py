#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/2026_01_proofread.py. Not maintained; may reference paths or services that no longer exist.
"""
2026_01_proofread.py  (Project Proofread)

Batch pipeline:
- Recursively reads .txt files under _Raw
- Sends ONE API request per file
- Proofreads each line as an independent sentence (blank lines preserved)
- Applies special rule: "Brian" -> "Bryan" unless clearly "not that Bryan"
- Writes output to _proofread with mirrored structure and "P_" prefix
- Writes a CSV run log
"""

from __future__ import annotations

import argparse
import csv
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

from openai import OpenAI


DEFAULT_INPUT_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_Renamed")
DEFAULT_OUTPUT_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_proofread")

OUTPUT_PREFIX = "P_"
LOG_FILENAME = "ProjectProofread_RunLog.csv"
REJECTED_DIRNAME = "_rejected"

# 🔒 Model locked to gpt-4.1
DEFAULT_MODEL = "gpt-4.1"


SYSTEM_PROMPT = """You are a constrained proofreading engine. Follow these rules exactly.

TASK
- You will be given text consisting of multiple lines.
- Each non-empty line is a single sentence.
- Proofread each sentence independently.

STRICT CONSTRAINTS
- Do NOT add any new text.
- Do NOT delete any text.
- Do NOT reorder lines.
- Do NOT merge lines or split a line into multiple lines.
- Do NOT rewrite for style, clarity, or tone.
- Do NOT use information from any other line when editing a line.
- Make only the smallest edits needed to correct errors.

ALLOWED EDITS ONLY
- Spelling, punctuation, capitalization, spacing, and minor grammar fixes.
- Fix obvious typos.
- Keep wording as close to the original as possible.

SPECIAL NAME RULE (EXCEPTION)
- If a line contains the name "Brian" (case-insensitive), change it to "Bryan",
  EXCEPT when the line clearly indicates it is "not that Bryan"
  (e.g., explicitly says "not that Bryan", or uses a clearly different last name
  that is not Vanderhoof, or other unambiguous disambiguation).
- If uncertain, default to changing "Brian" -> "Bryan".

OUTPUT FORMAT (MANDATORY)
- Output ONLY the corrected text.
- The output must have the exact same number of lines as the input.
- Preserve blank lines exactly.
- No headings, no explanations, no numbering, no extra whitespace.
"""


USER_PROMPT_TEMPLATE = """This is ONE text file. Process the entire file in this single request.

Each non-empty line is one sentence. Proofread each sentence in isolation under the rules.
Return only the corrected text, with the exact same line breaks and number of lines.

BEGIN FILE
{file_text}
END FILE
"""


@dataclass
class RunResult:
    status: str
    input_path: str
    output_path: str
    detail: str
    input_lines: int
    output_lines: int
    model: str
    prompt_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


def iter_text_files(root: Path) -> Iterable[Path]:
    for p in root.rglob("*.txt"):
        if p.is_file():
            yield p


def mirrored_output_path(src: Path, input_root: Path, output_root: Path) -> Path:
    rel = src.resolve().relative_to(input_root.resolve())
    return (output_root / rel.parent / f"{OUTPUT_PREFIX}{src.name}").resolve()


def read_text_preserve_lines(path: Path) -> tuple[str, int]:
    raw = path.read_text(encoding="utf-8-sig")
    line_count = raw.count("\n") + 1 if raw else 0
    return raw, line_count


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def ensure_api_key() -> None:
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY not set.")


def call_openai(client: OpenAI, model: str, file_text: str) -> tuple[str, dict]:
    user_prompt = USER_PROMPT_TEMPLATE.format(file_text=file_text)

    resp = client.responses.create(
        model=model,
        instructions=SYSTEM_PROMPT,
        input=[{"role": "user", "content": user_prompt}],
        temperature=0,  # determinism
    )

    output_text = resp.output_text or ""

    usage = {}
    if hasattr(resp, "usage") and resp.usage:
        usage = {
            "prompt_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "total_tokens": resp.usage.total_tokens,
        }

    return output_text, usage


def main() -> None:
    parser = argparse.ArgumentParser(prog="2026_01_proofread")
    parser.add_argument("--input-root", type=Path, default=DEFAULT_INPUT_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ensure_api_key()
    client = OpenAI()

    results: list[RunResult] = []

    for src in iter_text_files(args.input_root):
        dst = mirrored_output_path(src, args.input_root, args.output_root)

        if dst.exists() and not args.overwrite:
            results.append(RunResult("SKIP_EXISTS", str(src), str(dst), "Exists", 0, 0, args.model))
            continue

        raw_text, in_lines = read_text_preserve_lines(src)

        if args.dry_run:
            results.append(RunResult("DRY_RUN", str(src), str(dst), "No API call", in_lines, in_lines, args.model))
            continue

        out_text, usage = call_openai(client, args.model, raw_text)
        out_lines = out_text.count("\n") + 1 if out_text else 0

        if out_lines != in_lines:
            reject_path = args.output_root / REJECTED_DIRNAME / dst.relative_to(args.output_root)
            write_text(reject_path, out_text)
            results.append(RunResult(
                "REJECT_LINECOUNT", str(src), str(reject_path),
                f"in={in_lines} out={out_lines}", in_lines, out_lines, args.model, **usage
            ))
            continue

        write_text(dst, out_text)
        results.append(RunResult("OK", str(src), str(dst), "Written", in_lines, out_lines, args.model, **usage))

    log_path = args.output_root / LOG_FILENAME
    with log_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "Timestamp", "Status", "Input Path", "Output Path", "Detail",
            "Input Lines", "Output Lines", "Model",
            "Prompt Tokens", "Output Tokens", "Total Tokens"
        ])
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for r in results:
            w.writerow([
                ts, r.status, r.input_path, r.output_path, r.detail,
                r.input_lines, r.output_lines, r.model,
                r.prompt_tokens, r.output_tokens, r.total_tokens
            ])

    print(f"Done. Files processed: {len(results)}")
    print(f"Model: {args.model}")
    print(f"Log: {log_path}")


if __name__ == "__main__":
    main()

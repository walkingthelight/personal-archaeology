#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/2026_01_proofread_v2.py. Not maintained; may reference paths or services that no longer exist.
"""
2026_01_proofread.py  (Project Proofread) — RESUMABLE + 4-sentence paragraphs

Batch pipeline:
- Recursively reads .txt files under _Renamed
- Skips files already processed (P_ file exists in output OR in _rejected)
- Sends ONE API request per file (for remaining)
- Proofreads each line as an independent sentence (blank lines preserved)
- Applies special rule: "Brian" -> "Bryan" unless clearly "not that Bryan"
- Verifies: output has exact same number of lines as input (strict structural fidelity)
- After verification, rewrites into 4-sentence paragraphs:
	•	Paragraph = 4 consecutive non-empty lines joined with spaces
	•	Blank lines are ignored (treated as spacing artifacts, not paragraph boundaries)
	•	Inserts one blank line between generated 4-sentence blocks
- Writes output to _proofread with mirrored structure and "P_" prefix
- Writes a CSV run log
- Handles API errors per-file so the whole job doesn't stop mid-run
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


DEFAULT_INPUT_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_proofread/_rejected_v2")
DEFAULT_OUTPUT_ROOT = Path("/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_proofread")

OUTPUT_PREFIX = "1_"
LOG_FILENAME = "ProjectProofread_RunLog_v3.csv"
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


def rejected_output_path(dst: Path, output_root: Path) -> Path:
    # dst is already the intended output path under output_root
    return (output_root / REJECTED_DIRNAME / dst.relative_to(output_root)).resolve()


def read_text_preserve_lines(path: Path) -> tuple[str, int]:
    raw = path.read_text(encoding="utf-8-sig")
    line_count = raw.count("\n") + 1 if raw else 0
    return raw, line_count


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # normalize to Unix line endings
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

def format_into_4_sentence_paragraphs(proofread_text: str) -> str:
    """
    Mechanical reflow (post-processing after strict line-count verification).

    Input assumption:
    - Each non-empty line is one sentence (as enforced by the proofreading prompt).
    - Blank lines may exist in the proofread output as visual spacers (often between every sentence).

    Output behavior (the "successful" behavior):
    - Ignore ALL blank/whitespace-only lines from the input for grouping purposes.
    - Count sentences 1–4, join them with spaces into ONE paragraph line.
    - Insert ONE blank line between paragraph blocks.
    - Repeat for the next 4 sentences.
    - Final paragraph may contain 1–3 sentences.
    - Ensure exactly one trailing newline at EOF.
    """
    lines = proofread_text.splitlines()

    # Collect sentences in order (non-empty lines only)
    sentences: list[str] = []
    for line in lines:
        s = line.strip()
        if s:
            sentences.append(s)

    # Group into blocks of 4 and join
    out_lines: list[str] = []
    for i in range(0, len(sentences), 4):
        block = sentences[i : i + 4]
        out_lines.append(" ".join(block))
        # Insert a blank line between blocks (not after the last block)
        if i + 4 < len(sentences):
            out_lines.append("")

    return "\n".join(out_lines).rstrip() + "\n"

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
        rej = rejected_output_path(dst, args.output_root)

        # ✅ Resume rule: if output exists, it is considered processed.
        # Recommended: also skip if a rejected output exists, since that file already consumed an API call.
        if not args.overwrite:
            if dst.exists():
                results.append(RunResult("SKIP_PROCESSED", str(src), str(dst), "P_ exists", 0, 0, args.model))
                continue
            if rej.exists():
                results.append(RunResult("SKIP_PROCESSED_REJECTED", str(src), str(rej), "Rejected P_ exists", 0, 0, args.model))
                continue

        raw_text, in_lines = read_text_preserve_lines(src)

        if args.dry_run:
            results.append(RunResult("DRY_RUN", str(src), str(dst), "No API call", in_lines, in_lines, args.model))
            continue

        try:
            proofread_text, usage = call_openai(client, args.model, raw_text)
        except Exception as e:
            results.append(RunResult("ERROR", str(src), str(dst), f"{type(e).__name__}: {e}", in_lines, 0, args.model))
            continue

        out_lines = proofread_text.count("\n") + 1 if proofread_text else 0

        # ✅ Strict verification (unchanged): model output must preserve line structure
        if out_lines != in_lines:
            write_text(rej, proofread_text)
            results.append(RunResult(
                "REJECT_LINECOUNT",
                str(src),
                str(rej),
                f"in={in_lines} out={out_lines}",
                in_lines,
                out_lines,
                args.model,
                **usage
            ))
            continue

        # ✅ Post-process accepted output: reflow into 4-sentence paragraphs
        final_text = format_into_4_sentence_paragraphs(proofread_text)
        write_text(dst, final_text)

        results.append(RunResult(
            "OK",
            str(src),
            str(dst),
            "Written (4-sentence paragraphs)",
            in_lines,
            out_lines,
            args.model,
            **usage
        ))

    log_path = args.output_root / LOG_FILENAME
    with log_path.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        # If file is empty, write header
        if log_path.stat().st_size == 0:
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

    print(f"Done. Files handled this run: {len(results)}")
    print(f"Model: {args.model}")
    print(f"Log: {log_path}")


if __name__ == "__main__":
    main()

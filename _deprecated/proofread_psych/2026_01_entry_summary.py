#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: py scripts/2026_01_entry_summary.py. Not maintained; may reference paths or services that no longer exist.
"""
2026_02_entry_summary.py — Entry Summary Bundles (Project Psych)

Pipeline:
- Reads proofread text files from _Proofread
- Collapses text into a single block for summarization
- Sends ONE API request per file
- Uses GPT-5.2
- Writes structured Entry Summary Bundles to _Summarize
- Replaces P_ prefix with S_ for output files
- Strips P_ prefix when displaying source filename in summaries
- Skips files already summarized unless --overwrite is set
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


# ======================
# CONFIGURATION
# ======================

DEFAULT_INPUT_ROOT = Path(
    "/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_Proofread/"
)
DEFAULT_OUTPUT_ROOT = Path(
    "/Users/carlosdeleon/_Python Working Folder/Journal Transcription Project/_Summarize"
)

INPUT_PREFIX = "P_"
OUTPUT_PREFIX = "S_"

LOG_FILENAME = "EntrySummary_RunLog.csv"

DEFAULT_MODEL = "gpt-5.2"


# ======================
# PROMPTS
# ======================

SYSTEM_PROMPT = """You are a constrained analytical summarization engine.

GLOBAL CONTEXT
- The author of every entry is Carlos.
- When referring to the author, use the name “Carlos”.
- Do not refer to the author as “the writer,” “the narrator,” or “the author.”

TASK
- You will be given the full text of a single journal entry.
- Treat the entire entry as one continuous block of text, regardless of paragraph breaks.
- Your task is to produce a structured Entry Summary Bundle exactly as specified.

STRICT CONSTRAINTS
- Do NOT invent events, people, or quotes.
- Do NOT correct, rewrite, or editorialize the source text.
- Do NOT infer diagnoses, motivations, or intent beyond what is explicitly present.
- Do NOT include moral judgment or therapeutic framing.
- Use only information present in the source text.

ENTRY TITLE RULES
- Write ONE Entry Title.
- The title must be phrased as a QUESTION.
- The title must consist of TWO clauses joined by the word “or.”
- Use Title Case.
- The title may include a short verbatim quote from the entry.
- Do NOT present multiple title options.
- Do NOT explain the title.

SHORT SUMMARY RULES
- Write a Short Summary between 300 and 400 words.
- The summary should be narrative and coherent.
- Treat the entry as a single continuous text (do not treat paragraph breaks as tonal shifts).
- Summarize what happens and what Carlos is expressing without interpretation.

SECTION RULES
- Follow the output structure exactly.
- Maintain the section order exactly as specified.
- Use concise, factual language.
- Lists must be factual and descriptive, not interpretive.

NOTABLE QUOTES RULES
- Include a maximum of 5 quotes.
- Quotes must be verbatim.
- Keep quotes short (phrases or single sentences).
- Only include quotes that are central to testing memory, tone, or meaning.

TONE GUIDANCE
- Analytical, clear, and neutral.
- Descriptive rather than interpretive.
- No therapeutic or advisory language.

OUTPUT FORMAT (MANDATORY)
Produce the output using EXACTLY the following section headers, in this order.
Write the headers exactly as shown. Do not repeat or explain the instructions.
Do not include any instructional text in the output.
Do NOT include parenthetical guidance (such as word counts or explanations) in the output.

Entry Title:

Source file:

Short summary:

Notable quotes:

What happens:

People mentioned:

Topics/themes:

Emotional tones:

Uncertainty / ambiguity notes:
"""

USER_PROMPT_TEMPLATE = """Source file: {filename}

Below is the full text of a single journal entry written by Carlos.
Treat the entire text as one continuous block for the purpose of summarization.

BEGIN ENTRY
{text}
END ENTRY
"""


# ======================
# DATA STRUCTURES
# ======================

@dataclass
class RunResult:
    status: str
    input_path: str
    output_path: str
    detail: str
    model: str
    prompt_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


# ======================
# HELPERS
# ======================

def ensure_api_key() -> None:
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY not set.")


def iter_text_files(root: Path) -> Iterable[Path]:
    for p in root.rglob("*.txt"):
        if p.is_file():
            yield p
            
def display_filename(name: str) -> str:
    if name.startswith(INPUT_PREFIX):
        return name[len(INPUT_PREFIX):]
    return name

def output_path_for(src: Path, input_root: Path, output_root: Path) -> Path:
    rel = src.resolve().relative_to(input_root.resolve())
    name = src.name
    if name.startswith(INPUT_PREFIX):
        name = OUTPUT_PREFIX + name[len(INPUT_PREFIX):]
    else:
        name = OUTPUT_PREFIX + name
    return (output_root / rel.parent / name).resolve()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8", newline="\n")


def call_openai(
    client: OpenAI,
    model: str,
    filename: str,
    text: str,
) -> tuple[str, dict]:

    user_prompt = USER_PROMPT_TEMPLATE.format(
        filename=filename,
        text=text,
    )

    resp = client.responses.create(
        model=model,
        instructions=SYSTEM_PROMPT,
        input=[{"role": "user", "content": user_prompt}],
        temperature=0.2,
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


# ======================
# MAIN
# ======================

def main() -> None:
    parser = argparse.ArgumentParser(prog="2026_02_entry_summary")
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
        dst = output_path_for(src, args.input_root, args.output_root)

        if dst.exists() and not args.overwrite:
            results.append(RunResult(
                "SKIP_EXISTS",
                str(src),
                str(dst),
                "Summary already exists",
                args.model,
            ))
            continue

        raw_text = read_text(src)

        if args.dry_run:
            results.append(RunResult(
                "DRY_RUN",
                str(src),
                str(dst),
                "No API call",
                args.model,
            ))
            continue

        try:
            summary_text, usage = call_openai(
                client,
                args.model,
                display_filename(src.name),
                raw_text,
            )
        except Exception as e:
            results.append(RunResult(
                "ERROR",
                str(src),
                str(dst),
                f"{type(e).__name__}: {e}",
                args.model,
            ))
            continue

        write_text(dst, summary_text)

        results.append(RunResult(
            "OK",
            str(src),
            str(dst),
            "Summary written",
            args.model,
            **usage,
        ))

    # ======================
    # LOG
    # ======================

    log_path = args.output_root / LOG_FILENAME
    with log_path.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if log_path.stat().st_size == 0:
            w.writerow([
                "Timestamp",
                "Status",
                "Input Path",
                "Output Path",
                "Detail",
                "Model",
                "Prompt Tokens",
                "Output Tokens",
                "Total Tokens",
            ])

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for r in results:
            w.writerow([
                ts,
                r.status,
                r.input_path,
                r.output_path,
                r.detail,
                r.model,
                r.prompt_tokens,
                r.output_tokens,
                r.total_tokens,
            ])

    print(f"Done. Files handled this run: {len(results)}")
    print(f"Model: {args.model}")
    print(f"Log: {log_path}")


if __name__ == "__main__":
    main()

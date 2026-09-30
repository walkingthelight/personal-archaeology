# DEPRECATED 2026-09-30 — Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists.
# Moved from: lib/ai_client.py. Not maintained; may reference paths or services that no longer exist.
"""
ai_client.py — LLM API wrapper (OpenAI / Anthropic), text post-processing.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Tuple


# ---------------------------------------------------------------------------
# API key validation
# ---------------------------------------------------------------------------

def ensure_openai_key() -> None:
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not set.")


def ensure_anthropic_key() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not set.")


# ---------------------------------------------------------------------------
# OpenAI call wrapper
# ---------------------------------------------------------------------------

def call_openai(
    client,
    model: str,
    file_text: str,
    *,
    system_prompt: str,
    user_prompt_template: str,
    temperature: float = 0.0,
) -> Tuple[str, dict]:
    """
    Call the OpenAI Responses API.
    Returns (output_text, usage_dict).
    usage_dict keys: prompt_tokens, output_tokens, total_tokens.
    """
    user_prompt = user_prompt_template.format(file_text=file_text)
    resp = client.responses.create(
        model=model,
        instructions=system_prompt,
        input=[{"role": "user", "content": user_prompt}],
        temperature=temperature,
    )
    output_text = resp.output_text or ""
    usage: dict = {}
    if hasattr(resp, "usage") and resp.usage:
        usage = {
            "prompt_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "total_tokens": resp.usage.total_tokens,
        }
    return output_text, usage


# ---------------------------------------------------------------------------
# Anthropic call wrapper
# ---------------------------------------------------------------------------

def call_anthropic(
    client,
    model: str,
    file_text: str,
    *,
    system_prompt: str,
    user_prompt_template: str,
    max_tokens: int = 8192,
) -> Tuple[str, dict]:
    """
    Call the Anthropic Messages API.
    Returns (output_text, usage_dict).
    usage_dict keys: prompt_tokens, output_tokens, total_tokens.
    """
    user_prompt = user_prompt_template.format(file_text=file_text)
    resp = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )
    output_text = "".join(
        block.text for block in resp.content if hasattr(block, "text")
    )
    usage: dict = {}
    if hasattr(resp, "usage") and resp.usage:
        usage = {
            "prompt_tokens": getattr(resp.usage, "input_tokens", None),
            "output_tokens": getattr(resp.usage, "output_tokens", None),
            "total_tokens": (
                (getattr(resp.usage, "input_tokens", 0) or 0)
                + (getattr(resp.usage, "output_tokens", 0) or 0)
            ),
        }
    return output_text, usage


# ---------------------------------------------------------------------------
# Text post-processing
# ---------------------------------------------------------------------------

def format_into_4_sentence_paragraphs(text: str) -> str:
    """
    Reflow a sentence-per-line text into 4-sentence paragraph blocks.

    Input: one sentence per non-empty line (blank lines are ignored).
    Output: groups of 4 sentences joined with spaces, separated by blank lines.
    Exactly one trailing newline at EOF.
    """
    sentences = [line.strip() for line in text.splitlines() if line.strip()]
    out_lines: list[str] = []
    for i in range(0, len(sentences), 4):
        block = sentences[i:i + 4]
        out_lines.append(" ".join(block))
        if i + 4 < len(sentences):
            out_lines.append("")
    return "\n".join(out_lines).rstrip() + "\n"


def mirrored_output_path(
    src: Path,
    input_root: Path,
    output_root: Path,
    prefix: str = "",
) -> Path:
    """Mirror src under output_root with an optional filename prefix."""
    rel = src.resolve().relative_to(input_root.resolve())
    return (output_root / rel.parent / f"{prefix}{src.name}").resolve()


def rejected_output_path(dst: Path, output_root: Path, rejected_dirname: str = "_rejected") -> Path:
    """Compute the rejected-file path from an accepted destination path."""
    return (output_root / rejected_dirname / dst.relative_to(output_root)).resolve()

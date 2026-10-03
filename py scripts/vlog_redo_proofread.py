#!/usr/bin/env python3
"""Redo prose-cleaning for the 18 vlog transcripts where the prior (non-Claude,
OpenAI-based) proofreading pass silently truncated the output — see
projects in work/ProseClean/README.md and vlog_proofread_diff_audit.py.

Reads the raw baseline transcript (Current Transcriptions), not the old
_Proofread output — this is a full redo, not a continuation or comparison.

Plain-text in, plain-text out — no forced JSON schema. A response starting
with the style guide's own flag sentence (Section 12) is treated as flagged;
everything else is the cleaned transcript.

Usage:
    ./venv/bin/python vlog_redo_proofread.py --dry-run
    ./venv/bin/python vlog_redo_proofread.py

Project: ProseClean
Status: paused
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""

import argparse
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

PROSECLEAN_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/ProseClean"
)
BASELINE_DIR = PROSECLEAN_DIR / "Raw Sources" / "Current Transcriptions"
STYLE_GUIDE_PATH = Path(
    "/Users/carlosdeleon/_Claude Working Folder/style guides/carlos_style_proseclean.md"
)
OUTPUT_DIR = PROSECLEAN_DIR / "Redone"
FLAGGED_DIR = PROSECLEAN_DIR / "Redone_flagged"
PARTIAL_DIR = PROSECLEAN_DIR / "Redone_partial"

MODEL = models.SONNET
FLAG_SENTINEL = "I don't know what to do with this."
FLAG_SENTINEL_CORE = "I don't know what to do with this"  # match regardless of trailing punctuation (":" vs ".")
CALL_TIMEOUT_SECONDS = 180  # guardrail: abort a single call if it runs this long (likely runaway thinking)
MIN_RETENTION_RATIO = 0.70  # below this, flag for manual review even if the model didn't self-flag

# The 18 files identified by vlog_proofread_diff_audit.py as severely truncated
# by the prior pipeline (size_ratio < 0.5), worst retention first.
TARGET_FILES = [
    "2023/2023.11.02 1838.txt",
    "2022/2022.04.17 22.47.txt",
    "2023/2023.11.28 1733.txt",
    "2022/2022.08.14 0232.txt",
    "2024/2024.09.12 0828.txt",
    "2024/2024.10.17 0916.txt",
    "2025/2025.01.04 1848.txt",
    "2024/2024.12.24 1249.txt",
    "2024/2024.08.15 2149.txt",
    "2025/2025.09.20 2223.txt",
    "2024/2024.03.15 0844.txt",
    "2024/2024.08.17 2116.txt",
    "2023/2023.05.21 2359.txt",
    "2022/2022.05.22 12.13.txt",
    "2024/2024.03.26 1253.txt",
    "2022/2022.01.23 2321 sing.txt",
    "2025/2025.03.08 1155.txt",
    "2025/2025.11.03 2107.txt",
]

# Files where the 2026-08-03 redo run flagged and withheld the whole file, but
# manual review of the source found the flagged span was small and most of the
# file is substantial, recoverable original content. Carlos decided to reprocess
# these in partial-recovery mode: keep everything recoverable, mark only the
# excluded span(s). Value is the prior run's flag message, given to the model
# as a pointer (not a mandate) to the same problem span.
PARTIAL_TARGETS = {
    "2023/2023.11.28 1733.txt": (
        'The final section, from "The dog, now we move to another group of three" through the end '
        'of the entry (the full "nine gods / nine of twelve land" passage and the closing lines about '
        "the boy), fragments into disconnected declarations and world-building notes that don't resolve "
        'into a coherent through-line, with unresolved contradictions (e.g., "twelve gods" vs. "nine," '
        'the back-and-forth on whether the missing three are "heard" or "just written") that can\'t be '
        "reconciled from context."
    ),
    "2022/2022.08.14 0232.txt": (
        'The passage beginning "Fast forward 20 years. No, no, no. Fast forward five years." through '
        '"But I\'m saying you might be wrong for me" contains disconnected fragments that don\'t form a '
        "coherent sequence even by spoken standards, mixing quoted dialogue, contradictory claims about "
        "who is speaking and who did what (hugging, problems, whose fault), and lines that seem pulled "
        "from different points in the recording without connective logic."
    ),
    "2024/2024.12.24 1249.txt": (
        "The recording damage appears roughly two-thirds through the transcript, starting around "
        '"And um It\'s weird, yesterday I was waiting on the tr I was on the train..." The passage about '
        "the man with the printout directions runs coherently, but it transitions abruptly and without "
        'connective logic into "But um I don\'t know, but I think I was I was going in the subway. I '
        'thought about getting sick and losing my job..." This shift from a concrete anecdote about a '
        "stranger on the train into a hypothetical spiral about Carlos's own life, with no transition, "
        "pronoun grounding, or narrative bridge, does not resolve into coherent sequence even by the "
        "standards of spoken fragmentation and self-correction described in Section 6. It reads as though "
        "sections from different moments of the recording have been placed together out of order."
    ),
    "2025/2025.09.20 2223.txt": (
        'The passage beginning "I definitely have conversations in my head about how many pretty boys '
        'were dancing during poison and whatnot and baby we got back" is disconnected from the '
        "surrounding sentences and doesn't form a coherent thought even by spoken standards, it reads as "
        'fragments pulled from a different point in the recording (references to "poison" and "baby we '
        'got back" with no setup or connection to the diversity discussion around it). Also, later in '
        'that same section, "I can\'t say all of us are, but like so many of us are fully and I am one of '
        'them" loses its referent, it\'s unclear what "all of us" and "fully" refer back to, and the '
        "surrounding sentences don't resolve it."
    ),
    "2022/2022.05.22 12.13.txt": (
        "The recording damage appears in the closing block of direct-address lines to Brian, roughly "
        'from "It\'s not that you have a life separate from me. Is that I am separate from your life" '
        'through the final line "It\'s a question" - the pronoun references and sentence logic break down '
        "in a way that can't be reconstructed even accounting for spoken fragmentation (e.g., \"Him having "
        'I think before I acknowledged..." and the abrupt, syntactically incomplete ending "It\'s a '
        'question").'
    ),
    "2025/2025.11.03 2107.txt": (
        "The final section is disconnected from the country music discussion and doesn't connect "
        'logically to what precedes it: "Something that uh I heard last year um right before a show is '
        "that you know the world is on fire and many of us don't know what to do about it. But we know "
        'how to sing about it. And so let\'s go do that." This reads as though it may be from a different '
        "moment in the recording, and there's no way to tell whether material is missing between the Hard "
        "Candy Christmas passage and this closing section."
    ),
    "2023/2023.05.21 2359.txt": (
        "The recording becomes incoherent starting around \"Two and a half seconds is what it call what I "
        "cost two and a half seconds is all out all you'll pay / A pen and two and a half seconds is all "
        'you\'ll pay" through the passage immediately following it ("I don\'t want to be in the crowd... '
        "more than I wish you saw\"). These lines don't form a coherent sequence even by spoken standards, "
        "appear to mix fragments from different points in the recording, and I can't reconstruct an "
        "intended meaning from context."
    ),
}

EXCLUDE_MARKER_PREFIX = "[EXCLUDED"

TASK_INSTRUCTIONS = """You are prose-cleaning one video journal transcript from Carlos's personal archive, per the attached style guide.

Treat this as a Video Journal Entry (style guide Section 6, "Video Journal Entries") - apply that section's guidance on distinguishing spoken fragmentation from recording damage, paragraphing, hesitation and self-correction, and known recurring transcription artifacts ("niddle"/"nittle", "appearanely"). Apply Section 13's named-persons rule for any Bryan/Brian reference, and Section 10's referent-correction rule (silently fix an unambiguous garbled pronoun/referent; do not guess when it isn't resolvable from context). If the transcript includes sung or lyrical passages, apply Section 6's "Song Lyrics Embedded in Prose" formatting (all caps for the lyric lines only).

This is an unattended batch run with no memory of other files in this run - follow Section 14's conventions: no conversational framing, no preamble, no explanation, output only the cleaned transcript (or the flag). Section 6's Audio Transcripts triage describes a bar for stopping to ask Carlos directly (uncleanable recording damage, proper-name confusion Section 13 can't settle, or a nonsensical passage with a plausible-but-unconfirmed reading and no way to choose between candidates) - that triage assumes an interactive session. There is no live back-and-forth here, so anything that clears that bar must be flagged instead of asked, using the standard flag procedure below; that flag is how "asking" works in batch mode. Anything that does not clear the bar (obvious transcription errors, ordinary spoken fragmentation, names Section 13 resolves, any spot with one clearly correct reading) should be revised directly, with local uncertainty noted in place rather than escalated.

Before finalizing, re-check against Section 4: do not introduce an em dash ("-") anywhere it wasn't already present in the source text. Use a sentence break, comma, or semicolon instead.

This file was previously proofread by a different (non-Claude) pipeline that is known to have silently truncated some transcripts partway through, dropping the back half of the recording with no indication anything was missing. This is a full redo directly from the raw transcript below, not a continuation or comparison of that prior output. Carry every part of the recording through. Do not summarize, condense beyond the style guide's normal compression target, or stop early for any reason other than a genuine flag condition.

If the transcript shows recording damage per Section 6 (disconnected fragments that do not form coherent thought even by spoken standards, garbled passages, out-of-sequence lines) or another condition that clears the triage bar above, stop and flag per Section 12: output must be exactly the flag sentence, "{flag}", followed by a brief note on where the problem is. Do not include any cleaned content in that case.

Reply in plain text only: either the full cleaned transcript, or the flag as described above. Nothing else - no section headers, no commentary.""".format(flag=FLAG_SENTINEL)

PARTIAL_INSTRUCTIONS_TEMPLATE = """You are prose-cleaning one video journal transcript from Carlos's personal archive, per the attached style guide, in PARTIAL-RECOVERY mode.

This file was already reviewed once and flagged in full, per the style guide's default instruction (Section 6, Video Journal Entries): "If a file contains both recoverable and damaged sections, flag the file, note which sections appear recoverable, and wait for Carlos to decide whether to proceed on the recoverable portions or hold the whole file." Carlos has now decided: proceed on the recoverable portions rather than holding the whole file.

The prior pass's assessment of the problem is given below for reference. Re-verify it against the transcript rather than assuming it's exactly right - the boundaries of the problematic span may need adjustment on closer inspection, and there could be more than one such span.

Prior assessment: "{prior_flag}"

Instructions:
- Apply Section 6's Video Journal Entries guidance (spoken fragmentation vs. recording damage, paragraphing, hesitation and self-correction, known transcription artifacts) to everything else in the transcript, exactly as in an ordinary redo. Apply Section 13 (named persons) and Section 10 (referent correction) as usual. Apply Section 4 (no new em dashes).
- For the specific span(s) that are genuinely unrecoverable (disconnected fragments that do not form coherent thought even by spoken standards, or an unresolvable referent/name confusion per Section 6's audio-transcript triage) - and separately, for any embedded song lyric passage that copyright handling limits to a short excerpt - do not silently drop or paraphrase the excluded material. Replace each such span with a marker on its own line, using this exact format for both cases: "{exclude_marker} - <brief reason, one sentence>]".
- Do not withhold or flag the entire file for this. Clean and return everything that is not part of an excluded span.
- If, on this closer look, you conclude the passage is not actually unrecoverable, clean it normally instead of excluding it - use your own judgment; the prior assessment is a pointer, not a mandate.
- If you conclude the whole file is in fact unrecoverable (a change from the prior assessment), use the standard flag procedure instead: output must be exactly the flag sentence, "{flag}", followed by a brief note. This should be rare - the prior assessment already found most of this file recoverable.

Reply in plain text only: the cleaned transcript with excluded spans marked inline as described, or (only if warranted) the full-file flag. Nothing else - no section headers, no commentary outside the transcript and its markers."""


def load_style_guide():
    return STYLE_GUIDE_PATH.read_text(encoding="utf-8")


def call_api(client, style_guide, instructions, source_text):
    try:
        with client.with_options(timeout=CALL_TIMEOUT_SECONDS).messages.stream(
            model=MODEL,
            max_tokens=32000,
            thinking={"type": "adaptive"},
            system=[
                {
                    "type": "text",
                    "text": style_guide,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            output_config={"effort": "medium"},
            messages=[
                {"role": "user", "content": instructions + "\n\n" + source_text},
            ],
        ) as stream:
            response = stream.get_final_message()
    except anthropic.APITimeoutError:
        raise RuntimeError(
            f"Call aborted after {CALL_TIMEOUT_SECONDS}s - likely runaway thinking. "
            f"Connection dropped locally; no further generation was billed past this point."
        )

    if response.stop_reason == "max_tokens":
        raise RuntimeError(
            f"Response truncated at max_tokens (usage={response.usage}). "
            f"Refusing to treat a truncated response as a successful clean - "
            f"that is the exact failure mode this redo exists to fix."
        )

    text_blocks = [b.text for b in response.content if b.type == "text"]
    if not text_blocks:
        raise RuntimeError(
            f"No text block in response (stop_reason={response.stop_reason}, "
            f"content_types={[b.type for b in response.content]}, usage={response.usage})"
        )
    return "\n".join(text_blocks).strip(), response.usage


def process_file(client, style_guide, rel_path, dry_run):
    src_path = BASELINE_DIR / rel_path
    source_text = src_path.read_text(encoding="utf-8")
    source_words = len(source_text.split())

    print(f"  {rel_path}: source {source_words} words")

    if dry_run:
        print(f"    [dry-run] would send {len(source_text)} chars, "
              f"style guide cached ({len(style_guide)} chars)")
        return {"file": rel_path, "action": "dry_run"}

    output_text, usage = call_api(client, style_guide, TASK_INSTRUCTIONS, source_text)
    print(f"    tokens: in={usage.input_tokens} cache_read={usage.cache_read_input_tokens} "
          f"cache_write={usage.cache_creation_input_tokens} out={usage.output_tokens}")

    flagged = output_text.startswith(FLAG_SENTINEL_CORE)
    year_dir = rel_path.split("/")[0]
    basename = rel_path.split("/", 1)[1]

    if flagged:
        out_dir = FLAGGED_DIR / year_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / basename
        out_path.write_text(output_text, encoding="utf-8")
        print(f"    -> FLAGGED -> {out_path}\n       {output_text}")
        return {"file": rel_path, "action": "flagged", "flag_message": output_text}

    output_words = len(output_text.split())
    retention = output_words / source_words if source_words else 0.0

    out_dir = OUTPUT_DIR / year_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"P_{basename}"
    out_path.write_text(output_text, encoding="utf-8")

    if retention < MIN_RETENTION_RATIO:
        print(f"    -> WARNING: low retention {retention:.0%} "
              f"({source_words} -> {output_words} words), not self-flagged -> {out_path}")
        return {"file": rel_path, "action": "low_retention", "retention": retention,
                "source_words": source_words, "output_words": output_words}

    print(f"    -> cleaned ({source_words} -> {output_words} words, {retention:.0%} retention) -> {out_path}")
    return {"file": rel_path, "action": "cleaned", "retention": retention,
            "source_words": source_words, "output_words": output_words}


def process_partial_file(client, style_guide, rel_path, dry_run):
    src_path = BASELINE_DIR / rel_path
    source_text = src_path.read_text(encoding="utf-8")
    source_words = len(source_text.split())
    instructions = PARTIAL_INSTRUCTIONS_TEMPLATE.format(
        prior_flag=PARTIAL_TARGETS[rel_path],
        exclude_marker=EXCLUDE_MARKER_PREFIX,
        flag=FLAG_SENTINEL,
    )

    print(f"  {rel_path}: source {source_words} words [partial-recovery mode]")

    if dry_run:
        print(f"    [dry-run] would send {len(instructions) + len(source_text)} chars, "
              f"style guide cached ({len(style_guide)} chars)")
        return {"file": rel_path, "action": "dry_run"}

    output_text, usage = call_api(client, style_guide, instructions, source_text)
    print(f"    tokens: in={usage.input_tokens} cache_read={usage.cache_read_input_tokens} "
          f"cache_write={usage.cache_creation_input_tokens} out={usage.output_tokens}")

    year_dir = rel_path.split("/")[0]
    basename = rel_path.split("/", 1)[1]

    if output_text.startswith(FLAG_SENTINEL_CORE):
        out_dir = FLAGGED_DIR / year_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / basename
        out_path.write_text(output_text, encoding="utf-8")
        print(f"    -> FLAGGED (whole file, contrary to prior partial assessment) -> {out_path}\n       {output_text}")
        return {"file": rel_path, "action": "flagged", "flag_message": output_text}

    output_words = len(output_text.split())
    retention = output_words / source_words if source_words else 0.0
    exclusion_count = output_text.count(EXCLUDE_MARKER_PREFIX)

    out_dir = PARTIAL_DIR / year_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"P_{basename}"
    out_path.write_text(output_text, encoding="utf-8")

    print(f"    -> partial ({source_words} -> {output_words} words, {retention:.0%} retention, "
          f"{exclusion_count} excluded span(s)) -> {out_path}")
    return {"file": rel_path, "action": "partial", "retention": retention,
            "source_words": source_words, "output_words": output_words,
            "exclusion_count": exclusion_count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="build prompts but do not call the API")
    parser.add_argument("--files", nargs="+", help="retry only these relative paths (e.g. \"2023/2023.05.21 2359.txt\") instead of the full 18")
    parser.add_argument("--partial", action="store_true",
                         help="partial-recovery mode: reprocess PARTIAL_TARGETS (or --files, if given), "
                              "keeping recoverable content and marking excluded spans instead of "
                              "withholding the whole file")
    args = parser.parse_args()

    style_guide = load_style_guide()
    client = None if args.dry_run else anthropic.Anthropic()

    if args.partial:
        target_files = args.files if args.files else list(PARTIAL_TARGETS.keys())
        process_one = process_partial_file
    else:
        target_files = args.files if args.files else TARGET_FILES
        process_one = process_file

    results = []
    for rel_path in target_files:
        if not (BASELINE_DIR / rel_path).exists():
            print(f"  MISSING: {BASELINE_DIR / rel_path}")
            continue
        try:
            results.append(process_one(client, style_guide, rel_path, args.dry_run))
        except Exception as e:
            print(f"    -> ERROR: {e}")
            results.append({"file": rel_path, "action": "error", "error": str(e)})

    print("\n=== Summary ===")
    for r in results:
        extra = f" ({r['retention']:.0%} retention)" if "retention" in r else ""
        print(f"  {r['file']}: {r['action']}{extra}")

    needs_review = [r for r in results if r["action"] in ("flagged", "low_retention", "error")]
    if needs_review:
        print(f"\n{len(needs_review)} file(s) need manual review: "
              f"{[r['file'] for r in needs_review]}")


if __name__ == "__main__":
    main()

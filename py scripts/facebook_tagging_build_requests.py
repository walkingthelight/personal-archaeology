#!/usr/bin/env python3
"""Builds Batch API requests for the Facebook Cataloguing tagging+drafting
pass, per `Facebook Cataloguing — Tagging Pass — Spec for Code.md` §§2-7.
System prompt confirmed verbatim with Carlos before this file was written
(2026-09-19) — do not edit the prompt text without a fresh sign-off.

One call per unit (post or comment), tagging combined with drafting in the
same call per §6 — never a second call re-reading the same source text.
`max_tokens` sized generously for thinking + a long detailed_description,
per §7's explicit note (the exact bug class that hit Pass 0 and Pass 1).

Reads whichever population file --population points at (defaults to the
prototype selection from facebook_tagging_select_prototype.py); the same
script builds requests for the eventual full run against facebook_tags
.jsonl's real population once the prototype is confirmed.

Usage:
    ./facebook_tagging_build_requests.py             # build from the prototype population
    ./facebook_tagging_build_requests.py --dry-run    # report counts, write nothing

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

ARCHAEOLOGY = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology")
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_tagging"
DEFAULT_POPULATION = OUT_DIR / "facebook_tagging_prototype_population.jsonl"
REQUESTS_PATH = OUT_DIR / "facebook_tagging_prototype_requests.json"
MANIFEST_PATH = OUT_DIR / "facebook_tagging_prototype_manifest.json"

MODEL = models.SONNET
MAX_TOKENS = 8000  # generous: thinking budget + a long detailed_description, per spec §7

SYSTEM_PROMPT = """You are triaging Carlos's own Facebook posts and comments to find buried creative and reflective material worth cataloguing into his personal archive, and drafting a catalog-card entry for anything that clears the bar. This is a wide, mechanical-but-judgment-based classification pass across thousands of short units. You are not editing, rewriting, or improving the source text itself — only classifying it and, where warranted, writing new descriptive content about it.

TAGS
Apply as many of the following seven labels as genuinely fit — they are not mutually exclusive with each other. If none of them fit, use "none" instead (never combine "none" with any other label).

- Essay: developed reflection, argument, criticism, or analysis — punditry, cultural/craft criticism, personal-essay reflection all qualify. Has a point of view or a thesis-shaped observation, even if thin.
- Fiction: fiction-shaped material — an invented character, scene, or narrative not presented as autobiographical.
- Journaling: substantive personal-record material that reports or reflects on something — status updates, raw feeling, tribute/eulogy posts, day-to-day happenings. Tells, doesn't stage: "this happened" / "here's where things stand."
- Vignette: a moment actually narrated, not just gestured at — staged action, often with dialogue, unfolding beat by beat. The reader can picture it happening in real time. Distinguishing test vs. Journaling: Journaling tells you what happened or how things are; a Vignette shows it as a scene.
- Premise: a bare or lightly-developed creative concept — a pitch, an invented structure, a "what if," with or without a sense of arc or direction.
- Monologue: the unit as a whole is monologue-shaped — direct address, performative or transcribed-speech delivery. Can co-occur with Premise (a spoken-aloud pitch is both).
- Poetry-Lyrics: verse-structured writing — line breaks, rhyme or near-rhyme, refrain — whether or not self-labeled. A self-tag like #lyrics or #poem is a hint, never a substitute for reading the actual line structure; some real hits carry no hashtag at all.
- none: nothing above applies.

GROUNDING — DO NOT FABRICATE
For every label other than "none," you must include a verbatim excerpt copied directly from the unit's text — not a paraphrase, not a summary, not a reconstruction. If two labels apply, provide two separate quotes, one per label; a single quote may not stand in for more than one label. If you cannot find and quote the actual words that justify a label, do not apply that label. Give each quote as a single line — collapse internal line breaks to a single space, and escape any internal double-quote characters as \\".

WHEN NOTHING APPLIES
If classification is "none," you must give a reason, exactly one of:
- reposted — the unit is substantially someone else's words (a quoted article, a shared quote, a repost) with no original authored content of Carlos's own beyond an incidental reaction.
- filler — genuinely thin, logistical, or content-free (e.g. a purchase list, a bare recap with no argument).

DRAFTING — WHEN AND HOW
Some units also need a drafted catalog-card entry, written in this same response (never assume a second pass will re-read this text). Use this table:

- classification is "none" -> no draft.
- classification is ONLY "Journaling" (no other tag) -> no draft, tag only.
- classification includes "Poetry-Lyrics" (alone or combined with anything) -> no draft, tag only — earmarked for a separate future process.
- classification includes any of Essay, Fiction, Vignette, Premise, or Monologue, and Poetry-Lyrics is absent -> write a draft.

When a draft is warranted, write:
- title: a short, evocative suggested title for the card, in Carlos's own idiom where possible.
- summary: 2-4 sentences summarizing the unit.
- detailed_description: a fuller description of the unit's content, grounded in specific, verbatim-quotable language from the source text. Never reference or compare this unit to any other archive card, post, or source — describe only what is in front of you.
- open_questions: exactly five open questions a future reader or editor might ask about this material.

Do not produce a category, folder, or archive-placement field of any kind — that is decided separately, from data you do not have access to.

OUTPUT FORMAT
Respond in plain text only, using the exact delimiter below — no JSON, no markdown formatting, no extra commentary outside this block. Produce the block exactly once — do not restate, revise, or correct yourself partway through; work out your answer in your own thinking first, then write the block once.

For the unit provided:

===UID:<uid>===
classification: <tag[, tag, ...]> | none
reason: <reposted | filler>   [only include this line when classification is none]
quotes:
  <tag>: "<verbatim quote, single line, internal quote marks escaped as \\">"
  <tag>: "<verbatim quote, single line, internal quote marks escaped as \\">"
  [one line per non-none tag, omit this whole block when classification is none]
rationale: <one sentence explaining the classification>
title: <suggested title>
summary: <2-4 sentences>
detailed_description: <quote-grounded body>
open_questions:
  1. <question>
  2. <question>
  3. <question>
  4. <question>
  5. <question>
[omit everything from "title" through "open_questions" entirely when no draft is warranted per the table above]

Produce exactly one block for the unit you are given — never skip it, even if the answer is "none.\""""


def build_call(unit):
    user_text = f"UID: {unit['uid']}\nDATE: {unit['date']}\nUNIT TEXT:\n{unit['text']}"
    request = {
        "custom_id": f"unit_{unit['uid']}",
        "params": {
            "model": MODEL,
            "max_tokens": MAX_TOKENS,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "system": [{"type": "text", "text": SYSTEM_PROMPT}],
            "messages": [{"role": "user", "content": user_text}],
        },
    }
    manifest_entry = {
        "uid": unit["uid"], "corpus": unit["corpus"], "bucket": unit["bucket"],
        "word_count": unit["word_count"], "date": unit["date"],
        "hashtag_sample": unit.get("hashtag_sample", False),
    }
    return request, manifest_entry


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--population", default=None)
    ap.add_argument("--requests-out", default=None)
    ap.add_argument("--manifest-out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    population_path = Path(args.population) if args.population else DEFAULT_POPULATION
    requests_out = Path(args.requests_out) if args.requests_out else REQUESTS_PATH
    manifest_out = Path(args.manifest_out) if args.manifest_out else MANIFEST_PATH
    units = [json.loads(l) for l in population_path.open(encoding="utf-8")]

    requests, manifest = [], {}
    for unit in units:
        request, manifest_entry = build_call(unit)
        requests.append(request)
        manifest[request["custom_id"]] = manifest_entry

    print(f"Units read: {len(units)}")
    print(f"Calls built: {len(requests)}")
    print(f"Model: {MODEL}, max_tokens: {MAX_TOKENS}, effort: medium, thinking: adaptive")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    requests_out.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {requests_out}")
    print(f"Wrote {manifest_out}")


if __name__ == "__main__":
    main()

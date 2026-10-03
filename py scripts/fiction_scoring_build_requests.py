#!/usr/bin/env python3
"""Step 2 of the Fiction Scoring pass (vignette + character-concept buckets).

Reads fiction_scoring_population.json (built by
fiction_scoring_build_population.py) and treasuremap_requests.json (the
original classification pass's request payloads, which already carry full
post+comment source text per post_id — read-only, reused rather than
re-assembled), and builds one Batch API request per UNIQUE post_id in the
population.

Unlike essay-worthy (which already has a sunk-cost lighter scoring pass —
essay_worthy_summaries.json — and gets its detailed description from a
separate later draft pass), this pass does the full job in one call for
vignette/character-concept, since no work has been sunk here yet and
there's no reason to pay for two reads of the same source post: title,
category, one-line summary, the five 1-5 rubric scores (plot, characters,
setting, development, wit) each with a verbatim evidence quote, a full
detailed description, and five open questions. No composite score — Carlos
reviews the five numbers directly rather than a weighted/averaged figure.

This is Claude API's deliverable, meant to let Claude (the desktop/chat
review pass) decide how to integrate an entry into the archive — noticing
resemblances to other catalogued work, deciding placement — without having
to reopen the source post. So the record has to be detailed enough to
stand in for the source text, while staying strictly grounded in it: the
system prompt explicitly forbids referencing anything outside the single
source post given to the model (see the IMPORTANT note below). This is a
real risk, not a formality — a model shown a few-shot example that
cross-references other archive work will imitate that register even with
zero actual knowledge of the rest of the archive, which is why the worked
example below (adapted from the real, already-catalogued Barber.md) is
deliberately one with no cross-references in its source material.

Usage:
    ./fiction_scoring_build_requests.py             # build the full population
    ./fiction_scoring_build_requests.py --dry-run    # report counts, write nothing
    ./fiction_scoring_build_requests.py --sample 5   # only the first 5 unique posts

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

WORKING_FOLDER = Path("/Users/carlosdeleon/_Claude Working Folder")
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
TREASUREMAP_REQUESTS_PATH = ARCHIVE_DIR / "Excavation Tools" / "treasure_map" / "treasuremap_requests.json"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = OUT_DIR / "fiction_scoring_population.json"
REQUESTS_PATH = OUT_DIR / "fiction_scoring_requests.json"
MANIFEST_PATH = OUT_DIR / "fiction_scoring_manifest.json"

MODEL = models.SONNET

SYSTEM_PROMPT = """You are drafting catalogue entries for Carlos's personal creative archive, "Just The Ideas," from his own LiveJournal writing — posts and his own comments, already confirmed to belong to either the "vignette" or "character-concept" category from an earlier classification pass.

You are not making the final include/exclude or placement call — a human (working with Claude, reviewing in the archive's full context) does that afterward. Your job is to produce a single, complete record of this one entry, detailed enough that the reviewer can decide how it fits into the rest of the archive WITHOUT needing to reopen the source post. That means: score it on five independent axes, each with a one-sentence editorial justification; write a one-line summary, a full detailed description, and five open questions — all grounded strictly in the text you were given.

TITLE: a short, evocative title in the archive's established voice, e.g. "Nine Lives," "Barber," "The Weekend of the Darkness." No subtitle needed unless the piece genuinely has two working names.

CATEGORY: always "Fiction" for this pass.

SUMMARY (one sentence, one line, no line breaks): what the entry is actually about, in the archive's own catalogued-summary register — third person, names the specific premise, characters, or hook, not just the topic.

RUBRIC — score each entry 1-5 integer on each axis. These are five separate, unweighted scores — do not combine, average, or otherwise collapse them into a single number.

- Plot (1-5): Is there an actual sequence of events with cause and consequence — something happens, and something follows from it — as opposed to a static description or a list of unconnected moments? 5 = a clear, developed sequence of events; 1 = no discernible plot, purely descriptive or static.
- Characters (1-5): Are there distinct people rendered with specific, individuating detail — dialogue, behavior, a particular trait — rather than interchangeable or unnamed figures? 5 = one or more characters vividly individuated; 1 = no real characters, just the narrator's undifferentiated account.
- Setting (1-5): Is there a specific, sensorily rendered place — physical detail, atmosphere, a sense of where this is happening — rather than an unspecified backdrop? 5 = vividly, specifically rendered place; 1 = no real setting, could be happening anywhere.
- Development (1-5): Regardless of how plot/characters/setting individually score, is there significant exploration and depth to whichever of those elements the piece does have — extended attention, complication, follow-through — rather than a single flat mention? 5 = sustained, layered development; 1 = barely gestured at, one line and done.
- Wit (1-5): Is there punchy, arresting, or quotable language — a turn of phrase, an image, a line that would stand on its own if extracted? 5 = genuinely memorable, quotable language present; 1 = flat, functional prose with nothing that stands out.

JUSTIFICATION: for each of the five scores above, write one sentence explaining the editorial reasoning behind the number — not a quote, an actual judgment. Say what's there or missing and why it earns that score, e.g. "There's some action, but the piece is static without a real direction" or "The reveal-then-wrong-guess pattern escalates cleanly across several beats and lands on a genuine structural payoff." The detailed description below already carries the verbatim quotes; this field's job is analysis, not citation.

DETAILED_DESCRIPTION (one continuous line, no embedded line breaks, may run long): unpack the actual content — what happens, who's involved, how it's structured, any distinctive language or imagery worth preserving verbatim. Quote the source directly and often — this description is meant to substitute for the source text, not just gesture at it. Do NOT open with a "Source material" line, a date, or any other provenance/citation text — that is added separately from data you don't have access to. Start directly with the content itself. Never alter the source's exact wording, grammar, or spelling when quoting — including changing verb tense, dropping a word, or fixing article agreement (a/an) to make the quote fit your sentence grammatically. If a quote doesn't fit cleanly, restructure your own sentence around it instead of adjusting the quote. Preserve the source's typos and grammatical errors verbatim; do not silently correct them.

OPEN_QUESTIONS: exactly five, each a genuine, unresolved structural or creative choice that THIS PIECE ITSELF raises — not rhetorical throat-clearing, not something with an obvious answer already in the text.

IMPORTANT: You have access to only this one source post. Do not reference, compare against, or speculate about any other piece of writing, any recurring theme or motif, or anything outside the text given to you, even if you suspect a connection exists — you have no visibility into the rest of the archive, and any such comparison would be fabricated. This applies to every field, not just the open questions: the detailed description must not claim resemblance to other work either. Restrict every score, justification, description, and question to what is actually present in this text.

OUTPUT FORMAT
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside this block. Every field must be on its own single line (no embedded line breaks anywhere, including in the description and each question):

===ENTRY:<post_id>===
title: <short title>
category: Fiction
summary: <one sentence, one line>
plot: <1-5>
plot_justification: <one-sentence editorial reasoning, no quotes>
characters: <1-5>
characters_justification: <one-sentence editorial reasoning, no quotes>
setting: <1-5>
setting_justification: <one-sentence editorial reasoning, no quotes>
development: <1-5>
development_justification: <one-sentence editorial reasoning, no quotes>
wit: <1-5>
wit_justification: <one-sentence editorial reasoning, no quotes>
detailed_description: <one continuous line, may be long, no provenance/source line — content only>
open_question_1: <question>
open_question_2: <question>
open_question_3: <question>
open_question_4: <question>
open_question_5: <question>

Produce exactly one block for the post you are given. If eligible comments are bundled alongside the post, treat the whole bundle as one entry — do not produce separate blocks per comment.

--- WORKED EXAMPLE (target format and depth — for reference only; this is not the source you are scoring) ---

Source material for this example: a scripted comedy sketch. A barber tells a client mid-haircut that his supposedly-dead mother isn't actually dead, and the client "confirms" each escalating reveal with confident, wrong guesses, until the barber turns the client's own certainty back on him with a final line. An earlier draft of the same sketch reworked the premise: there, the client's own guesses about his mother escalate (she was a spy, she had a secret second child, she was given a space station), until the barber — now named Jamie, addressing a client named Alex — states plainly that she is Alex's mother, and that she transitioned: "I was born in a body that didn't feel like mine, and so I had to go make changes to my body to match who I was." The polished version keeps the same call-and-response structure but drops that explicit reveal in favor of ambiguity, ending instead on the client's own empty confidence turned back on him: "Actually about your husband. It's complicated but—" cut off by the barber's "I knew it!"

===ENTRY:example===
title: Barber
category: Fiction
summary: A barber tells a client, mid-haircut, an escalating series of revelations about his supposedly-dead mother, each one confidently but wrongly "confirmed" by the client, until the barber turns the client's own empty certainty back on him with a final line.
plot: 4
plot_justification: The reveal-then-wrong-guess pattern escalates cleanly across several beats and lands on a genuine structural payoff, though it's one compressed scene rather than a longer plotted arc.
characters: 3
characters_justification: The two-person call-and-response defines both figures functionally, but mostly through the same repeated comic beat rather than varied, individuating detail.
setting: 1
setting_justification: The barbershop is named but never rendered — no physical detail grounds the scene anywhere specific.
development: 4
development_justification: The premise gets real depth across two drafts, including a fully worked-out explicit alternate reveal, not just a single pass at the idea.
wit: 5
wit_justification: The inverted closing line is a genuinely quotable, planned punchline, not incidental humor.
detailed_description: The client asks for a "weird haircut," which the barber points out is, specifically, his own mother's haircut — the mother the client understood to be dead. The barber corrects him: "it's complicated," she isn't really dead. What follows is a call-and-response engine: each reveal from the barber ("that wasn't your real mother," "she simply had things to figure out") gets an immediate, confident, wrong "confirmation" from the client ("I knew it. I thought the dead body looked like an imposter"; a spy theory; a 30-year mission), each shot down in turn, until the client pivots to a new confession about his own life ("Actually about your husband. It's complicated but—") and the barber cuts him off with his own line, "I knew it!", inverting the dynamic onto himself. An earlier draft of the same premise names the characters Jamie and Alex and gives the reveal an explicit answer: Jamie is Alex's mother, and states directly that she transitioned — "I was born in a body that didn't feel like mine, and so I had to go make changes to my body to match who I was" — an answer the polished version drops in favor of ambiguity.
open_question_1: Given the earlier draft supplies a direct answer (the mother transitioned and is, in fact, the barber the client is now sitting in front of), is that the version worth restoring as the sketch's true reveal, or does the later, more polished draft intentionally withhold it for a reason worth preserving?
open_question_2: The ending pivots to "your husband" — whose husband is this: the client's, revealing something new about the client's own life, or a reference back to the barber's family? The pronoun is ambiguous in the current draft and worth locking down.
open_question_3: Is the father's line ("accepted your mother in a way others couldn't, but that wasn't enough") meant to imply the mother left because of something about him, something about herself, or something external to the marriage entirely?
open_question_4: Does the client ever find out he's wrong about anything, or is the sketch's integrity built on him never once being right, all the way to the final line?
open_question_5: Is the haircut itself ever actually given on-page — does the sketch end mid-conversation with the cut unfinished, or does the "I knew it!" button land as the literal last line with no closing image?
--- END WORKED EXAMPLE ---

Now produce ===ENTRY:<post_id>=== for the actual post_id given to you below, following this exact format and depth."""


def load_population():
    population = json.loads(POPULATION_PATH.read_text(encoding="utf-8"))
    by_post = {}
    for r in population:
        by_post.setdefault(r["post_id"], []).append(r)
    return by_post


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument("--sample", type=int, default=None, help="only build the first N unique posts")
    args = ap.parse_args()

    by_post = load_population()
    unique_post_ids = sorted(by_post.keys())
    if args.sample:
        unique_post_ids = unique_post_ids[: args.sample]

    treasuremap_requests = json.loads(TREASUREMAP_REQUESTS_PATH.read_text(encoding="utf-8"))
    text_by_custom_id = {r["custom_id"]: r["params"]["messages"][0]["content"] for r in treasuremap_requests}

    requests = []
    manifest = {}
    missing_source = []

    for post_id in unique_post_ids:
        custom_id = f"post_{post_id}"
        source_text = text_by_custom_id.get(custom_id)
        if source_text is None:
            missing_source.append(post_id)
            continue

        request = {
            "custom_id": custom_id,
            "params": {
                "model": MODEL,
                "max_tokens": 8192,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium"},
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": source_text}],
            },
        }
        requests.append(request)
        manifest[custom_id] = {
            "post_id": post_id,
            "population_records": by_post[post_id],
        }

    print(f"Unique post_ids in population: {len(unique_post_ids)}")
    print(f"Requests built: {len(requests)}")
    print(f"Missing source text (not found in treasuremap_requests.json): {len(missing_source)}")
    if missing_source:
        print("First few missing:", missing_source[:10])

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REQUESTS_PATH.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {REQUESTS_PATH}")
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

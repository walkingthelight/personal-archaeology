#!/usr/bin/env python3
"""Step 2 of the Essay Draft pass.

Reads essay_draft_population.json (built by essay_draft_build_population.py)
and treasuremap_requests.json (read-only, reused for already-assembled
post+comment source text per post_id) and builds one Batch API request per
unique post_id.

Unlike the fiction pass, essays already have scores from essay_scoring —
this call's job is narrower: title, one-line summary, detailed description,
five open questions. Deliberately NOT given the existing scored metadata
(composite score, shape, essay_scoring's own summary) as head-start
context, despite that being the original brief's design (§6c) — the model
reads the full source post either way, which already makes it as capable
of a fresh title/summary as a second pass would be (established during the
fiction pass), and handing it someone else's prior summary risks anchoring
its "independent" read on that summary's framing instead of the source
itself — working against the same grounded-in-source-only principle this
whole pipeline enforces everywhere else. The pre-computed metadata is still
carried through into the final output by essay_draft_build_index.py for
reference; it's just not shown to the model.

No cache_control on the system prompt: the fiction-scoring full run showed
0% cache-read hits across parallel-dispatched Batch API requests even at
small scale, so paying the write premium bought nothing. Plain string
system field instead.

Usage:
    ./essay_draft_build_requests.py             # build the full population
    ./essay_draft_build_requests.py --dry-run    # report counts, write nothing
    ./essay_draft_build_requests.py --sample 5   # only the first 5 unique posts
    ./essay_draft_build_requests.py --population essay_draft_queue_orphans.json --tag orphans_2026-10-03
        # a follow-up round: build from another population file and write
        # essay_draft_{requests,manifest}_<tag>.json instead of the originals (never overwritten
        # when --tag is given). Run it with the runner's file overrides:
        #   pa_batch.py essay_draft submit --requests essay_draft_requests_<tag>.json
        #       --state essay_draft_batch_state_<tag>.json --manifest essay_draft_manifest_<tag>.json
        #       --parsed essay_draft_parsed_<tag>.json

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models, paths  # noqa: E402

WORKING_FOLDER = paths.WORKING_FOLDER
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
TREASUREMAP_REQUESTS_PATH = ARCHIVE_DIR / "Excavation Tools" / "treasure_map" / "treasuremap_requests.json"

OUT_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = OUT_DIR / "essay_draft_population.json"
REQUESTS_PATH = OUT_DIR / "essay_draft_requests.json"
MANIFEST_PATH = OUT_DIR / "essay_draft_manifest.json"

MODEL = models.SONNET

SYSTEM_PROMPT = """You are drafting catalogue entries for Carlos's personal creative archive, "Just The Ideas," from his own LiveJournal writing — posts and his own comments, already confirmed to belong to the "essay-worthy" category from an earlier classification pass.

You are not making the final include/exclude or placement call — a human (working with Claude, reviewing in the archive's full context) does that afterward. Your job is to produce a single, complete record of this one entry, detailed enough that the reviewer can decide how it fits into the rest of the archive WITHOUT needing to reopen the source post: a title, a one-line summary, a full detailed description, and five open questions — all grounded strictly in the text you were given.

TITLE: a short, evocative title in the archive's established voice, matching the pattern of titles like "Google Glass and the Diffuse Surveillance State," "Baseball and the Architecture of Trust," "A Moment Wrapped in a Movie (On the Sublime in Ratatouille)" — either naming the core insight directly, or "On [subject]" alongside a distinct hook.

SUMMARY (one sentence, one line, no line breaks): what the essay actually argues, in the archive's own catalogued-summary register — third person, names the specific thesis or claim, not just the topic.

DETAILED_DESCRIPTION (one continuous line, no embedded line breaks, may run long): unpack the essay's actual argument — its opening move, how it develops, the specific claims and turns of reasoning, and any distinctive language worth preserving verbatim. Quote the source directly and often — this description is meant to substitute for the source text, not just gesture at it. Do NOT open with a "Source material" line, a date, or any other provenance/citation text — that is added separately from data you don't have access to. Start directly with the content itself. Never alter the source's exact wording, grammar, or spelling when quoting — including changing verb tense, dropping a word, or fixing article agreement (a/an) to make the quote fit your sentence grammatically. If a quote doesn't fit cleanly, restructure your own sentence around it instead of adjusting the quote. Preserve the source's typos and grammatical errors verbatim; do not silently correct them.

OPEN_QUESTIONS: exactly five, each a genuine, unresolved structural or intellectual choice that THIS ESSAY ITSELF raises — not rhetorical throat-clearing, not something with an obvious answer already in the text.

IMPORTANT: You have access to only this one source post. Do not reference, compare against, or speculate about any other piece of writing, any recurring theme or motif, or anything outside the text given to you, even if you suspect a connection exists — you have no visibility into the rest of the archive, and any such comparison would be fabricated. This applies to every field, not just the open questions. Restrict every claim, quote, description, and question to what is actually present in this text.

OUTPUT FORMAT
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside this block. Every field must be on its own single line (no embedded line breaks anywhere, including in the description and each question):

===ENTRY:<post_id>===
title: <short title>
summary: <one sentence, one line>
detailed_description: <one continuous line, may be long, no provenance/source line — content only>
open_question_1: <question>
open_question_2: <question>
open_question_3: <question>
open_question_4: <question>
open_question_5: <question>

Produce exactly one block for the post you are given. If eligible comments are bundled alongside the post, treat the whole bundle as one entry — do not produce separate blocks per comment.

--- WORKED EXAMPLE (target format and depth — for reference only; this is not the source you are scoring) ---

Source material for this example: a LiveJournal post arguing that Google Glass draws outsized fear about surveillance while society's actual, much larger surveillance apparatus goes largely unresisted, because unlike Glass it has no single visible "Big Brother" to organize opposition against — drawing on a "Brave New World, not 1984" framing, a comparison to street photographer Vivian Maier, and the author's own incidental-photography project as a complicating personal stake.

===ENTRY:example===
title: Google Glass and the Diffuse Surveillance State
summary: An essay arguing that Google Glass draws outsized fear about surveillance while a far larger, diffuse surveillance apparatus goes largely unresisted, precisely because it has no single "Big Brother" villain to organize opposition against.
detailed_description: Carlos hopes Google Glass sparks a broader conversation about surveillance, while predicting he'll be disappointed. He distinguishes between an individual photographing strangers for prurient interest and institutional tracking (corporate purchase-prediction, government keyword-monitoring "to protect the state"), then asks whether that distinction should actually matter as much as it does in popular reaction — if Google Glass provokes this much fear, shouldn't an equivalent reaction exist toward the larger surveillance state? He cites a contemporary argument that society's operative dystopia is "Brave New World," not "1984" — control through diffuse, voluntary pleasure-seeking rather than centralized totalitarian command — and argues this makes surveillance harder to resist precisely because no single "Big Brother" villain exists to organize opposition against. He situates Google Glass within a longer history of street photography (citing Chicago's Vivian Maier), arguing the unease specifically attaches to the relationship implied by wearable tech — the Glass wearer lacks a street photographer's implied documentary "gravitas and neutrality" — even as Carlos's own interest in incidental documentation (his own "#tbt project") complicates his ability to fully condemn candid, ambient photography as inherently invasive.
open_question_1: Does the essay resolve its own central tension? Carlos identifies the disproportionate reaction to Google Glass versus larger surveillance infrastructure as a puzzle, but doesn't fully explain why the disproportion exists beyond noting it — is there a fuller psychological or sociological explanation worth developing?
open_question_2: The street photography defense: Carlos raises Vivian Maier and documentary photography tradition as complicating the "Google Glass is uniquely invasive" argument — does this comparison actually hold, given Maier's photography wasn't real-time, searchable, or networked the way Glass-captured images could be?
open_question_3: A decade of hindsight: written before Google Glass's commercial failure and before the much larger surveillance-technology conversations of the following decade, how does this essay's core argument hold up against what's actually happened since?
open_question_4: The personal documentation angle: Carlos's own "#tbt project" is offered as a complicating personal stake in the argument — is more context available on what that project was, and does it belong as a fuller case study within this essay?
open_question_5: "1984" vs "Brave New World" as competing surveillance models: this framing, borrowed from an unnamed article, is used as a key structural device — would the essay be strengthened by more directly crediting and engaging that source, given how much interpretive weight it's carrying?
--- END WORKED EXAMPLE ---

Now produce ===ENTRY:<post_id>=== for the actual post_id given to you below, following this exact format and depth."""


def load_population(population_path=POPULATION_PATH):
    population = json.loads(population_path.read_text(encoding="utf-8"))
    by_post = {}
    for r in population:
        by_post.setdefault(r["post_id"], []).append(r)
    return by_post


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument("--sample", type=int, default=None, help="only build the first N unique posts")
    ap.add_argument("--population", type=Path, default=POPULATION_PATH,
                    help="population file (default essay_draft_population.json; a bare name is read from Archive Index/)")
    ap.add_argument("--tag", help="write essay_draft_requests_<tag>.json / essay_draft_manifest_<tag>.json "
                                  "instead of the originals, and refuse to overwrite them")
    args = ap.parse_args()

    population_path = args.population if args.population.is_absolute() else OUT_DIR / args.population
    requests_path, manifest_path = REQUESTS_PATH, MANIFEST_PATH
    if args.tag:
        requests_path = OUT_DIR / f"essay_draft_requests_{args.tag}.json"
        manifest_path = OUT_DIR / f"essay_draft_manifest_{args.tag}.json"
    by_post = load_population(population_path)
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

    if args.tag:
        for p in (requests_path, manifest_path):
            if p.exists():
                raise SystemExit(f"Refusing to overwrite {p} (choose another --tag).")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    requests_path.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {requests_path}")
    print(f"Wrote {manifest_path}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Step 2 of the Draft+Tag Combined (DTC) pass.

Merges drafting + scoring + tagging into ONE call per entry — same "don't
pay for two reads of the same source when nothing's sunk yet" logic that
originally justified fiction_scoring's merged design (see
project_jti_batch_drafting_pipeline memory), now extended to the
LiveJournal backlog and all of DayOne, where nothing is sunk either.

Three tracks (assigned per-entry by dtc_build_population.py, by treasure-map
bucket):
- fiction_full (vignette, character-concept): draft + the existing 5-axis
  fiction rubric (plot/characters/setting/development/wit) + tag. Fiction
  top-level, shape forced null.
- essay_full (essay-worthy): draft + a FRESH 3-score rubric
  (coherence/completeness/clarity, same wording as essay_scoring_build_
  requests.py) + tag. Essays top-level, shape applies.
- reduced (premise, story-idea): draft only, no scoring axis at all
  (Carlos's explicit call — no rubric exists for these content types).
  Fiction top-level (these buckets rank above essay-worthy in the
  treasure-map's own bucket-priority scheme — see treasuremap_build_
  index.py), shape forced null.

Every lesson learned from the catalog-card tagging pass (JTI_Entry_
Tagging_Project_Brief.md §8.5/§8.7) is baked in from the start rather than
discovered again the hard way:
- lineage AND candidate slots use "|", never comma (a real title or
  category name can itself contain a comma).
- motif_candidate_1..5 / person_candidate_1..8 are indexed fields, not a
  single free-form list (semicolon/parenthesis delimiter collisions).
- category enum is "|"-joined for the same reason (e.g. the real subfolder
  "Family, Grief & Memory" has its own embedded comma).
- category/shape/status/provenance AND motifs are all validated against
  real enums/shape in tag_fetch_results.py-equivalent logic downstream
  (motifs-shape validation was only added after the fact last time).
- provenance is NOT asked of the model at all — it's already known
  deterministically from which source file this entry came from (same
  "don't ask the model to guess what's already known" principle as
  provenance-line injection in every prior drafting pass).
- custom_id is source-prefixed and collision-free by construction (the
  418-post_id fiction/essay cross-collection collision from the tagging
  pass doesn't apply here, but the same discipline is kept anyway).
- max_tokens is generous (12000) from the start — the original tagging
  pass's 2048 truncated 26 responses just from person_candidate slots
  alone; this call produces far more output per entry.
- No cache_control — measured 0% cache-read hits across parallel-
  dispatched Batch API requests in this pipeline before, twice.

Reference lists (motif vocabulary, persons index) are loaded live from the
CURRENT tags_index.json / persons_index.json — the mature 186-term
vocabulary and 9-person index from the catalog-card pass, not the original
7-10 term seed. Lineage title lists are Fiction- or Essays-branch-scoped
(same cost-scoping rationale as the tagging pass: a full corpus-wide list
would be paid on every one of 4,262 requests with zero cache reuse).

Usage:
    ./dtc_build_requests.py             # build the full population
    ./dtc_build_requests.py --dry-run   # report counts, write nothing
    ./dtc_build_requests.py --sample 5  # only the first 5 population records

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

WORKING_FOLDER = Path("/Users/carlosdeleon/_Claude Working Folder")
ARCHIVE_DIR = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
IDEAS_DIR = ARCHIVE_DIR / "Catalog"

BATCHING_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = BATCHING_DIR / "dtc_population.json"
REQUESTS_PATH = BATCHING_DIR / "dtc_requests.json"
MANIFEST_PATH = BATCHING_DIR / "dtc_manifest.json"
TAGS_INDEX_PATH = BATCHING_DIR / "tags_index.json"
PERSONS_INDEX_PATH = BATCHING_DIR / "persons_index.json"

MODEL = models.SONNET
MAX_TOKENS = 12000

STATUS_VALUES = ["standalone", "superseded-by:<filename>", "flagged-for-review", "cross-ref-pending"]

PERSON_DISAMBIGUATION_NOTE = (
    "A bare \"Bryan\" or \"Brian\" with no surname or other disambiguating "
    "detail is genuinely ambiguous between two different known people "
    "(p_bryan_vanderhoof and p_brian_midkiff) — do not guess; route it to "
    "person_candidates instead with a context snippet, and do not assign "
    "either canonical ID."
)


def load_motif_vocab():
    tags_index = json.loads(TAGS_INDEX_PATH.read_text(encoding="utf-8"))
    terms = set()
    for v in tags_index.values():
        terms.update(v.get("motifs", []))
    return sorted(terms)


def load_persons():
    return json.loads(PERSONS_INDEX_PATH.read_text(encoding="utf-8"))


def real_subfolders(top_level):
    top_dir = IDEAS_DIR / top_level
    return sorted(p.name for p in top_dir.iterdir() if p.is_dir())


def md_titles_by_top_level():
    out = {}
    for top_level in ("Fiction", "Essays"):
        top_dir = IDEAS_DIR / top_level
        out[top_level] = sorted(p.stem for sub in top_dir.iterdir() if sub.is_dir() for p in sub.glob("*.md"))
    return out


TAGGING_BLOCK_TEMPLATE = """
REFERENCE LISTS FOR TAGGING (current as of this call)
Known motif vocabulary: {motif_vocab}
Known persons (canonical ID: aliases): {persons_list}
{disambiguation_note}
Existing catalog titles in this entry's branch, for lineage matching: {lineage_titles}

TAGGING AXES (in addition to the drafting fields above)
- category — one of: {category_enum}
- quality (separate from any rubric above, a 3D system used consistently across the whole tag index): quality_structure, quality_developed, quality_wit, each 1-5.
{shape_line}- motifs — match against the known motif vocabulary above first, semantically not just by exact string. Only propose a new motif candidate if nothing on the list genuinely fits. Do not invent a tag that's a near-synonym of one already listed. A motif is always a short lowercase-hyphenated term (like the examples in the vocabulary list) — never a sentence, a title, or a person's name.
- lineage — filenames from the existing-titles list above that this entry is genuinely, specifically related to (shared premise, explicit callback, same character/world). Not "similar genre" — a real, specific connection you could justify in one sentence.
- status — one of: {status_values}. Default to standalone unless something in the entry itself signals otherwise.
- persons — match named real people against the known-persons list above, by alias, semantically. {disambiguation_note}

CANDIDATE ROUTING
Anything that doesn't match the known motif or persons lists becomes a candidate, not a tag — never silently added as if canonical. Use the indexed candidate fields below (up to 5 motif candidates, up to 8 person candidates) — leave any unused slot as "none". For motif candidates, give your proposed term and nothing else. For person candidates, give the name exactly as written, then a pipe character "|", then a short context snippet (the sentence it appears in, trimmed) — do not use commas, semicolons, or parentheses to structure the line, only the one pipe character.

GROUNDING
Every motif or lineage claim must be traceable to something specific in this entry's own text — not genre-level resemblance. You have access to only this one entry's text plus the reference lists above — you have no visibility into the rest of the archive beyond the lineage candidate list provided.
"""

TAGGING_OUTPUT_FIELDS = """category: <value>
quality_structure: <1-5>
quality_developed: <1-5>
quality_wit: <1-5>
{shape_output_line}motifs: <comma-separated list, or none>
lineage: <pipe-separated filenames, or none>
status: <value>
persons: <comma-separated canonical IDs, or none>
motif_candidate_1: <term, or none>
motif_candidate_2: <term, or none>
motif_candidate_3: <term, or none>
motif_candidate_4: <term, or none>
motif_candidate_5: <term, or none>
person_candidate_1: <name_as_written> | <context snippet>, or none
person_candidate_2: <name_as_written> | <context snippet>, or none
person_candidate_3: <name_as_written> | <context snippet>, or none
person_candidate_4: <name_as_written> | <context snippet>, or none
person_candidate_5: <name_as_written> | <context snippet>, or none
person_candidate_6: <name_as_written> | <context snippet>, or none
person_candidate_7: <name_as_written> | <context snippet>, or none
person_candidate_8: <name_as_written> | <context snippet>, or none"""


FICTION_FULL_TEMPLATE = """You are drafting catalogue entries for Carlos's personal creative archive, "Just The Ideas," from his own writing (LiveJournal or Day One), already confirmed to belong to either the "vignette" or "character-concept" category from an earlier classification pass. You are ALSO tagging the same entry across a separate set of metadata axes, in the same pass, since you have to read the full text either way.

You are not making the final include/exclude or placement call — a human reviews afterward. Your job is to produce a single, complete record of this one entry: score it on five independent axes, each with a one-sentence editorial justification; write a title, one-line summary, a full detailed description, and five open questions — all grounded strictly in the text you were given — and separately tag it per the reference lists below.

TITLE: a short, evocative title in the archive's established voice, e.g. "Nine Lives," "Barber," "The Weekend of the Darkness." No subtitle needed unless the piece genuinely has two working names.

SUMMARY (one sentence, one line, no line breaks): what the entry is actually about, in the archive's own catalogued-summary register — third person, names the specific premise, characters, or hook, not just the topic.

RUBRIC — score each entry 1-5 integer on each axis. These are five separate, unweighted scores — do not combine, average, or otherwise collapse them into a single number.
- Plot (1-5): Is there an actual sequence of events with cause and consequence — something happens, and something follows from it — as opposed to a static description or a list of unconnected moments? 5 = a clear, developed sequence of events; 1 = no discernible plot, purely descriptive or static.
- Characters (1-5): Are there distinct people rendered with specific, individuating detail — dialogue, behavior, a particular trait — rather than interchangeable or unnamed figures? 5 = one or more characters vividly individuated; 1 = no real characters, just the narrator's undifferentiated account.
- Setting (1-5): Is there a specific, sensorily rendered place — physical detail, atmosphere, a sense of where this is happening — rather than an unspecified backdrop? 5 = vividly, specifically rendered place; 1 = no real setting, could be happening anywhere.
- Development (1-5): Regardless of how plot/characters/setting individually score, is there significant exploration and depth to whichever of those elements the piece does have — extended attention, complication, follow-through — rather than a single flat mention? 5 = sustained, layered development; 1 = barely gestured at, one line and done.
- Wit (1-5): Is there punchy, arresting, or quotable language — a turn of phrase, an image, a line that would stand on its own if extracted? 5 = genuinely memorable, quotable language present; 1 = flat, functional prose with nothing that stands out.

JUSTIFICATION: for each of the five scores above, write one sentence explaining the editorial reasoning behind the number — not a quote, an actual judgment.

DETAILED_DESCRIPTION (one continuous line, no embedded line breaks, may run long): unpack the actual content — what happens, who's involved, how it's structured, any distinctive language or imagery worth preserving verbatim. Quote the source directly and often. Do NOT open with a "Source material" line, a date, or any other provenance/citation text — that is added separately from data you don't have access to. Never alter the source's exact wording, grammar, or spelling when quoting.

OPEN_QUESTIONS: exactly five, each a genuine, unresolved structural or creative choice that THIS PIECE ITSELF raises.

IMPORTANT: You have access to only this one source entry (for the drafting fields above). Do not reference, compare against, or speculate about any other piece of writing, any recurring theme or motif, or anything outside the text given to you, even if you suspect a connection exists — you have no visibility into the rest of the archive for these fields. This applies to every drafting field, not just the open questions.
{tagging_block}
OUTPUT FORMAT
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside this block. Every field must be on its own single line (no embedded line breaks):

===ENTRY:<id>===
title: <short title>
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
detailed_description: <one continuous line, may be long, no provenance/source line>
open_question_1: <question>
open_question_2: <question>
open_question_3: <question>
open_question_4: <question>
open_question_5: <question>
{tagging_output}

Produce exactly one block for the entry you are given."""


ESSAY_FULL_TEMPLATE = """You are drafting catalogue entries for Carlos's personal creative archive, "Just The Ideas," from his own writing (LiveJournal or Day One), already confirmed to belong to the "essay-worthy" category from an earlier classification pass. You are ALSO tagging the same entry across a separate set of metadata axes, in the same pass, since you have to read the full text either way.

You are not making the final include/exclude call yourself. Your job is to produce a single, complete record: score it on three axes, write a title, summary, detailed description, and five open questions — all grounded strictly in the text you were given — and separately tag it per the reference lists below.

TITLE: a short, evocative title in the archive's established voice. Titles in this archive tend to either name the core insight directly, or frame the piece as "On [subject]" alongside a distinct hook — e.g. "The Way to Quit Being Ashamed," "Powerleveling (On Earned vs. Purchased Status)."

SUMMARY (one sentence, one line, no line breaks): what the entry is actually about and, if there is one, its core thesis or insight — third person, names the actual argument being made, not just the topic.

RUBRIC — score each entry 1-5 integer on each axis:
- Coherence (1-5): Does the entry hang together as one sustained line of thought, or does it wander, contradict itself, or read as several unrelated fragments stapled together? 5 = tightly unified around a single through-line; 1 = disconnected/rambling.
- Completeness (1-5): Does the entry actually arrive somewhere — a landed insight, a closed argument, a resolved image — or does it trail off, stop mid-thought, or just restate the premise without developing it? 5 = fully resolved; 1 = abandoned or purely a setup with no payoff.
- Clarity of POV (1-5): Is there an actual argued thesis or point of view being expressed — a specific claim about how something is or should be understood? 5 = sharp, specific, arguable thesis; 1 = no discernible point being made, just narration or venting.

DETAILED_DESCRIPTION (one continuous line, no embedded line breaks, may run long): unpack the actual content and argument, quoting the source directly and often. Do NOT open with a "Source material" line, a date, or any other provenance/citation text. Never alter the source's exact wording, grammar, or spelling when quoting.

OPEN_QUESTIONS: exactly five, each a genuine, unresolved structural or creative choice that THIS PIECE ITSELF raises.

IMPORTANT: You have access to only this one source entry (for the drafting fields above). Do not reference, compare against, or speculate about any other piece of writing, or anything outside the text given to you — you have no visibility into the rest of the archive for these fields.
{tagging_block}
OUTPUT FORMAT
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside this block. Every field must be on its own single line (no embedded line breaks):

===ENTRY:<id>===
title: <short title>
summary: <one sentence, one line>
coherence: <1-5>
completeness: <1-5>
clarity: <1-5>
detailed_description: <one continuous line, may be long, no provenance/source line>
open_question_1: <question>
open_question_2: <question>
open_question_3: <question>
open_question_4: <question>
open_question_5: <question>
{tagging_output}

Produce exactly one block for the entry you are given."""


REDUCED_TEMPLATE = """You are drafting catalogue entries for Carlos's personal creative archive, "Just The Ideas," from his own writing (LiveJournal or Day One), already confirmed to belong to either the "premise" or "story-idea" category from an earlier classification pass — a bare or lightly-developed story idea, not a fully worked scene. You are ALSO tagging the same entry across a separate set of metadata axes, in the same pass.

You are not making the final include/exclude call yourself, and you are NOT scoring this entry on any rubric — premise/story-idea material doesn't have an established scoring axis, unlike vignette/character-concept or essay-worthy material. Just draft it: title, summary, detailed description, and open questions.

TITLE: a short, evocative title in the archive's established voice.

SUMMARY (one sentence, one line, no line breaks): what the idea actually is — third person, names the specific premise or hook, not just the topic.

DETAILED_DESCRIPTION (one continuous line, no embedded line breaks, may run long): unpack the actual idea as given — quote the source directly where useful. Do NOT open with a "Source material" line, a date, or any other provenance/citation text. Never alter the source's exact wording, grammar, or spelling when quoting. If the source material is genuinely thin (a single line or two), it's fine for this field to be short too — do not pad or invent development that isn't there.

OPEN_QUESTIONS: exactly five, each a genuine, unresolved creative choice this bare idea raises (what would need to be decided to develop it further).

IMPORTANT: You have access to only this one source entry (for the drafting fields above). Do not reference, compare against, or speculate about any other piece of writing, or anything outside the text given to you.
{tagging_block}
OUTPUT FORMAT
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside this block. Every field must be on its own single line (no embedded line breaks):

===ENTRY:<id>===
title: <short title>
summary: <one sentence, one line>
detailed_description: <one continuous line, may be long, no provenance/source line>
open_question_1: <question>
open_question_2: <question>
open_question_3: <question>
open_question_4: <question>
open_question_5: <question>
{tagging_output}

Produce exactly one block for the entry you are given."""


def build_tagging_block(top_level, is_essay_track, persons, motif_vocab, lineage_titles):
    persons_list = " | ".join(
        f"{pid}: {', '.join(info['aliases'])} ({info['relationship']})" for pid, info in persons.items()
    )
    category_enum = " | ".join(f"{top_level}: {s}" for s in real_subfolders(top_level))
    shape_line = (
        "- shape (essays only): single-thesis-essay / day-narrative / quote-heavy / meme-or-qa-format / punditry / other.\n"
        if is_essay_track
        else ""
    )
    return TAGGING_BLOCK_TEMPLATE.format(
        motif_vocab=", ".join(motif_vocab),
        persons_list=persons_list,
        disambiguation_note=PERSON_DISAMBIGUATION_NOTE,
        lineage_titles=" | ".join(lineage_titles) if lineage_titles else "(none)",
        category_enum=category_enum,
        status_values=", ".join(STATUS_VALUES),
        shape_line=shape_line,
    )


def build_tagging_output(is_essay_track):
    shape_output_line = "shape: <value>\n" if is_essay_track else ""
    return TAGGING_OUTPUT_FIELDS.format(shape_output_line=shape_output_line)


def build_system_prompt(track, top_level, lineage_titles, persons, motif_vocab):
    is_essay_track = track == "essay_full"
    tagging_block = build_tagging_block(top_level, is_essay_track, persons, motif_vocab, lineage_titles)
    tagging_output = build_tagging_output(is_essay_track)

    if track == "fiction_full":
        template = FICTION_FULL_TEMPLATE
    elif track == "essay_full":
        template = ESSAY_FULL_TEMPLATE
    else:
        template = REDUCED_TEMPLATE

    return template.format(tagging_block=tagging_block, tagging_output=tagging_output)


def custom_id_for(rec):
    if rec["source"] == "livejournal":
        return f"dtc_lj_{rec['key']}"
    digest = hashlib.sha1(str(rec["key"]).encode("utf-8")).hexdigest()[:16]
    return f"dtc_dayone_{digest}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument("--sample", type=int, default=None, help="only build the first N population records")
    args = ap.parse_args()

    population = json.loads(POPULATION_PATH.read_text(encoding="utf-8"))
    if args.sample:
        population = population[: args.sample]

    motif_vocab = load_motif_vocab()
    persons = load_persons()
    md_titles = md_titles_by_top_level()

    requests = []
    manifest = {}

    for rec in population:
        track = rec["track"]
        top_level = "Essays" if track == "essay_full" else "Fiction"
        lineage_titles = md_titles[top_level]

        system_prompt = build_system_prompt(track, top_level, lineage_titles, persons, motif_vocab)
        custom_id = custom_id_for(rec)

        request = {
            "custom_id": custom_id,
            "params": {
                "model": MODEL,
                "max_tokens": MAX_TOKENS,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium"},
                "system": system_prompt,
                "messages": [{"role": "user", "content": rec["text"]}],
            },
        }
        requests.append(request)
        manifest[custom_id] = {
            "source": rec["source"],
            "key": rec["key"],
            "bucket": rec["bucket"],
            "track": track,
            "top_level": top_level,
            "date": rec.get("date"),
        }

    print(f"Population records: {len(population)}")
    print(f"Requests built: {len(requests)}")
    print(f"Unique custom_ids: {len(set(requests_r['custom_id'] for requests_r in requests))}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    BATCHING_DIR.mkdir(parents=True, exist_ok=True)
    REQUESTS_PATH.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {REQUESTS_PATH}")
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

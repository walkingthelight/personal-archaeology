#!/usr/bin/env python3
"""Step 2 of the JTI Entry Tagging pass (catalog cards only).

Reads tag_population.json (built by tag_build_population.py) and builds one
Batch API request per entry, tagging across the seven axes from
JTI_Entry_Tagging_Project_Brief.md: category (Form), quality (3D), shape
(essays only), motifs (gated), provenance, lineage, status, persons (gated).

Plain-text delimited output, not forced JSON — same anti-runaway-thinking
convention as every other pass in this pipeline (fiction_scoring_*,
essay_draft_*, treasuremap_*). No cache_control: measured 0% cache-read
hits across parallel-dispatched Batch API requests in the fiction/essay
drafting passes, so it would be pure added cost here too.

Per-entry substitutions in the system prompt:
- CATEGORY axis enumeration: the real Fiction or Essays subfolder list,
  read live from the Ideas/ directory (not hand-copied from the brief,
  which uses slightly different punctuation than the actual folder names —
  ground truth is the filesystem).
- Lineage title list, scoped for cost (a full 1,748-title list would cost
  ~18.7K tokens on every single request with zero cache reuse — see the
  brief-review conversation this pass came out of): already-placed .md
  cards get only their own subfolder's sibling titles; not-yet-placed
  staged drafts (which don't have a subfolder yet — that's what CATEGORY
  is for) get the full same-top-level-branch .md title list (228 for
  Fiction, 455 for Essays).

Known-but-not-yet-asked axes are still requested uniformly from the model
(one schema, one parser) and then OVERRIDDEN at index-build time wherever
the real value is already known deterministically:
- catalog_card_md entries: category is replaced with the real folder path.
- catalog_card_staged essay entries: shape is replaced with the value
  already produced by the earlier essay_scoring pass (not re-asked, and
  deliberately not shown to the model either, to avoid anchoring — same
  "no head-start context" rule as the drafting pass, see
  project_jti_batch_drafting_pipeline memory).
Fiction entries always get shape forced to null regardless of the model's
"n/a" output.

Usage:
    ./tag_build_requests.py             # build the full population
    ./tag_build_requests.py --dry-run   # report counts, write nothing
    ./tag_build_requests.py --sample 5  # only the first 5 population records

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

OUT_DIR = ARCHIVE_DIR / "Archive Index"
POPULATION_PATH = OUT_DIR / "tag_population.json"
REQUESTS_PATH = OUT_DIR / "tag_requests.json"
MANIFEST_PATH = OUT_DIR / "tag_manifest.json"

MODEL = models.SONNET

# Working motif vocabulary as of this batch's submission — a snapshot, per
# the brief's gated-growth design (§5.1: "current reference lists"). The
# original seven seeded terms plus three confirmed against changelog
# cross-reference notes before this pass ran (§7.3): cost-vs-worth,
# restraint-conditioned-power, relationship-as-maintained-infrastructure.
MOTIF_VOCAB = [
    "identity-instability",
    "crowd-of-selves",
    "hidden-document",
    "validation-dependent-power",
    "infrastructure-as-control",
    "institutional-power-hidden-coercion",
    "generational-preservation-loss",
    "cost-vs-worth",
    "restraint-conditioned-power",
    "relationship-as-maintained-infrastructure",
]

# Persons seed list (§7.4). Bare "Bryan"/"Brian" deliberately excluded from
# both alias lists — see PERSON_DISAMBIGUATION_NOTE below.
PERSONS = {
    "p_bryan_vanderhoof": {
        "aliases": ["Bryan Vanderhoof", "Vanderhoof"],
        "relationship": "ex-boyfriend / best friend; the relationship ending was traumatic",
    },
    "p_jonathan_elliott": {
        "aliases": ["Jonathan Elliott", "Jon Elliott", "Jonathan", "jlelliott"],
        "relationship": "past love / close friend; betrayal, death",
    },
    "p_greg_ostfeld": {
        "aliases": ["Greg Ostfeld", "Greg", "Ostfeld"],
        "relationship": "best friend / roommate",
    },
    "p_aaron_kornick": {
        "aliases": ["Aaron Kornick", "Aaron", "Kornick"],
        "relationship": "friend / chorus mate",
    },
    "p_brian_midkiff": {
        "aliases": ["Brian Midkiff", "Midkiff"],
        "relationship": "short-term relationship, complex",
    },
}

PERSON_DISAMBIGUATION_NOTE = (
    "A bare \"Bryan\" or \"Brian\" with no surname or other disambiguating "
    "detail is genuinely ambiguous between two different known people "
    "(p_bryan_vanderhoof and p_brian_midkiff) — do not guess; route it to "
    "person_candidates instead with a context snippet, and do not assign "
    "either canonical ID."
)

STATUS_VALUES = ["standalone", "superseded-by:<filename>", "flagged-for-review", "cross-ref-pending"]
PROVENANCE_VALUES = ["livejournal", "dayone", "ohlife", "gkeep", "vlog", "chat-pitch"]

SYSTEM_PROMPT_TEMPLATE = """You are tagging a single entry from Carlos's personal creative archive, "Just The Ideas," across seven metadata axes. You have access to only this one entry's text plus the reference lists below. Do not reference, speculate about, or assume connections to any other archive entry beyond what's in the lineage candidate list provided — you have no visibility into the rest of the archive.

REFERENCE LISTS (current as of this call)
Known motif vocabulary: {motif_vocab}
Known persons (canonical ID: aliases): {persons_list}
{disambiguation_note}
Existing catalog titles in this entry's own branch, for lineage matching: {lineage_titles}

AXES
1. category — one of: {category_enum}
2. quality — three scores 1-5: structure, developed, wit (the 3D system). Do not attempt to reconcile these with any older Coherence/Completeness/Clarity scores you may be aware of from other passes — this axis is 3D only, going forward.
3. shape — essays only: single-thesis-essay / day-narrative / quote-heavy / meme-or-qa-format / punditry / other. For fiction entries, output "n/a".
4. motifs — match against the known motif vocabulary above first, semantically not just by exact string. Only propose a new motif candidate if nothing on the list genuinely fits. Do not invent a tag that's a near-synonym of one already listed.
5. provenance — one or more of: {provenance_values}. If the entry begins with a "Source material (X, date)" line, use X to determine this directly rather than guessing.
6. lineage — filenames from the existing-titles list above that this entry is genuinely, specifically related to (shared premise, explicit callback, same character/world). Not "similar genre" — a real, specific connection you could justify in one sentence.
7. status — one of: {status_values}. Default to standalone unless something in the entry itself signals otherwise.
8. persons — match named real people against the known-persons list above, by alias, semantically. {disambiguation_note}

CANDIDATE ROUTING
Anything that doesn't match the known motif or persons lists becomes a candidate, not a tag — never silently added as if canonical. Use the indexed candidate fields below (up to 5 motif candidates, up to 8 person candidates) — leave any unused slot as "none". For motif candidates, give your proposed term and nothing else. For person candidates, give the name exactly as written, then a pipe character "|", then a short context snippet (the sentence it appears in, trimmed) — do not use commas, semicolons, or parentheses to structure the line, only the one pipe character separating name from context, since the snippet itself is free text and may contain any of that punctuation.

GROUNDING
Every motif or lineage claim must be traceable to something specific in this entry's own text — not genre-level resemblance.

OUTPUT FORMAT
Respond in plain text only, using the exact delimiter below — no JSON, no extra commentary. Every field on its own single line (no embedded line breaks). lineage uses "|" as its separator (not comma) because a real title may itself contain a comma:

===ENTRY:<id>===
category: <value>
quality_structure: <1-5>
quality_developed: <1-5>
quality_wit: <1-5>
shape: <value or n/a>
motifs: <comma-separated list, or none>
provenance: <comma-separated list>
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
person_candidate_8: <name_as_written> | <context snippet>, or none

Produce exactly one block for the entry you are given."""


def real_subfolders(top_level):
    top_dir = IDEAS_DIR / top_level
    return sorted(p.name for p in top_dir.iterdir() if p.is_dir())


def md_titles_by_subfolder():
    """top_level -> subfolder -> sorted list of .md stems in that subfolder."""
    out = {}
    for top_level in ("Fiction", "Essays"):
        out[top_level] = {}
        top_dir = IDEAS_DIR / top_level
        for sub in real_subfolders(top_level):
            out[top_level][sub] = sorted(p.stem for p in (top_dir / sub).glob("*.md"))
    return out


def build_system_prompt(top_level, subfolder, lineage_titles):
    # " | " not ", " — confirmed necessary on the full run: "Family, Grief
    # & Memory" is a real subfolder name with its own embedded comma, and a
    # comma-joined enum list made the model consistently misread it as two
    # items, dropping "Family," (3 real entries hit this). Titles fed into
    # lineage_titles below have the same risk (e.g. the real title "Day 3,
    # 4 and 5") — same fix applies there for the same reason.
    category_enum = " | ".join(f"{top_level}: {s}" for s in real_subfolders(top_level))
    persons_list = " | ".join(
        f"{pid}: {', '.join(info['aliases'])} ({info['relationship']})" for pid, info in PERSONS.items()
    )
    return SYSTEM_PROMPT_TEMPLATE.format(
        motif_vocab=", ".join(MOTIF_VOCAB),
        persons_list=persons_list,
        disambiguation_note=PERSON_DISAMBIGUATION_NOTE,
        lineage_titles=" | ".join(lineage_titles) if lineage_titles else "(none)",
        category_enum=category_enum,
        provenance_values=", ".join(PROVENANCE_VALUES),
        status_values=", ".join(STATUS_VALUES),
    )


def md_custom_id(rel_key):
    digest = hashlib.sha1(rel_key.encode("utf-8")).hexdigest()[:16]
    return f"card_md_{digest}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument("--sample", type=int, default=None, help="only build the first N population records")
    args = ap.parse_args()

    population = json.loads(POPULATION_PATH.read_text(encoding="utf-8"))
    if args.sample:
        population = population[: args.sample]

    titles_by_sub = md_titles_by_subfolder()

    requests = []
    manifest = {}

    for rec in population:
        top_level = rec["top_level"]

        if rec["collection"] == "catalog_card_md":
            subfolder = rec["subfolder"]
            custom_id = md_custom_id(rec["key"])
            siblings = [t for t in titles_by_sub[top_level][subfolder] if t != Path(rec["key"]).stem]
            system_prompt = build_system_prompt(top_level, subfolder, siblings)
            manifest_entry = {
                "collection": "catalog_card_md",
                "key": rec["key"],
                "top_level": top_level,
                "subfolder": subfolder,
                "known_category": rec["category"],
            }
        else:
            custom_id = f"card_staged_{top_level.lower()}_{rec['post_id']}"
            all_titles = sorted(t for sub in titles_by_sub[top_level].values() for t in sub)
            system_prompt = build_system_prompt(top_level, None, all_titles)
            manifest_entry = {
                "collection": "catalog_card_staged",
                "key": rec["key"],
                "top_level": top_level,
                "known_shape": rec.get("known_shape"),
            }

        request = {
            "custom_id": custom_id,
            "params": {
                "model": MODEL,
                "max_tokens": 2048,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium"},
                "system": system_prompt,
                "messages": [{"role": "user", "content": rec["text"]}],
            },
        }
        requests.append(request)
        manifest[custom_id] = manifest_entry

    print(f"Population records: {len(population)}")
    print(f"Requests built: {len(requests)}")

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

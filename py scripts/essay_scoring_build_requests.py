#!/usr/bin/env python3
"""Step 2 of the Essay-Worthy Backlog Scoring project (Part C — see
Essay_Scoring_Backlog_Brief.md section 11).

Reads essay_scoring_population.json (built by essay_scoring_build_population.py)
and treasuremap_requests.json (the original classification pass's request
payloads, which already carry full post+comment source text per post_id),
and builds one Batch API request per UNIQUE post_id in the population.

One call per unique post_id, not per population record: a handful of posts
carry both a post-level and comment-level essay-worthy hit (two population
records, same post_id), and since the source text pulled for either is the
same full post+comments bundle, scoring them twice would be a wasted
duplicate call producing an identical result. The join step
(essay_scoring_build_queue.py) fans the one score back out to every
surviving population record that shares its post_id.

Usage:
    ./essay_scoring_build_requests.py             # build the full population
    ./essay_scoring_build_requests.py --dry-run    # report counts, write nothing
    ./essay_scoring_build_requests.py --sample 5   # only the first 5 unique posts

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

OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/treasure_map"
)
POPULATION_PATH = OUT_DIR / "essay_scoring_population.json"
TREASUREMAP_REQUESTS_PATH = OUT_DIR / "treasuremap_requests.json"
REQUESTS_PATH = OUT_DIR / "essay_scoring_requests.json"
MANIFEST_PATH = OUT_DIR / "essay_scoring_manifest.json"

MODEL = models.SONNET

CATEGORIES = [
    "Media & Pop Culture Criticism",
    "Self & Psychology",
    "Queer Identity & Bear Culture",
    "Philosophy & Frameworks",
    "Relationships & Love",
    "Family, Grief & Memory",
    "Politics, Law & Society",
    "Race, Language & Latino Identity",
    "Writing, Voice & Craft",
    "Work, Money & Ambition",
    "Sports",
]

SHAPES = [
    "single-thesis-essay",
    "day-narrative",
    "meme-or-qa-format",
    "quote-heavy",
    "punditry",
    "other",
]

SYSTEM_PROMPT = f"""You are triaging Carlos's own LiveJournal writing — posts and his own comments, already confirmed to belong to the "essay-worthy" category from an earlier classification pass — to help a human decide which entries are worth reading in full and writing up as a catalogued personal essay, without having to read every single one first.

You are not editing, rewriting, or improving anything, and you are not making the final include/exclude call yourself. You are producing a compact, honest record of each entry so a human can triage a large backlog quickly: score it on three axes, summarize what it's actually about, and classify its shape.

RUBRIC — score each entry 1-5 integer on each axis:
- Coherence (1-5): Does the entry hang together as one sustained line of thought, or does it wander, contradict itself, or read as several unrelated fragments stapled together? 5 = tightly unified around a single through-line; 1 = disconnected/rambling.
- Completeness (1-5): Does the entry actually arrive somewhere — a landed insight, a closed argument, a resolved image — or does it trail off, stop mid-thought, or just restate the premise without developing it? 5 = fully resolved; 1 = abandoned or purely a setup with no payoff.
- Clarity of POV (1-5): Is there an actual argued thesis or point of view being expressed — a specific claim about how something is or should be understood — as opposed to just a sequence of observations or feelings with no throughline claim? 5 = sharp, specific, arguable thesis; 1 = no discernible point being made, just narration or venting.

SUMMARY (2 to 4 sentences, one continuous paragraph, no line breaks): What the entry is actually about and, if there is one, its core thesis or insight. Write in the register of a catalogued essay's own summary — third person, names the actual argument being made, not just the topic. Do not just restate the topic; say what the entry claims or discovers.

SHAPE — classify the entry's form as exactly one of:
- single-thesis-essay: has one sustained line of thought worth developing into a catalogued essay file.
- day-narrative: a life-update/vignette-shaped post with no single extractable thesis — may still be worth a future vignette-category pass, just not this one.
- meme-or-qa-format: a structured meme, chain-post, or Q&A response. Some of these still turn out to have real reflective content once the individual answers add up — flag this label regardless of quality and let the summary carry the signal for whether it's an exception worth a second look.
- quote-heavy: the post is structurally built around a large block quote — a news article, a legal opinion, a friend's blog post, another LiveJournal user's writing — with comparatively thin original framing from Carlos. Pair with quote_density below.
- punditry: real-time political/topical commentary in a punditry register rather than personal reflective essay — distinct from single-thesis-essay even when well-argued.
- other: doesn't fit the above. Use sparingly, and let the summary explain why.

QUOTE_DENSITY (integer 0-100, increments of 10): a rough estimate of what percentage of the post's word count is block-quoted from an external source (an article, another person's writing, a legal opinion, etc.) versus Carlos's own original prose. Anything above roughly 50 is a strong signal the entry is shape quote-heavy regardless of how you independently set shape.

SUGGESTED_CATEGORY: your best guess at which one of these eleven existing categories the entry would belong to if catalogued (advisory only, a human makes the final call):
{chr(10).join(f"- {c}" for c in CATEGORIES)}

SUGGESTED_TITLE: a short, evocative title in the archive's established voice (advisory only). Titles in this archive tend to either name the core insight directly, or frame the piece as "On [subject]" alongside a distinct hook — e.g. "The Way to Quit Being Ashamed," "Powerleveling (On Earned vs. Purchased Status)," "Why I Chose the Midwest (On Racialized Desire and Geography)."

OUTPUT FORMAT
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside this block. Every field must be on its own single line (no embedded line breaks, including in the summary — write it as one continuous line even if it runs long):

===SCORE:<post_id>===
coherence: <1-5>
completeness: <1-5>
clarity: <1-5>
summary: <2 to 4 sentences, one line>
shape: <one of: {", ".join(SHAPES)}>
quote_density: <0-100, increments of 10>
suggested_category: <one of the eleven category names above, exactly as written>
suggested_title: <short title>

Produce exactly one block for the post you are given. If eligible comments are bundled alongside the post, treat the whole bundle as one entry and score/summarize it as a whole — do not produce separate blocks per comment."""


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
                "max_tokens": 4096,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium"},
                "system": [
                    {
                        "type": "text",
                        "text": SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral", "ttl": "1h"},
                    }
                ],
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

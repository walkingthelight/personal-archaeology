#!/usr/bin/env python3
"""Stage 1 of the Day One treasure-map pipeline (second source under the same
project as the LiveJournal treasure-map pipeline — see
projects in work/JSON Work/Making_Treasure_Maps.md and treasure_map/README.md).

Reads Journal.json (totaldayone_07-09-2026_22-11-, 6,878 entries), drops
entries with zero real prose (text is null, or contains nothing but the
Day One media placeholder `![](dayone-moment://UUID)`), and builds one Claude
Batch API call per surviving entry using the same rubric/taxonomy already
built and confirmed for LiveJournal. Unlike LJ, there is no comment-bundling
here — Day One entries are single, standalone, single-author text, so each
call scores exactly one entry.

Usage:
    ./treasuremap_dayone_build_requests.py            # build the full corpus
    ./treasuremap_dayone_build_requests.py --dry-run  # report counts, write nothing

Project: Personal Archaeology — Phase A batch passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

SOURCE_PATH = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Raw Source Data/DayOne/totaldayone_07-09-2026_22-11-/Journal.json"
)
OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/treasure_map/dayone"
)
REQUESTS_PATH = OUT_DIR / "dayone_requests.json"
MANIFEST_PATH = OUT_DIR / "dayone_manifest.json"

MODEL = models.SONNET
MEDIA_RE = re.compile(r"!\[\]\(dayone-moment://[0-9A-Fa-f]+\)")

SYSTEM_PROMPT = """You are triaging Carlos's own Day One journal entries to find buried creative material worth a human going back to read in full. This is a wide, mechanical-but-judgment-based first pass across thousands of entries. You are not editing, rewriting, or improving anything. You are answering one question per entry: does this contain something already shaped into a distinct creative form, or is it just ordinary day-to-day journaling?

THE BAR
Raw autobiographical material only counts when it's already shaped into a character, a premise, a narrative, or a real reflective insight — not when it's simply venting, processing, or recounting a day. A sad or difficult entry is not, by itself, worth flagging; a sad entry that also contains a distinct character sketch or a scene that reads like fiction is. When in doubt, ask: is there a specific creative object here I could point someone to — a character, a hook, a scene, an idea, a passage — or is this just what happened today?

CATEGORIES
Apply as many of the following six labels as genuinely fit — they are not mutually exclusive with each other. If none of them fit, use "none" instead (never combine "none" with any other label).

- character-concept: a distinct character — defined by a role, trait, quirk, or wound — who reads like they could anchor a story on their own. Not just a person mentioned in passing.
- premise: a single conceptual hook or "what if" — a device, situation, or mechanism — stated or implied in a sentence or two, with no further development. The bare idea, nothing built on it yet.
- story-idea: goes further than a premise — there's a sense of arc or direction. Where the idea is headed, even if it hasn't been written as an actual scene yet.
- vignette: narrative. The entry actually tells a story or renders a scene — not just gesturing at one. Sensory or dramatic shape is already on the page.
- essay-worthy: a reflective or thematic passage with a real insight, reframing, or metaphor already worked out — not a scene, not a character, a shaped piece of thinking.
- poetry-lyrics: the entry looks like poetry or song lyrics — line breaks, meter, rhyme, verse structure. Flag it on sight; no further judgment needed.
- none: doesn't clear the bar on any of the above. Ordinary journaling, logistics, or unshaped personal processing.

GROUNDING — DO NOT FABRICATE
For every label other than "none," you must include a verbatim excerpt copied directly from the source text — not a paraphrase, not a summary, not a reconstruction. If you cannot find and quote the actual words that justify a label, do not apply that label. Every excerpt must be checkable word-for-word against the source.

OUTPUT FORMAT
Respond in plain text only, using the exact delimiter below — no JSON, no markdown formatting, no extra commentary outside this block.

For the entry provided:

===ENTRY:<entry_id>===
classification: <label[, label, ...]> | none
excerpt: "<verbatim quote from the entry>"
rationale: <one sentence explaining the classification>

Omit the excerpt line entirely when classification is "none." Always include rationale, even for "none" — a brief reason why nothing here clears the bar.

Produce exactly one block for the entry you are given — never skip it, even if the answer is "none.\""""


def clean_text(raw):
    """Strip Day One's auto-generated media-placeholder markdown, leaving only
    Carlos's own words. This is what gets sent to the model and what excerpts
    are grounded against."""
    return MEDIA_RE.sub(" ", raw or "").strip()


def word_count(text):
    return len((text or "").split())


def build_call(entry):
    cleaned = clean_text(entry.get("text"))
    if word_count(cleaned) == 0:
        return None, None

    entry_id = entry["uuid"]
    user_text = f"ENTRY_ID: {entry_id}\nDATE: {entry.get('creationDate')}\nENTRY TEXT:\n{cleaned}"

    request = {
        "custom_id": f"entry_{entry_id}",
        "params": {
            "model": MODEL,
            "max_tokens": 1024,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "system": [
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral", "ttl": "1h"},
                }
            ],
            "messages": [{"role": "user", "content": user_text}],
        },
    }

    manifest_entry = {
        "entry_id": entry_id,
        "date": entry.get("creationDate"),
        "word_count": word_count(cleaned),
        "tags": entry.get("tags"),
    }

    return request, manifest_entry


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument("--source", default=None)
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    source_path = Path(args.source) if args.source else SOURCE_PATH
    out_dir = Path(args.out_dir) if args.out_dir else OUT_DIR

    data = json.loads(source_path.read_text(encoding="utf-8"))
    entries = data["entries"]

    requests = []
    manifest = {}
    n_pruned = 0
    n_duplicate = 0
    seen_uuids = set()

    for entry in entries:
        if entry["uuid"] in seen_uuids:
            # The export contains one byte-identical duplicate entry
            # (confirmed by inspection, not a data-corruption case) — keep
            # only the first occurrence, nothing lost.
            n_duplicate += 1
            continue
        seen_uuids.add(entry["uuid"])

        request, manifest_entry = build_call(entry)
        if request is None:
            n_pruned += 1
            continue
        requests.append(request)
        manifest[request["custom_id"]] = manifest_entry

    print(f"Entries scanned: {len(entries)}")
    print(f"Duplicate uuids skipped: {n_duplicate}")
    print(f"Pruned (zero real prose): {n_pruned}")
    print(f"Calls built: {len(requests)}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    REQUESTS_PATH.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {REQUESTS_PATH}")
    print(f"Wrote {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

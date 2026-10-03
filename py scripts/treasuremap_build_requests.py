#!/usr/bin/env python3
"""Stage 1 of the LiveJournal "treasure map" pipeline (see Making_Treasure_Maps.md
and treasure_map/RUBRIC.md for the full design).

Walks livejournal_export/posts-json/*.json and builds the Claude Batch API
request list for the treasure-hunt classification pass, plus a manifest used
later to validate that every expected block came back (anti-truncation) and
to compute word-count-based ranking without re-reading the source files.

Scope / eligibility:
  - A post is eligible unless tagged `dont_bother: true` by the LJ_clean sweeps.
  - A comment is eligible iff `author == "paladincub21"` and not `dont_bother`.
  - One call per file that has anything eligible:
      - post eligible: post + its eligible comments bundled in one call.
      - post NOT eligible but has eligible orphan comments: one call, post
        included as read-only context (CONTEXT ONLY marker, no output block
        requested for it), only the comments are scored.
      - post not eligible and no eligible comments: file produces no call.

Output format asked of the model is plain-text delimited (===POST:<id>===
/===COMMENT:<id>===), not a forced JSON schema — this is the direct fix for
the runaway-thinking bug documented in prose_clean/PROGRESS.md Section 1.2-3.

Usage:
    ./treasuremap_build_requests.py            # build the full corpus
    ./treasuremap_build_requests.py --dry-run  # report counts, write nothing
    ./treasuremap_build_requests.py --sample 25417.json 1321047.json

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

SOURCE_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Raw Source Data/LiveJournal/export/posts-json"
)
OUT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Excavation Tools/treasure_map"
)
REQUESTS_PATH = OUT_DIR / "treasuremap_requests.json"
MANIFEST_PATH = OUT_DIR / "treasuremap_manifest.json"

AUTHOR = "paladincub21"
MODEL = models.SONNET

SYSTEM_PROMPT = """You are triaging Carlos's own LiveJournal writing — posts and his own comments — to find buried creative material worth a human going back to read in full. This is a wide, mechanical-but-judgment-based first pass across thousands of entries. You are not editing, rewriting, or improving anything. You are answering one question per entry: does this contain something already shaped into a distinct creative form, or is it just ordinary day-to-day journaling?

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
Respond in plain text only, using the exact delimiters below — no JSON, no markdown formatting, no extra commentary outside these blocks.

For each post provided (unless marked CONTEXT ONLY — see below):

===POST:<post_id>===
classification: <label[, label, ...]> | none
excerpt: "<verbatim quote from the post>"
rationale: <one sentence explaining the classification>

Omit the excerpt line entirely when classification is "none." Always include rationale, even for "none" — a brief reason why nothing here clears the bar.

For each comment provided, in the same order given, produce one block per comment:

===COMMENT:<comment_id>===
classification: <label[, label, ...]> | none
excerpt: "<verbatim quote from the comment>"
rationale: <one sentence explaining the classification>

Same rules apply: omit excerpt on "none," always include rationale.

A post may be provided as CONTEXT ONLY — meaning it was already screened out and should not itself be classified, but is included because a comment below is replying to it and may only make sense alongside it. When you see CONTEXT ONLY, do not emit a ===POST:...=== block for that post at all. Only emit blocks for the comment(s) that follow it.

Produce exactly one block for every post and comment you are asked to classify — never skip one, even if the answer is "none." Do not add any block for a post or comment that wasn't provided to you."""


def word_count(text):
    return len((text or "").split())


def collect_eligible_comments(comments):
    """Pre-order walk, own comments only, not dont_bother. Preserves document order."""
    out = []

    def walk(cs):
        for c in cs:
            if c.get("author") == AUTHOR and not c.get("dont_bother"):
                out.append(c)
            if c.get("children"):
                walk(c["children"])

    walk(comments or [])
    return out


def build_user_text(post, post_context_only, comments):
    parts = []
    if post_context_only:
        parts.append(
            f"POST_ID: {post['id']} (CONTEXT ONLY — do not classify this post)\n"
            f"POST TEXT:\n{post.get('plain_text', '')}"
        )
    else:
        parts.append(f"POST_ID: {post['id']}\nPOST TEXT:\n{post.get('plain_text', '')}")

    for c in comments:
        parts.append(
            f"COMMENT_ID: {c['id']} (author: {AUTHOR})\n"
            f"COMMENT TEXT:\n{c.get('plain_text', '')}"
        )
    return "\n\n".join(parts)


def build_call(path):
    """Returns (request_dict, manifest_entry) or (None, None) if nothing to send."""
    data = json.loads(path.read_text(encoding="utf-8"))
    post = data.get("post", {})
    comments = collect_eligible_comments(data.get("comments"))

    post_eligible = not post.get("dont_bother")
    if not post_eligible and not comments:
        return None, None

    context_only = not post_eligible
    user_text = build_user_text(post, context_only, comments)

    num_units = (0 if context_only else 1) + len(comments)
    # max_tokens caps thinking + visible output combined, not just the output
    # text — a multi-comment call's adaptive thinking can consume the whole
    # budget before writing anything (confirmed empirically: 6/5162 full-corpus
    # calls hit stop_reason=max_tokens with zero or truncated visible output).
    # Batch requests aren't subject to the streaming-timeout constraint real-time
    # calls have, so there's no downside to a generous ceiling — billing is by
    # actual tokens used, not by this cap.
    max_tokens = min(16000, max(2048, 1000 * num_units + 2000))

    custom_id = f"post_{post['id']}"
    request = {
        "custom_id": custom_id,
        "params": {
            "model": MODEL,
            "max_tokens": max_tokens,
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
        "post_id": post["id"],
        "post_context_only": context_only,
        "post_date": post.get("date"),
        "post_word_count": None if context_only else word_count(post.get("plain_text")),
        "comments": [
            {
                "comment_id": c["id"],
                "date": c.get("date"),
                "word_count": word_count(c.get("plain_text")),
            }
            for c in comments
        ],
    }

    return request, manifest_entry


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="report counts, write nothing")
    ap.add_argument("--sample", nargs="*", help="only process these filenames")
    ap.add_argument("--source-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    source_dir = Path(args.source_dir) if args.source_dir else SOURCE_DIR
    out_dir = Path(args.out_dir) if args.out_dir else OUT_DIR

    if args.sample:
        paths = [source_dir / name for name in args.sample]
        for p in paths:
            if not p.exists():
                raise SystemExit(f"Not found: {p}")
    else:
        paths = sorted(p for p in source_dir.glob("*.json") if p.name != "all.json")

    requests = []
    manifest = {}
    n_context_only = 0
    n_normal = 0
    n_skipped_nothing = 0
    total_comment_blocks = 0

    for path in paths:
        request, entry = build_call(path)
        if request is None:
            n_skipped_nothing += 1
            continue
        requests.append(request)
        manifest[request["custom_id"]] = entry
        if entry["post_context_only"]:
            n_context_only += 1
        else:
            n_normal += 1
        total_comment_blocks += len(entry["comments"])

    print(f"Files scanned: {len(paths)}")
    print(f"Calls with post scored + bundled comments: {n_normal}")
    print(f"Calls with post CONTEXT ONLY (orphan comments only): {n_context_only}")
    print(f"Files producing no call at all: {n_skipped_nothing}")
    print(f"Total comment blocks across all calls: {total_comment_blocks}")
    print(f"Total calls: {len(requests)}")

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

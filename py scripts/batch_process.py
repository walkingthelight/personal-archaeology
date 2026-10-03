#!/usr/bin/env python3
"""Batch (async, 50% off) version of the prose-clean pipeline for the full archive.

Reuses all the validated logic from process_posts.py (comment filter, hard-skip
detection, prompt construction, section parsing, flag handling) — this script
only adds the Batches API submit/poll/retrieve mechanics on top.

Subcommands:
    submit    Build and submit a batch. Use --limit N to submit a small subset
              first (recommended before submitting the full archive, since the
              batch code path itself hasn't been exercised yet).
    status    Check processing_status and request_counts for a submitted batch.
    retrieve  Once status is "ended", pull results and write output/flagged files.

State (batch id, custom_id -> filename map, skip list) persists in
batch_state.json so submit/status/retrieve can run as separate invocations.

Usage:
    ./venv/bin/python batch_process.py submit --limit 5
    ./venv/bin/python batch_process.py status
    ./venv/bin/python batch_process.py retrieve
    ./venv/bin/python batch_process.py submit           # full archive

Project: ProseClean
Status: paused
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""

import argparse
import json
import sys
import time
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from process_posts import (
    SOURCE_DIR, OUTPUT_DIR, FLAGGED_DIR, MODEL,
    load_style_guide, collect_carlos_comments, hard_skip_reason,
    build_user_content, parse_sections, apply_result, validate_sections,
    validate_content_plausible, write_output,
)

STATE_PATH = Path(__file__).parent / "batch_state.json"


def gather_eligible_files():
    """Return (eligible_paths, skipped) where skipped is [(filename, reason), ...]."""
    eligible = []
    skipped = []
    for path in sorted(SOURCE_DIR.glob('*.json')):
        if path.name == 'all.json':
            continue
        data = json.loads(path.read_text(encoding='utf-8'))
        post = data.get('post', {})
        reason = hard_skip_reason(post)
        if reason:
            skipped.append((path.name, reason))
        else:
            eligible.append(path)
    return eligible, skipped


def build_request(style_guide, path):
    data = json.loads(path.read_text(encoding='utf-8'))
    post = data['post']
    carlos_comments = []
    collect_carlos_comments(data.get('comments'), carlos_comments)

    custom_id = str(data['id'])
    params = MessageCreateParamsNonStreaming(
        model=MODEL,
        max_tokens=32000,
        thinking={"type": "adaptive"},
        system=[
            {
                "type": "text",
                "text": style_guide,
                "cache_control": {"type": "ephemeral", "ttl": "1h"},
            }
        ],
        output_config={"effort": "medium"},
        messages=[
            {"role": "user", "content": build_user_content(post, carlos_comments)},
        ],
    )
    return Request(custom_id=custom_id, params=params)


def cmd_submit(args):
    eligible, skipped = gather_eligible_files()
    print(f"Eligible for batch: {len(eligible)}")
    print(f"Hard-skipped: {len(skipped)} "
          f"({sum(1 for _, r in skipped if r == 'loudtwitter_autopost')} loudtwitter, "
          f"{sum(1 for _, r in skipped if r == 'voice_post_no_transcript')} voice_post)")

    if args.limit:
        eligible = eligible[:args.limit]
        print(f"--limit {args.limit} applied: submitting {len(eligible)} file(s)")

    if not eligible:
        print("Nothing to submit.")
        return

    style_guide = load_style_guide()
    print("Building requests...")
    requests = [build_request(style_guide, p) for p in eligible]

    if not args.yes:
        total_body_chars = sum(len(r.params["messages"][0]["content"]) for r in requests)
        print(f"\nAbout to submit {len(requests)} requests to the Batches API "
              f"(~{total_body_chars:,} chars of user content, plus one shared "
              f"cached style-guide system prompt per request).")
        answer = input("Proceed? [y/N] ").strip().lower()
        if answer != 'y':
            print("Aborted, nothing submitted.")
            return

    client = anthropic.Anthropic()
    batch = client.messages.batches.create(requests=requests)
    print(f"\nSubmitted batch: {batch.id}")
    print(f"Status: {batch.processing_status}")

    state = {
        "batch_id": batch.id,
        "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "custom_ids": [r["custom_id"] for r in requests],
        "skipped": skipped,
    }
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding='utf-8')
    print(f"State saved to {STATE_PATH}")


def load_state():
    if not STATE_PATH.exists():
        print(f"No batch state found at {STATE_PATH}. Run 'submit' first.")
        sys.exit(1)
    return json.loads(STATE_PATH.read_text(encoding='utf-8'))


def cmd_status(args):
    state = load_state()
    client = anthropic.Anthropic()
    batch = client.messages.batches.retrieve(state["batch_id"])
    print(f"Batch: {batch.id}")
    print(f"Status: {batch.processing_status}")
    print(f"Request counts: {batch.request_counts}")


def cmd_retrieve(args):
    state = load_state()
    client = anthropic.Anthropic()
    batch = client.messages.batches.retrieve(state["batch_id"])

    if batch.processing_status != "ended":
        print(f"Batch not finished yet (status: {batch.processing_status}). "
              f"Request counts: {batch.request_counts}")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    FLAGGED_DIR.mkdir(parents=True, exist_ok=True)

    counts = {"cleaned": 0, "flagged": 0, "errored": 0, "expired": 0, "canceled": 0}
    errors = []

    n = 0
    for result in client.messages.batches.results(state["batch_id"]):
        n += 1
        custom_id = result.custom_id
        path = SOURCE_DIR / f"{custom_id}.json"

        if result.result.type != "succeeded":
            counts[result.result.type] = counts.get(result.result.type, 0) + 1
            errors.append((custom_id, result.result.type))
            continue

        if not path.exists():
            print(f"  WARNING: no source file for custom_id {custom_id}")
            continue

        data = json.loads(path.read_text(encoding='utf-8'))
        msg = result.result.message
        text_blocks = [b.text for b in msg.content if b.type == "text"]
        if not text_blocks:
            counts["errored"] += 1
            errors.append((custom_id, f"no text block, stop_reason={msg.stop_reason}"))
            continue

        sections = parse_sections("\n".join(text_blocks))

        carlos_comments = []
        collect_carlos_comments(data.get('comments'), carlos_comments)
        try:
            validate_sections(sections, carlos_comments)
            validate_content_plausible(sections, data['post'], carlos_comments)
        except RuntimeError as e:
            counts["errored"] += 1
            errors.append((custom_id, str(e)))
            continue

        out_data, post_flagged, post_result, flagged_comment_count = apply_result(data, sections)
        write_output(path.name, out_data, post_flagged)
        counts["flagged" if post_flagged else "cleaned"] += 1

        if n % 200 == 0:
            print(f"  ...{n} results processed")

    print(f"\n=== Retrieve summary ({n} results) ===")
    for k, v in counts.items():
        print(f"  {k}: {v}")
    if errors:
        print(f"\n{len(errors)} error(s)/non-success result(s):")
        for cid, reason in errors[:30]:
            print(f"  {cid}: {reason}")
        if len(errors) > 30:
            print(f"  ...and {len(errors) - 30} more")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p_submit = sub.add_parser("submit", help="build and submit a batch")
    p_submit.add_argument("--limit", type=int, help="only submit the first N eligible files")
    p_submit.add_argument("--yes", action="store_true", help="skip the confirmation prompt")

    sub.add_parser("status", help="check batch processing status")
    sub.add_parser("retrieve", help="pull results once the batch has ended")

    args = parser.parse_args()

    if args.command == "submit":
        cmd_submit(args)
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "retrieve":
        cmd_retrieve(args)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Prose-clean LiveJournal posts (and Carlos's own embedded comments) via the Claude API.

Privacy boundary (do not loosen): only the post body and comment nodes where
author == CARLOS_USERNAME or posterid == CARLOS_POSTERID are ever sent to the
API or modified. Every other commenter's text is never read into a prompt.

Plain-text in, plain-text out — no forced JSON schema. The model replies with
one delimited section per item; a section starting with the style guide's own
flag sentence (Section 12) is treated as flagged, everything else is clean_text.

Usage:
    ./venv/bin/python process_posts.py --dry-run 1148892.json 779668.json ...
    ./venv/bin/python process_posts.py 1148892.json 779668.json ...

Project: ProseClean
Status: paused
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""

import argparse
import copy
import html
import json
import re
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

CARLOS_USERNAME = "paladincub21"
CARLOS_POSTERID = 397963

PROJECT_ROOT = Path("/Users/carlosdeleon/_Claude Working Folder/JSON Work")
SOURCE_DIR = PROJECT_ROOT / "livejournal_export" / "posts-json"
STYLE_GUIDE_PATH = Path("/Users/carlosdeleon/_Claude Working Folder/style guides/carlos_style_proseclean.md")
OUTPUT_DIR = PROJECT_ROOT / "prose_clean" / "output"
FLAGGED_DIR = PROJECT_ROOT / "prose_clean" / "flagged"

MODEL = models.SONNET
FLAG_SENTINEL = "I don't know what to do with this."
CALL_TIMEOUT_SECONDS = 180  # guardrail: abort a single call if it runs this long (likely runaway thinking)

TAG_RE = re.compile(r'<[^>]+>')
WHITESPACE_RE = re.compile(r'\s+')
SECTION_RE = re.compile(r'^===(POST|COMMENT:(\d+))===\s*$', re.MULTILINE)

TASK_INSTRUCTIONS = """You are prose-cleaning one entry from Carlos's personal LiveJournal archive, per the attached style guide.

Treat this as the "Personal Essays, Diary Entries, and Reflective Posts" genre (style guide Section 6) unless the content itself clearly signals a different genre covered in that section (e.g. text-message-style, angry/emotionally charged, mini rant). Follow the default "Revise" behavior (Section 7). This is an unattended batch run - follow Section 14's conventions: no conversational framing, no preamble, no explanation.

Input is the post body and, if present, Carlos's own embedded comments on that post (identified by id). Every other commenter's text has already been filtered out before this request was built - you will never see it, and there is nothing else in this journal entry to clean.

Before finalizing each section, re-check it against Section 4: do not introduce an em dash ("—") anywhere it wasn't already present in the source text. Use a sentence break, comma, or semicolon instead. This applies even when an em dash would read naturally - the style guide's default is to avoid them, not just "avoid overusing" them.

Some posts contain numbered lists, checklists, tables, or other structured non-prose blocks (for example, "bold what you've read" meme lists) alongside or instead of narrative prose. Leave these structural blocks untouched - do not clean, compress, reformat, or drop any part of them, even if they are long. Only lightly clean the actual prose sentences (the narrative writing around or between such blocks). Never omit a structural block from your output; copy it through exactly as it appeared in the source, in its original position relative to the surrounding prose.

Reply in plain text only, using exactly these section delimiters, each on its own line, matching the sections given to you below:

===POST===
<cleaned post text>
===COMMENT:<id>===
<cleaned comment text>

For any section that hits a flag condition (recording damage per Section 6, an unresolvable referent per Section 10, or any case Section 12 calls for a flag), that section's content must be exactly the flag sentence on its own line, "{flag}", followed by a brief note on where the problem is - per Section 12, do not include a cleaned version in that section.

Emit one section per item shown below, using the exact same header. Nothing else outside these sections.""".format(flag=FLAG_SENTINEL)


def clean_html_preview(raw_body):
    if not raw_body:
        return ''
    text = TAG_RE.sub(' ', raw_body)
    text = html.unescape(text)
    return WHITESPACE_RE.sub(' ', text).strip()


def is_carlos(comment):
    return comment.get('author') == CARLOS_USERNAME or comment.get('posterid') == CARLOS_POSTERID


def collect_carlos_comments(comments, out):
    for c in comments or []:
        if is_carlos(c):
            out.append(c)
        collect_carlos_comments(c.get('children'), out)


def hard_skip_reason(post):
    body = (post.get('body') or '')
    subject = (post.get('subject') or '').strip().lower()
    if 'loudtwitter' in body.lower():
        return 'loudtwitter_autopost'
    if subject.startswith('voice post'):
        return 'voice_post_no_transcript'
    return None


def build_user_content(post, carlos_comments):
    parts = [TASK_INSTRUCTIONS, "", "===POST===", post.get('body') or '']
    for c in carlos_comments:
        parts.append(f"===COMMENT:{c.get('id')}===")
        parts.append(c.get('body') or '')
    return "\n".join(parts)


def load_style_guide():
    return STYLE_GUIDE_PATH.read_text(encoding='utf-8')


def parse_sections(text):
    matches = list(SECTION_RE.finditer(text))
    sections = {}
    for i, m in enumerate(matches):
        key = 'post' if m.group(1) == 'POST' else int(m.group(2))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections[key] = text[start:end].strip()
    return sections


def parse_section_result(section_text):
    if section_text.startswith(FLAG_SENTINEL):
        return {"status": "flagged", "clean_text": None, "flag_message": section_text}
    return {"status": "cleaned", "clean_text": section_text, "flag_message": None}


def write_output(filename, out_data, post_flagged):
    """Write to the correct directory for this result, and remove any stale
    copy from the other directory (e.g. left over from a prior run that
    classified this file differently - see the 243732/852822 duplicate bug)."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    FLAGGED_DIR.mkdir(parents=True, exist_ok=True)

    target_dir = FLAGGED_DIR if post_flagged else OUTPUT_DIR
    stale_dir = OUTPUT_DIR if post_flagged else FLAGGED_DIR

    out_path = target_dir / filename
    out_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding='utf-8')

    stale_path = stale_dir / filename
    if stale_path.exists():
        stale_path.unlink()

    return out_path


def validate_sections(sections, carlos_comments):
    """Raise if the response is missing a post or comment section entirely -
    the signature of output truncated at max_tokens. A missing section must
    never be silently written as if it were a legitimately empty result."""
    missing = []
    if 'post' not in sections:
        missing.append('post')
    for c in carlos_comments:
        if c.get('id') not in sections:
            missing.append(f"comment:{c.get('id')}")
    if missing:
        raise RuntimeError(
            f"Incomplete response - missing section(s) {missing}. "
            f"Likely truncated at max_tokens; do not treat as a successful clean."
        )


MIN_SOURCE_WORDS_FOR_EMPTY_CHECK = 5
MAX_EMPTY_OUTPUT_CHARS = 2


def validate_content_plausible(sections, post, carlos_comments):
    """Raise if a section came back suspiciously empty (a bad/short generation
    that isn't a flag) against substantial source content - rare sampling
    variance that validate_sections' presence-only check doesn't catch, since
    the section key does exist, it's just empty."""
    suspicious = []

    post_body = post.get('body') or ''
    if len(clean_html_preview(post_body).split()) >= MIN_SOURCE_WORDS_FOR_EMPTY_CHECK:
        post_section = sections.get('post', '')
        if len(post_section) <= MAX_EMPTY_OUTPUT_CHARS and not post_section.startswith(FLAG_SENTINEL):
            suspicious.append('post')

    for c in carlos_comments:
        body = c.get('body') or ''
        if len(clean_html_preview(body).split()) >= MIN_SOURCE_WORDS_FOR_EMPTY_CHECK:
            sec = sections.get(c.get('id'), '')
            if len(sec) <= MAX_EMPTY_OUTPUT_CHARS and not sec.startswith(FLAG_SENTINEL):
                suspicious.append(f"comment:{c.get('id')}")

    if suspicious:
        raise RuntimeError(
            f"Suspiciously empty output for section(s) {suspicious} despite "
            f"substantial source content, and not flagged. Likely a bad "
            f"generation (sampling variance); do not treat as a successful clean."
        )


def call_api(client, style_guide, post, carlos_comments):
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
                {"role": "user", "content": build_user_content(post, carlos_comments)},
            ],
        ) as stream:
            response = stream.get_final_message()
    except anthropic.APITimeoutError:
        raise RuntimeError(
            f"Call aborted after {CALL_TIMEOUT_SECONDS}s — likely runaway thinking. "
            f"Connection dropped locally; no further generation was billed past this point."
        )

    text_blocks = [b.text for b in response.content if b.type == "text"]
    if not text_blocks:
        raise RuntimeError(
            f"No text block in response (stop_reason={response.stop_reason}, "
            f"content_types={[b.type for b in response.content]}, "
            f"usage={response.usage})"
        )
    sections = parse_sections("\n".join(text_blocks))
    validate_sections(sections, carlos_comments)
    validate_content_plausible(sections, post, carlos_comments)
    return sections, response.usage


def apply_result(data, sections):
    """Mutate a deep copy of the loaded post file with clean_text/clean_flag. Returns (new_data, post_flagged, flagged_comment_count)."""
    out = copy.deepcopy(data)

    post_result = parse_section_result(sections.get('post', ''))
    out["post"]["clean_text"] = post_result["clean_text"]
    out["post"]["clean_flag"] = post_result["flag_message"]

    flagged_comment_count = 0

    def annotate(comments):
        nonlocal flagged_comment_count
        for c in comments or []:
            if is_carlos(c):
                sec = sections.get(c.get('id'))
                if sec is not None:
                    r = parse_section_result(sec)
                    c["clean_text"] = r["clean_text"]
                    c["clean_flag"] = r["flag_message"]
                    if r["status"] == "flagged":
                        flagged_comment_count += 1
            annotate(c.get('children'))

    annotate(out.get("comments"))

    return out, post_result["status"] == "flagged", post_result, flagged_comment_count


def process_file(client, style_guide, path, dry_run):
    data = json.loads(path.read_text(encoding='utf-8'))
    post = data["post"]

    skip_reason = hard_skip_reason(post)
    if skip_reason:
        print(f"  SKIP ({skip_reason}) — {path.name}")
        return {"file": path.name, "action": "skipped", "reason": skip_reason}

    carlos_comments = []
    collect_carlos_comments(data.get("comments"), carlos_comments)

    print(f"  {path.name}: post {len(clean_html_preview(post.get('body') or '').split())} words, "
          f"{len(carlos_comments)} of Carlos's own comments")

    if dry_run:
        preview = build_user_content(post, carlos_comments)
        print(f"    [dry-run] would send {len(preview)} chars of user content, "
              f"style guide cached ({len(style_guide)} chars)")
        return {"file": path.name, "action": "dry_run"}

    sections, usage = call_api(client, style_guide, post, carlos_comments)
    out_data, post_flagged, post_result, flagged_comment_count = apply_result(data, sections)

    print(f"    tokens: in={usage.input_tokens} cache_read={usage.cache_read_input_tokens} "
          f"cache_write={usage.cache_creation_input_tokens} out={usage.output_tokens}")

    out_path = write_output(path.name, out_data, post_flagged)

    if post_flagged:
        print(f"    -> FLAGGED: {post_result['flag_message']}")
        return {"file": path.name, "action": "flagged", "flag_message": post_result["flag_message"]}
    else:
        note = f", {flagged_comment_count} comment(s) flagged" if flagged_comment_count else ""
        print(f"    -> cleaned -> {out_path}{note}")
        return {"file": path.name, "action": "cleaned", "flagged_comments": flagged_comment_count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="post-json filenames (e.g. 1148892.json)")
    parser.add_argument("--dry-run", action="store_true", help="build prompts but do not call the API")
    args = parser.parse_args()

    if not args.files:
        print("No files specified.")
        sys.exit(1)

    style_guide = load_style_guide()
    client = None if args.dry_run else anthropic.Anthropic()

    results = []
    for fn in args.files:
        path = SOURCE_DIR / fn
        if not path.exists():
            print(f"  MISSING: {path}")
            continue
        try:
            results.append(process_file(client, style_guide, path, args.dry_run))
        except Exception as e:
            print(f"    -> ERROR: {e}")
            results.append({"file": path.name, "action": "error", "error": str(e)})

    print("\n=== Summary ===")
    for r in results:
        print(f"  {r['file']}: {r['action']}")


if __name__ == "__main__":
    main()

#!/usr/bin/python3
# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/mark_dont_bother_short.py. Not maintained; may reference paths or services that no longer exist.
"""Sweep 3 of the "don't_bother" tagging pass (see Making_Treasure_Maps.md).

Tags posts in-place, non-destructively - same union-not-overwrite pattern as
Sweeps 1 (mark_dont_bother.py) and 2 (mark_dont_bother_comments.py). Nothing
is deleted; every tagged post remains fully readable in the source file, and
each tag is a specific, reviewable reason - not a blanket "ignore this."

Scope: posts only, restricted to the same short/low-markup pool already
reviewed with Carlos (prose_words < MAX_WORDS, tag_density < MAX_DENSITY,
not already dont_bother from a prior sweep) - roughly 176 posts corpus-wide.
Four independent, non-exclusive reason tags, applied by simple phrase/word
matching (cheap and deliberately blunt - the API pass does the real
judgment; this just clears obvious noise so that pass is smaller):

  - empty:      fewer than EMPTY_MAX_WORDS (3) words of prose. Nothing there.
  - logistics:  travel/scheduling check-ins with no other content - landed,
                made it home, on the plane, back from, leaving for, flight
                delayed, airport, hotel/registration, etc.
  - greetings:  a short message that's essentially addressed to/about one
                specific other person - welcome messages, birthday wishes,
                congratulations.
  - short-emo:  short posts carrying an emotional-keyword signal (miss,
                lonely, cry/crying, sad, hurt, scared, dead/die, gone, sorry,
                alone, dream/dreamt/nightmare, hate, grief, etc., or a ":("
                emoticon). NOTE: this tag is intentionally NOT a "definitely
                nothing here" signal the way the others are - short
                emotional entries (including possible dream-journal
                material) can still be genuinely meaningful. Tagging them
                `short-emo` groups them into their own reviewable bucket
                rather than leaving them scattered among true throwaways -
                it does not mean "skip forever." Carlos's call to review
                this bucket directly before it's ever excluded from
                anything.

Usage:
    ./venv/bin/python mark_dont_bother_short.py            # tag full corpus
    ./venv/bin/python mark_dont_bother_short.py --dry-run  # report, don't write
    ./venv/bin/python mark_dont_bother_short.py --sample 736692.json
"""

import argparse
import html
import json
import re
from pathlib import Path

SOURCE_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/JSON Work/"
    "livejournal_export/posts-json"
)

TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")

MAX_WORDS = 20
MAX_DENSITY = 0.12
EMPTY_MAX_WORDS = 3

LOGISTICS_PATTERNS = [
    r"\bi\s*(?:have\s+|'ve\s+)?landed\b",
    r"\bmade it (?:home|back)\b",
    r"\bon the plane\b",
    r"\bbe back later\b",
    r"\bback from\b",
    r"\bleaving for\b",
    r"\bheaded (?:home|back)\b",
    r"\bfinally on the plane\b",
    r"\bflight (?:is )?(?:delayed|cancelled)\b",
    r"\ball flights cancelled\b",
    r"\bairport\b",
    r"\bhotel\b.*\bregistration\b",
    r"\boff to\b.*\bi go\b",
    r"\bso i am home now\b",
    r"\bi am home\b",
    r"\bi'm home\b",
]

GREETING_PATTERNS = [
    r"\bwelcome\b.{0,20}\bto\b",
    r"\bhappy birthday\b",
    r"\bhappy bday\b",
    r"\bcongrat",
]

# Explicit, non-stemmed word forms only - deliberately NOT using a `\w*`
# suffix wildcard, because that caused real false positives against proper
# nouns and URLs during calibration (e.g. "dead\w*" matching "Deadwood" the
# TV show, or matching "dead" inside the domain "deadgentlemen.com"). Also
# dropped overly generic words that collided with mundane usage during
# calibration ("broke"/"broken" matched "my broken computer").
EMO_KEYWORDS = [
    "miss", "missed", "missing", "lonely", "cry", "cries", "crying", "cried",
    "sad", "hurt", "hurts", "hurting", "scared", "afraid", "fear", "dead",
    "die", "died", "dies", "dying", "death", "gone", "sorry", "hardest",
    "alone", "depressed", "depression", "grief", "grieving", "hate", "hates",
    "hated", "dream", "dreams", "dreamt", "dreamed", "dreaming", "nightmare",
    "nightmares", "emo", "jerk", "blah", "tears", "weep", "weeping", "mourn",
    "mourning", "funeral",
]
URL_RE = re.compile(r"https?://\S+")
EMO_RE = re.compile(r"\b(" + "|".join(EMO_KEYWORDS) + r")\b", re.IGNORECASE)
LOGISTICS_RE = re.compile("|".join(LOGISTICS_PATTERNS), re.IGNORECASE)
GREETING_RE = re.compile("|".join(GREETING_PATTERNS), re.IGNORECASE)


def prose_word_count(raw_html_text):
    if not raw_html_text:
        return 0
    text = TAG_RE.sub(" ", raw_html_text)
    text = html.unescape(text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    return len(text.split()) if text else 0


def tag_density(raw_html_text):
    if not raw_html_text:
        return 0.0
    tag_chars = sum(len(m.group(0)) for m in TAG_RE.finditer(raw_html_text))
    return tag_chars / len(raw_html_text)


def find_reasons(post):
    if post.get("dont_bother"):
        return None  # already covered by an earlier sweep, leave alone

    raw = post.get("raw_html") or ""
    plain = post.get("plain_text") or ""
    words = prose_word_count(raw)
    density = tag_density(raw)

    if not (words < MAX_WORDS and density < MAX_DENSITY):
        return None  # not in scope for this sweep

    plain_no_urls = URL_RE.sub(" ", plain)

    reasons = []
    if words < EMPTY_MAX_WORDS:
        reasons.append("empty")
    if LOGISTICS_RE.search(plain):
        reasons.append("logistics")
    if GREETING_RE.search(plain):
        reasons.append("greetings")
    if EMO_RE.search(plain_no_urls) or ":(" in plain:
        reasons.append("short-emo")

    return reasons


def process_file(path, dry_run=False):
    data = json.loads(path.read_text(encoding="utf-8"))
    post = data.get("post", {})
    if "raw_html" not in post:
        return None, None

    new_reasons = find_reasons(post)
    if new_reasons is None:
        return None, None
    if not new_reasons:
        return [], None

    existing = set(post.get("dont_bother_reasons", []))
    all_reasons = sorted(existing | set(new_reasons))
    changed = all_reasons != sorted(existing)

    if changed and not dry_run:
        post["dont_bother"] = True
        post["dont_bother_reasons"] = all_reasons
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    return new_reasons, ("would tag" if changed and dry_run else ("tagged" if changed else None))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sample", nargs="*")
    ap.add_argument("--source-dir", default=None)
    args = ap.parse_args()

    source_dir = Path(args.source_dir) if args.source_dir else SOURCE_DIR

    if args.sample:
        paths = [source_dir / name for name in args.sample]
        for p in paths:
            if not p.exists():
                raise SystemExit(f"Not found: {p}")
    else:
        paths = sorted(p for p in source_dir.glob("*.json") if p.name != "all.json")

    from collections import Counter
    reason_counts = Counter()
    n_tagged = 0

    for path in paths:
        reasons, status = process_file(path, dry_run=args.dry_run)
        if reasons is None:
            continue
        if args.sample:
            print(f"--- {path.name} ---  reasons={reasons}  status={status}")
        if status in ("tagged", "would tag"):
            n_tagged += 1
            for r in reasons:
                reason_counts[r] += 1

    print(f"\nProcessed {len(paths)} file(s).")
    print(f"Newly tagged: {n_tagged}{' (dry run, nothing written)' if args.dry_run else ''}")
    print("Reason breakdown:")
    for reason, count in reason_counts.most_common():
        print(f"  {reason:12s}: {count}")


if __name__ == "__main__":
    main()

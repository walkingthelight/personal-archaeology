#!/usr/bin/env python3
"""Print step for Facebook Cataloguing -- the not-yet-scoped step Card
Structuring's own spec explicitly excluded (§3). Reads
`facebook_drafts_structured.jsonl` (6,703 rows) and writes each as a real
`.md` file into the live archive, in the same
Category:/dates/Card UID / # Title / ## Summary / ## Detailed Description /
## Source Files / ## Open Questions format verified against a real live
card (`Fiction/Standalone Premises/Life Sentence.md`) during Card
Structuring.

**Excludes the 16 confirmed duplicates** from `Facebook Cataloguing —
Pre-Print Duplicate Exclusion — Spec for Code.md` §2 (parsed directly from
that file, not transcribed by hand) -- printing those would create real,
already-confirmed duplicates of live cards. The other 329 rows in
`facebook_drafts_possible_duplicates.jsonl` are a softer, unconfirmed
review queue and are NOT excluded here, per that spec's explicit scope.

**Stamps `Card Created Date` / `Card Modified Date` as today** -- Card
Structuring deliberately left these two fields unset for exactly this
moment (spec §2(b)).

**Two collision classes handled, neither by guessing:**
- Same title, same destination subfolder, among the drafts themselves (18
  groups, 39 units found by inspection -- spot-checked 3, all genuine
  near-duplicate content within Facebook's own population itself, e.g. a
  post and its own comment thread independently drafted since Bucket A/B/C
  units are never merged, not something this script should silently merge
  or drop). Filenames disambiguated with a stable numeric suffix
  (sorted by uid); the H1 title inside each file stays the real,
  undisambiguated title. Flagged in the report for a future look, same
  spirit as every other "found it, didn't adjudicate it" finding this
  session.
- A title that collides with an existing LIVE card already on disk (in the
  same destination folder) -- held out entirely, not printed, not
  disambiguated, since silently creating a second file for an existing
  title risks exactly the kind of confusion the archive's filename==title
  convention exists to prevent. Written to a review sidecar instead.

A literal "/" in 20 titles (a real path separator, unlike ":" which
already appears in existing filenames without issue) is replaced with the
Unicode fraction slash "⁄" (U+2044) in the FILENAME only -- visually
near-identical, filesystem-safe. The real title (with the literal "/")
stays in the file's `# ` H1 line and Card Structuring's own title field.

Idempotent: skips (not overwrites) any destination path that already
exists on disk, matching `step2_print_cards.py`'s established convention.

Usage:
    ./facebook_print_cards.py --dry-run
    ./facebook_print_cards.py

Project: Personal Archaeology — Facebook
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
import re
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE = ARCHAEOLOGY / "Archive"
CATALOG = ARCHIVE / "Catalog"
ARCHIVE_INDEX = ARCHIVE / "Archive Index"
BRIEFS = ARCHIVE / "Briefs and Documentation"

STRUCTURED_PATH = ARCHIVE_INDEX / "facebook_drafts_structured.jsonl"
EXCLUSION_SPEC_PATH = BRIEFS / "Facebook Cataloguing — Pre-Print Duplicate Exclusion — Spec for Code.md"
CARD_UID_INDEX_PATH = ARCHIVE_INDEX / "card_uid_index.jsonl"

OUT_DIR = ARCHIVE / "Excavation Tools" / "facebook_print"
COLLISION_REVIEW_OUT = OUT_DIR / "facebook_print_existing_card_collisions.jsonl"
WITHIN_BATCH_DUPES_OUT = OUT_DIR / "facebook_print_within_batch_title_duplicates.jsonl"


def parse_exclusion_list():
    text = EXCLUSION_SPEC_PATH.read_text(encoding="utf-8")
    block = re.search(r"## 2\. Exclusion list.*?```\n(.*?)\n```", text, re.DOTALL).group(1)
    return set(re.findall(r"^([0-9a-f-]{36})", block, re.MULTILINE))


def sanitize_filename(title):
    return title.replace("/", "⁄")


def render_card(r, today_str):
    oq_lines = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(r["open_questions"]))
    return (
        f"Category: {r['category']}\n"
        f"Card Created Date: {today_str}\n"
        f"Card Modified Date: {today_str}\n"
        f"Idea Date: {r['idea_date']}\n"
        f"Card UID: {r['card_uid']}\n\n"
        f"# {r['title']}\n\n"
        f"## Summary\n{r['summary']}\n\n"
        f"## Detailed Description\n{r['detailed_description']}\n\n"
        f"## Source Files\n{r['source_files_line']}\n\n"
        f"## Open Questions\n{oq_lines}\n"
    )


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dry = args.dry_run

    excluded_uids = parse_exclusion_list()
    print(f"Excluded (confirmed duplicates): {len(excluded_uids)}")

    structured = load_jsonl(STRUCTURED_PATH)
    remaining = [r for r in structured if r["card_uid"] not in excluded_uids]
    print(f"Structured total: {len(structured)}  Remaining after exclusion: {len(remaining)}")

    # within-batch same-title-same-destination groups -> stable numeric suffix
    from collections import defaultdict
    groups = defaultdict(list)
    for r in remaining:
        groups[(r["category"], r["subfolder"], r["title"])].append(r)

    within_batch_dupe_report = []
    filename_for_uid = {}
    for (category, subfolder, title), members in groups.items():
        members.sort(key=lambda r: r["card_uid"])
        base = sanitize_filename(title)
        if len(members) == 1:
            filename_for_uid[members[0]["card_uid"]] = f"{base}.md"
        else:
            within_batch_dupe_report.append({
                "category": category, "subfolder": subfolder, "title": title,
                "card_uids": [m["card_uid"] for m in members], "idea_dates": [m["idea_date"] for m in members],
            })
            for i, m in enumerate(members):
                suffix = "" if i == 0 else f" ({i + 1})"
                filename_for_uid[m["card_uid"]] = f"{base}{suffix}.md"

    print(f"Within-batch same-title-same-destination groups: {len(within_batch_dupe_report)}")

    today_str = date.today().isoformat()
    written, skipped_existing_batch, skipped_existing_live, errors = [], [], [], []
    existing_live_collisions = []

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for r in remaining:
        dest_dir = CATALOG / r["category"] / r["subfolder"]
        filename = filename_for_uid[r["card_uid"]]
        dest_path = dest_dir / filename

        if dest_path.exists():
            existing_live_collisions.append({
                "card_uid": r["card_uid"], "title": r["title"], "path": str(dest_path.relative_to(CATALOG)),
            })
            continue

        content = render_card(r, today_str)
        if not dry:
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest_path.write_text(content, encoding="utf-8")
        written.append({"card_uid": r["card_uid"], "path": str(dest_path.relative_to(CATALOG))})

    print(f"\nWritten: {len(written)}")
    print(f"Held out (title collides with an existing live card): {len(existing_live_collisions)}")

    if not dry:
        with CARD_UID_INDEX_PATH.open("a", encoding="utf-8") as f:
            for w in written:
                title = next(r["title"] for r in remaining if r["card_uid"] == w["card_uid"])
                f.write(json.dumps({"uid": w["card_uid"], "path": w["path"], "title": title}, ensure_ascii=False) + "\n")
        print(f"Appended {len(written)} rows to {CARD_UID_INDEX_PATH}")

    with WITHIN_BATCH_DUPES_OUT.open("w", encoding="utf-8") as f:
        for row in within_batch_dupe_report:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with COLLISION_REVIEW_OUT.open("w", encoding="utf-8") as f:
        for row in existing_live_collisions:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"\nWrote {WITHIN_BATCH_DUPES_OUT}")
    print(f"Wrote {COLLISION_REVIEW_OUT}")

    from collections import Counter
    cat_counts = Counter(r["category"] for r in remaining if any(w["card_uid"] == r["card_uid"] for w in written))
    print(f"\nBy category (written): {dict(cat_counts)}")

    print("\nDRY RUN — nothing written." if dry else "\nDONE.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Adds the date block and `## Source Files` to the cards just printed from an essay-draft round
(essay_draft_build_print.py -> step2_print_cards.py), from the draft records' own exact source ids.

Why not the generic backfill_source_files.py: that one joins by title to the ORIGINAL essay_drafts.json and
otherwise guesses by date ("3 LiveJournal posts on 2007-06-12 -- needs a human pick"). A fresh round already
knows its sources exactly (post_id, comment_id, the comment ids bundled into the model's source text), so
this uses those and the source UID index -- nothing is guessed. A card whose source cannot be resolved
exactly is reported and left untouched.

Per card (in the established header/section order):
  * date block after `Category:` -- Card Created Date = Card Modified Date = today (the card is new),
    Idea Date = the source's date (YYYY-MM-DD);
  * `## Source Files` between Detailed Description and Open Questions, in the same line format as the existing
    LiveJournal cards: post lines `... (+ author comments ...)` with the post's source-uid; comment-origin cards
    get `LiveJournal comment `C` on post `P`` (the comment's source-uid) AND a second line for the parent post
    that was bundled into the drafting source, so provenance matches what the model actually read.
It does NOT write Card UID or Source Word Count(s): run mint_card_uids.py (it anchors on `Idea Date:`, so this
must run first), then source_word_count_backfill.py (it needs the source-uid written here).

Idempotent: a card that already has `Card Created Date:` or `## Source Files` is skipped.

Usage:
    python3 essay_draft_stamp_cards.py --tag orphans_2026-10-03            # dry run
    python3 essay_draft_stamp_cards.py --tag orphans_2026-10-03 --apply

Project: Personal Archaeology — Phase A batch passes
Status: active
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

OUT_DIR = paths.ARCHIVE_INDEX
COMMENT_MARKER_RE = re.compile(r"^COMMENT_ID:\s*(\d+)\s*\(author:\s*([^)]*)\)", re.M)
NOTE_POST = "resolved — drafting-pipeline source; post_id present in the export"
NOTE_POST_COMMENTS = ("resolved — drafting-pipeline source (post + the comment thread bundled with it); "
                      "post_id present in the export")
NOTE_COMMENT = "resolved — drafting-pipeline source (LiveJournal comment); comment id present in the export"
NOTE_PARENT_POST = ("parent post bundled with the comment in the drafting source (the draft was written from "
                    "post + comments); post_id present in the export")


def load_uid_maps():
    posts, comments = {}, {}
    with paths.SOURCE_UID_INDEX.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["corpus"] != "livejournal":
                continue
            for n in r["native_ids"]:
                if r["item_type"] == "post":
                    posts.setdefault(str(n), []).append(r["uid"])
                elif r["item_type"] == "comment":
                    comments.setdefault(str(n).split(":")[-1], []).append(r["uid"])
    return posts, comments


def source_line(rec, source_text, posts, comments):
    """(lines, problem). Exactly one of them is None. `lines` is the text of the card's source lines."""
    pid, cid = str(rec["post_id"]), rec.get("comment_id")
    if cid:
        uids = comments.get(str(cid), [])
        if len(uids) != 1:
            return None, f"comment {cid}: {len(uids)} matching source UIDs (need exactly 1)"
        comment_line = (f"- LiveJournal comment `{cid}` on post `{pid}` | livejournal | whole | {NOTE_COMMENT} "
                        f"| source-uid:{uids[0]}")
    else:
        comment_line = None
    uids = posts.get(pid, [])
    if len(uids) != 1:
        return None, f"post {pid}: {len(uids)} matching source UIDs (need exactly 1)"
    bundled = [c for c, _ in COMMENT_MARKER_RE.findall(source_text)]
    if comment_line:
        clist = ", ".join(f"`{c}`" for c in bundled)
        post_line = (f"- LiveJournal post `{pid}`" + (f" (+ author comments {clist})" if bundled else "") +
                     f" | livejournal | whole | {NOTE_PARENT_POST} | source-uid:{uids[0]}")
        return comment_line + "\n" + post_line, None
    if bundled:
        clist = ", ".join(f"`{c}`" for c in bundled)
        return (f"- LiveJournal post `{pid}` (+ author comments {clist}) | livejournal | whole | "
                f"{NOTE_POST_COMMENTS} | source-uid:{uids[0]}"), None
    return f"- LiveJournal post `{pid}` | livejournal | whole | {NOTE_POST} | source-uid:{uids[0]}", None


def stamp(text, today, idea_date, line):
    """Returns the new card text, or None if the card's shape is not the printer's."""
    m = re.match(r"(Category: [^\n]*\n)\n# ", text)
    if not m or text.count("\n## Open Questions\n") != 1:
        return None
    head = m.group(1) + f"Card Created Date: {today}\nCard Modified Date: {today}\nIdea Date: {idea_date}\n"
    body = text[m.end(1):]
    body = body.replace("\n## Open Questions\n", f"\n## Source Files\n{line}\n\n## Open Questions\n", 1)
    return head + body


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--apply", action="store_true", help="write the cards (default: report only)")
    args = ap.parse_args()

    drafts = {str(d["post_id"]): d for d in json.loads((OUT_DIR / f"essay_drafts_{args.tag}.json").read_text(encoding="utf-8"))}
    printed = [json.loads(l) for l in (OUT_DIR / f"essay_print_{args.tag}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    sources = {r["custom_id"]: r["params"]["messages"][0]["content"]
               for r in json.loads((OUT_DIR / f"essay_draft_requests_{args.tag}.json").read_text(encoding="utf-8"))} \
        if (OUT_DIR / f"essay_draft_requests_{args.tag}.json").exists() else {}
    if not sources:  # a round built in pieces (e.g. sample + rest): use every request file of the tag
        for p in OUT_DIR.glob(f"essay_draft_requests_{args.tag}*.json"):
            for r in json.loads(p.read_text(encoding="utf-8")):
                sources[r["custom_id"]] = r["params"]["messages"][0]["content"]
    posts, comments = load_uid_maps()
    today = date.today().isoformat()

    done, skipped, problems = 0, 0, []
    for r in printed:
        path = paths.CATALOG / r["category"] / r["target_subfolder"] / r["filename"]
        d = drafts[r["post_id"]]
        if not path.exists():
            problems.append((path.name, "card file not found"))
            continue
        text = path.read_text(encoding="utf-8")
        if "Card Created Date:" in text or "\n## Source Files\n" in text:
            skipped += 1
            continue
        line, why = source_line(d, sources.get(f"post_{r['post_id']}", ""), posts, comments)
        if why:
            problems.append((path.name, why))
            continue
        new = stamp(text, today, d["date"][:10], line)
        if new is None:
            problems.append((path.name, "card is not in the printer's shape"))
            continue
        if args.apply:
            path.write_text(new, encoding="utf-8")
        done += 1

    print(f"{'Stamped' if args.apply else 'Would stamp'}: {done} | already stamped (skipped): {skipped} | problems: {len(problems)}")
    for name, why in problems:
        print(f"  PROBLEM {name}: {why}")
    if not args.apply:
        print("(dry run — nothing written; re-run with --apply)")


if __name__ == "__main__":
    main()

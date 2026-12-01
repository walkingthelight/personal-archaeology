#!/usr/bin/env python3
"""
link_card_sources_to_uid.py

Per `Unified UID Scheme -- Spec for Code.md`: appends a `source-uid:<uid>`
field to each card's existing `## Source Files` line(s), resolved against
`source_uid_index.jsonl` (built by mint_source_uids.py). A line citing
multiple raw items (e.g. a post + its author-comment thread) gets a
comma-separated list of uids.

Only resolves citations with an unambiguous, already-established format:
  dayone      -- `Day One \\`<uuid>\\`` -- direct native-id lookup
  livejournal -- `LiveJournal post \\`<id>\\`` (+ optional `(+ author
                 comments \\`<id>\\`, ...)`), or
                 `LiveJournal comment \\`<id>\\` on post \\`<id>\\``
  gkeep / vlog / writings -- a backtick-quoted filename or relative path,
                 matched against the corpus's locator (exact relative-path
                 match first, else a unique basename match)
  ohlife      -- `OhLife YYYY-MM-DD`, matched by date -- ONLY when that
                 date maps to exactly one raw message (109 of 577 OhLife
                 dates aren't unique in the real mbox, so an ambiguous date
                 is reported, never guessed)

Deliberately NOT attempted (no raw item exists, or the citation itself is
already a known placeholder needing a human pass -- guessing here would be
worse than leaving it alone):
  chat-pitch  -- Desktop-authored from conversation, no raw source by design
  mailbox     -- no card cites this provenance yet
  unknown, and any `(multi-post)` / `(note)` / `(folder)` / `(named in
  prose)` / `(conversation)` / `(unresolved)` placeholder ident

Usage:
    python3 link_card_sources_to_uid.py            # dry run, prints a coverage report
    python3 link_card_sources_to_uid.py --apply    # writes source-uid: onto resolvable lines

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

IDEAS_DIR = paths.CATALOG
SOURCE_INDEX_PATH = paths.ARCHIVE_INDEX / "source_uid_index.jsonl"
SF_LINE_RE = re.compile(r"^- (.+?) \| ([\w-]+) \| (\w+) \| (.*)$")
PLACEHOLDER_IDENTS = {
    "(multi-post)", "(note)", "(folder)", "(named in prose)",
    "(conversation)", "(unresolved)", "(series)", "(multi-source grab bag)",
    "(resolution note)",
}
BACKTICK_RE = re.compile(r"`([^`]+)`")


def load_index():
    rows = [json.loads(l) for l in SOURCE_INDEX_PATH.open(encoding="utf-8")]
    by_native = defaultdict(dict)      # corpus -> native_id -> uid
    by_relpath = defaultdict(dict)     # corpus -> relative path -> uid
    by_basename = defaultdict(lambda: defaultdict(list))  # corpus -> basename -> [uid]
    by_date = defaultdict(lambda: defaultdict(list))      # corpus -> date -> [uid]
    prefix = {"gkeep": "GKeep/GKeep Text/", "writings": "Writings/",
              "vlog": "Vlog Transcripts/vlog transcripts/"}
    for r in rows:
        corpus, uid = r["corpus"], r["uid"]
        for nid in r["native_ids"]:
            by_native[corpus][nid] = uid
        if corpus in prefix:
            for loc in r["locators"]:
                if loc.startswith(prefix[corpus]):
                    rel = loc[len(prefix[corpus]):]
                    by_relpath[corpus][rel] = uid
                    by_basename[corpus][rel.rsplit("/", 1)[-1]].append(uid)
        if r.get("date"):
            by_date[corpus][r["date"]].append(uid)
    return by_native, by_relpath, by_basename, by_date


def resolve_dayone(ident, by_native, **_):
    m = re.search(r"`([0-9A-Fa-f]{32})`", ident)
    if not m:
        return None, "no 32-hex uuid found in ident"
    uid = by_native["dayone"].get(m.group(1).upper())
    return ([uid] if uid else None), (None if uid else "uuid not found in source index")


def resolve_livejournal(ident, by_native, **_):
    m = re.match(r"LiveJournal comment `(\d+)` on post `(\d+)`", ident)
    if m:
        cid, pid = m.group(1), m.group(2)
        uid = by_native["livejournal"].get(f"{pid}:{cid}")
        return ([uid] if uid else None), (None if uid else "comment id not found")

    m = re.match(r"LiveJournal post `(\d+)`", ident)
    if m:
        pid = m.group(1)
        uids = []
        post_uid = by_native["livejournal"].get(pid)
        if not post_uid:
            return None, "post id not found"
        uids.append(post_uid)
        rest = ident[m.end():]
        cm = re.search(r"author comments? (.+)", rest)
        if cm:
            for cid in BACKTICK_RE.findall(cm.group(1)):
                cuid = by_native["livejournal"].get(f"{pid}:{cid}")
                if cuid:
                    uids.append(cuid)
        return uids, None
    return None, "unrecognized livejournal ident format"


def resolve_by_path(corpus):
    def resolver(ident, by_native, by_relpath, by_basename, **_):
        names = BACKTICK_RE.findall(ident)
        if not names:
            return None, "no backtick-quoted filename in ident"
        name = names[0]
        uid = by_relpath[corpus].get(name)
        if uid:
            return [uid], None
        candidates = by_basename[corpus].get(name.rsplit("/", 1)[-1], [])
        if len(candidates) == 1:
            return candidates, None
        if len(candidates) > 1:
            return None, f"ambiguous -- {len(candidates)} files share that basename"
        return None, "not found in source index (file may not exist under this name)"
    return resolver


def resolve_ohlife(ident, by_date, **_):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", ident)
    if not m:
        return None, "no date found in ident"
    candidates = by_date["ohlife"].get(m.group(1), [])
    if len(candidates) == 1:
        return candidates, None
    if len(candidates) > 1:
        return None, f"ambiguous -- {len(candidates)} OhLife messages share that date"
    return None, "no OhLife message with that date"


RESOLVERS = {
    "dayone": resolve_dayone,
    "livejournal": resolve_livejournal,
    "gkeep": resolve_by_path("gkeep"),
    "vlog": resolve_by_path("vlog"),
    "writings": resolve_by_path("writings"),
    "ohlife": resolve_ohlife,
}
NOT_ATTEMPTED = {"chat-pitch", "mailbox", "unknown"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    by_native, by_relpath, by_basename, by_date = load_index()
    idx = {"by_native": by_native, "by_relpath": by_relpath, "by_basename": by_basename, "by_date": by_date}

    resolved = Counter()
    skipped_not_attempted = Counter()
    skipped_placeholder = Counter()
    failed = Counter()
    fail_examples = defaultdict(list)

    cards = sorted([_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]])
    for path in cards:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        changed = False
        new_lines = []
        for line in lines:
            m = SF_LINE_RE.match(line.rstrip("\n"))
            if not m or "source-uid:" in line:
                new_lines.append(line)
                continue
            ident, prov, scope, note = m.groups()
            if prov in NOT_ATTEMPTED:
                skipped_not_attempted[prov] += 1
                new_lines.append(line)
                continue
            if ident in PLACEHOLDER_IDENTS:
                skipped_placeholder[prov] += 1
                new_lines.append(line)
                continue
            resolver = RESOLVERS.get(prov)
            if not resolver:
                skipped_not_attempted[prov] += 1
                new_lines.append(line)
                continue
            uids, err = resolver(ident, **idx)
            if uids:
                resolved[prov] += 1
                new_line = line.rstrip("\n") + f" | source-uid:{','.join(uids)}\n"
                new_lines.append(new_line)
                changed = True
            else:
                failed[prov] += 1
                if len(fail_examples[prov]) < 3:
                    fail_examples[prov].append(f"{path.name}: `{ident}` -- {err}")
                new_lines.append(line)

        if changed and args.apply:
            path.write_text("".join(new_lines), encoding="utf-8")

    print("Resolved (would link / linked):")
    for prov, n in resolved.most_common():
        print(f"  {prov}: {n}")
    print("\nSkipped -- no raw source expected / not in scope:")
    for prov, n in skipped_not_attempted.most_common():
        print(f"  {prov}: {n}")
    print("\nSkipped -- known placeholder ident (needs a dedicated pass, not guessed):")
    for prov, n in skipped_placeholder.most_common():
        print(f"  {prov}: {n}")
    print("\nFailed to resolve (citation present but no match found):")
    for prov, n in failed.most_common():
        print(f"  {prov}: {n}")
        for ex in fail_examples[prov]:
            print(f"      {ex}")

    if not args.apply:
        print("\nDry run only -- re-run with --apply to write source-uid: onto resolvable lines.")


if __name__ == "__main__":
    main()

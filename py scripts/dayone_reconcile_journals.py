#!/usr/bin/env python3
"""One-time reconciliation of every known DayOne export into a single,
deduplicated master dataset with each entry's originating named journal
resolved.

Sources:
- Journal.json (6,878 entries, "totaldayone_07-09-2026_22-11-/" export) —
  the MASTER set already processed by the treasure-map triage pipeline
  (dayone_treasure_map.json's 4,336 hits reference these same uuids). No
  per-entry journal-name field survived this particular export.
- Seven named per-journal plain-text exports from an earlier
  ("2026.01.19. DayOne entries ") export, each file = one named journal:
  Main Journal (2,310), Musings (1,343), Pithy (891), Story Ideas (223),
  My Dream Theater (246), Texts I Didn't Send (77), Conversations (16).
- "Just The Ideas, sir..json" (321 entries) — a separate, later export not
  represented in the January per-journal folder at all.

Matching strategy: exact creation-datetime (converted to UTC) is the
primary key — Carlos's own expectation, confirmed against real data (the
first Main Journal.txt entry and the first Journal.json entry share the
identical instant: "July 15, 1997 at 11:15:00 CDT" == "1997-07-15T16:15:00Z",
CDT being UTC-5). When more than one candidate in the named-journal pool
shares the exact same datetime, the tie is broken with difflib
SequenceMatcher content similarity against the master entry's text — same
approach already established in this project's
vlog_proofread_diff_audit.py for an analogous problem.

Output:
- dayone_master.json — every Journal.json entry (uuid, utc date, text),
  each with a resolved "journal" field (a real name, or null if no
  confident match was found), PLUS any "Just The Ideas, sir." entries that
  don't already exist in Journal.json, appended as new entries.
- dayone_reconcile_audit.json — per-journal match counts, ambiguous-match
  details, and the unmatched-in-either-direction lists, for review.

Usage:
    ./dayone_reconcile_journals.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import json
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

SOURCES_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Raw Source Data/DayOne")
JOURNAL_JSON_PATH = SOURCES_DIR / "totaldayone_07-09-2026_22-11-" / "Journal.json"
JTI_JSON_PATH = SOURCES_DIR / "dayone_jtis" / "Just The Ideas, sir..json"
NAMED_EXPORTS_DIR = SOURCES_DIR / "Named Journal Exports (2026.01.19)"

OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")
MASTER_PATH = OUT_DIR / "dayone_master.json"
AUDIT_PATH = OUT_DIR / "dayone_reconcile_audit.json"

NAMED_FILES = [
    "Main Journal.txt", "Musings.txt", "Pithy.txt", "Story Ideas.txt",
    "My Dream Theater.txt", "Texts I Didn't Send.txt", "Conversations.txt",
]

TZ_OFFSETS = {
    "CDT": -5, "CST": -6, "EDT": -4, "EST": -5, "MST": -7, "MDT": -6,
    "PST": -8, "PDT": -7,
}

ENTRY_HEADER_RE = re.compile(r"(?m)^.?\tDate:\t(.+)$")


def parse_named_export(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    matches = list(ENTRY_HEADER_RE.finditer(text))
    entries = []
    for i, m in enumerate(matches):
        date_str = m.group(1).strip()
        body_start = m.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip("\n")
        dt = parse_local_datetime(date_str)
        entries.append({"date_str": date_str, "date": dt, "text": body})
    return entries


def parse_local_datetime(date_str):
    # "July 15, 1997 at 11:15:00 CDT"
    m = re.match(r"(.+) at (\d{1,2}:\d{2}:\d{2}) (\w{2,4})$", date_str)
    if not m:
        return None
    date_part, time_part, tz_abbr = m.groups()
    offset = TZ_OFFSETS.get(tz_abbr)
    if offset is None:
        return None
    try:
        naive = datetime.strptime(f"{date_part} {time_part}", "%B %d, %Y %H:%M:%S")
    except ValueError:
        return None
    return naive.replace(tzinfo=timezone(timedelta(hours=offset))).astimezone(timezone.utc)


def parse_json_export(path, journal_name=None):
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    for e in data["entries"]:
        try:
            dt = datetime.strptime(e["creationDate"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            dt = None
        entries.append({"uuid": e["uuid"], "date": dt, "text": e.get("text", ""), "journal": journal_name})
    return entries


def greedy_match_by_key(left_by_key, right_by_key, left_text, right_text):
    """Proper bipartite matching within each shared key bucket — same
    approach as vlog_proofread_diff_audit.py, needed here because a naive
    independent per-entry lookup double-assigns the same named-journal
    candidate to multiple master entries whenever several master entries
    share an exact duplicate timestamp (confirmed on real data: 2,579 of
    6,878 master entries — 37.5% — share a timestamp with at least one
    other master entry, almost certainly from a bulk-import batch that
    stamped many entries with the same synthetic time). Singleton-vs-
    singleton keys are a direct pair; anything with >1 candidate on either
    side is disambiguated by real content similarity, greedily, each item
    usable at most once.

    Returns: list of (left_item, right_item, similarity_or_None) matched
    pairs, and the set of left/right item ids left unmatched.
    """
    matched = []
    used_left, used_right = set(), set()
    all_keys = set(left_by_key) | set(right_by_key)
    ambiguous_details = []

    for key in all_keys:
        lefts = left_by_key.get(key, [])
        rights = right_by_key.get(key, [])
        if not lefts or not rights:
            continue
        if len(lefts) == 1 and len(rights) == 1:
            matched.append((lefts[0], rights[0], None))
            used_left.add(id(lefts[0]))
            used_right.add(id(rights[0]))
            continue

        pairs = []
        for l in lefts:
            for r in rights:
                score = SequenceMatcher(None, left_text(l), right_text(r)).ratio()
                pairs.append((score, l, r))
        pairs.sort(key=lambda t: -t[0])
        chosen = []
        seen_l, seen_r = set(), set()
        for score, l, r in pairs:
            if id(l) in seen_l or id(r) in seen_r:
                continue
            seen_l.add(id(l))
            seen_r.add(id(r))
            chosen.append((l, r, score))
        for l, r, score in chosen:
            matched.append((l, r, score))
            used_left.add(id(l))
            used_right.add(id(r))
        ambiguous_details.append({
            "key": str(key),
            "left_count": len(lefts), "right_count": len(rights),
            "chosen": [{"score": round(s, 3)} for _, _, s in chosen],
        })

    return matched, used_left, used_right, ambiguous_details


def main():
    print("Parsing named per-journal exports...")
    named_by_date = {}
    named_counts = {}
    for fname in NAMED_FILES:
        journal_name = fname[:-4]
        entries = parse_named_export(NAMED_EXPORTS_DIR / fname)
        named_counts[journal_name] = len(entries)
        parse_failures = sum(1 for e in entries if e["date"] is None)
        print(f"  {journal_name}: {len(entries)} entries ({parse_failures} date-parse failures)")
        for e in entries:
            if e["date"] is None:
                continue
            e["journal"] = journal_name
            named_by_date.setdefault(e["date"], []).append(e)

    print("\nParsing master Journal.json...")
    master = parse_json_export(JOURNAL_JSON_PATH)
    print(f"  {len(master)} entries")
    master_by_date = {}
    for e in master:
        if e["date"]:
            master_by_date.setdefault(e["date"], []).append(e)

    print("\nParsing Just The Ideas, sir..json...")
    jti_entries = parse_json_export(JTI_JSON_PATH, journal_name="Just The Ideas")
    print(f"  {len(jti_entries)} entries")

    print("\nMatching master entries against named-journal pool (proper bipartite match per timestamp bucket)...")
    matched, used_master, used_named, ambiguous_details = greedy_match_by_key(
        master_by_date, named_by_date, lambda e: e["text"], lambda e: e["text"]
    )
    for m_entry, named_entry, score in matched:
        m_entry["journal"] = named_entry["journal"]

    exact_single = sum(1 for _, _, s in matched if s is None)
    disambiguated = sum(1 for _, _, s in matched if s is not None)
    unmatched = sum(1 for e in master if id(e) not in used_master)
    print(f"  exact single-candidate match: {exact_single}")
    print(f"  same-timestamp multi-candidate, disambiguated by content similarity: {disambiguated}")
    print(f"  master entries with no matching timestamp in the named pool at all: {unmatched}")

    named_total = sum(len(v) for v in named_by_date.values())
    named_unused = named_total - len(used_named)
    print(f"  named-journal entries never claimed by any master entry: {named_unused} (out of {named_total})")

    print("\nReconciling Just The Ideas, sir..json against the master set...")
    master_by_uuid = {e["uuid"]: e for e in master}
    jti_already_in_master = 0
    jti_remaining = []
    for jti_e in jti_entries:
        if jti_e["uuid"] in master_by_uuid:
            master_by_uuid[jti_e["uuid"]]["journal"] = "Just The Ideas"
            jti_already_in_master += 1
        else:
            jti_remaining.append(jti_e)

    # Remaining (no uuid match): same proper bipartite match by date, against
    # only the master entries not already claimed above.
    jti_by_date = {}
    for e in jti_remaining:
        if e["date"]:
            jti_by_date.setdefault(e["date"], []).append(e)
    unclaimed_master_by_date = {}
    for e in master:
        if e["journal"] is None and e["date"]:
            unclaimed_master_by_date.setdefault(e["date"], []).append(e)

    jti_matched, jti_used_master, jti_used_jti, _ = greedy_match_by_key(
        unclaimed_master_by_date, jti_by_date, lambda e: e["text"], lambda e: e["text"]
    )
    for m_entry, jti_e, score in jti_matched:
        m_entry["journal"] = "Just The Ideas"
    jti_already_in_master += len(jti_matched)

    jti_new_entries = [e for e in jti_remaining if id(e) not in jti_used_jti]
    print(f"  already present in master (by uuid, then by date+content match): {jti_already_in_master}")
    print(f"  genuinely new, added to master: {len(jti_new_entries)}")

    final_master = master + jti_new_entries

    resolved_journal_counts = {}
    for e in final_master:
        j = e["journal"] or "(unmatched)"
        resolved_journal_counts[j] = resolved_journal_counts.get(j, 0) + 1

    print("\nFinal per-journal breakdown in the comprehensive dataset:")
    for j, n in sorted(resolved_journal_counts.items(), key=lambda t: -t[1]):
        print(f"  {n:5d}  {j}")

    out_master = [
        {"uuid": e["uuid"], "date": e["date"].isoformat() if e["date"] else None, "journal": e["journal"], "text": e["text"]}
        for e in final_master
    ]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MASTER_PATH.write_text(json.dumps(out_master, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {MASTER_PATH} ({len(out_master)} entries)")

    audit = {
        "named_export_counts": named_counts,
        "match_stats": {
            "exact_single_candidate": exact_single,
            "disambiguated_by_content_similarity": disambiguated,
            "unmatched_master_no_timestamp_candidate": unmatched,
            "named_journal_entries_never_claimed": named_unused,
        },
        "ambiguous_buckets": ambiguous_details,
        "jti_already_in_master": jti_already_in_master,
        "jti_new_entries_added": len(jti_new_entries),
        "final_journal_counts": resolved_journal_counts,
    }
    AUDIT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {AUDIT_PATH}")


if __name__ == "__main__":
    main()

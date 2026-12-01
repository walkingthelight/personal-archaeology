#!/usr/bin/env python3
"""
Series & duplicate detector for the LiveJournal Treasure Map backlog.

Problem: the treasure-map triage classifies each post/comment independently
(no memory across entries), so it can't know that a high-ranking hit is
(a) already covered by an existing archive entry catalogued under a
different bucket, or (b) one part of a numbered series whose other parts
may or may not also be flagged. Both cases surfaced by hand during the
2026-08-03 vignette in-house pass (post `548711` turned out to be the
undetected fourth part of the existing *Mining* essay; posts `224598`/
`225331` turned out to be undetected parts 3-4 of a "Bear Pride" series
whose parts 1-2 were never located) after burning real read-and-judge
time to discover both. This is a cheap, local, non-API, mechanical
pre-pass meant to catch both patterns before a human read, per the
2026-08-03 decision to try mechanical detection (Option 1) before
reaching for a second Batch API pass (Option 2, not attempted here).

Detects, over the primary-bucket entries in treasure_map.json (default
bucket: vignette; pass --bucket to target a different one):

  1. SERIES membership - subject-line numbering patterns ("pt 3", "part 4",
     "chapter 2", "#3", etc.) and explicit intra-LJ hyperlinks in raw_html
     (paladincub21.livejournal.com/<postid>.html) that point at sibling
     posts. Posts are grouped into series clusters via a union-find over
     both signals.

  2. ALREADY-CATALOGUED entries - any post ID already cited in backticks
     anywhere in the existing archive's .md files (matching the
     established citation convention, e.g. "post `548711`"). These can be
     skipped entirely without reading the source.

  3. POSSIBLE FUZZY DUPLICATES - subject line vs. every existing archive
     file's title (first "# " header), via difflib. Flagged for human
     confirmation, not auto-skipped (unlike #2, which is a certain hit).

Output: treasuremap_series_duplicate_report.json (machine-readable) and
treasuremap_series_duplicate_report.md (human-readable), both written to
the treasure_map/ folder alongside the other pipeline deliverables.

Usage:
    ./treasuremap_series_duplicate_check.py [--bucket vignette]

Project: Personal Archaeology — Phase A support
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import difflib
import json
import re
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

TREASURE_MAP_DIR = paths.EXCAVATION_TOOLS / "treasure_map"
INDEX_PATH = TREASURE_MAP_DIR / "treasure_map.json"
POSTS_DIR = paths.RAW_SOURCE_DATA / "LiveJournal" / "export" / "posts-json"
IDEAS_DIR = paths.CATALOG
def report_paths(bucket):
    slug = bucket.replace(" ", "_")
    return (
        TREASURE_MAP_DIR / f"treasuremap_series_duplicate_report_{slug}.json",
        TREASURE_MAP_DIR / f"treasuremap_series_duplicate_report_{slug}.md",
    )

SERIES_PATTERNS = [
    re.compile(r"\bpt\.?\s*(\d+)\b", re.I),
    re.compile(r"\bpart\s*(\d+)\b", re.I),
    re.compile(r"\bchapter\s*(\d+)\b", re.I),
    re.compile(r"#(\d+)\b"),
]
LJ_LINK_PATTERN = re.compile(r"paladincub21\.livejournal\.com/(\d+)\.html")
BACKTICK_ID_PATTERN = re.compile(r"`(\d{4,7})`")

# Subject-vs-title fuzzy match floor for a "possible duplicate" flag.
# Chosen conservatively (higher than a casual guess) after eyeballing that
# titles are often deliberately reworded/evocative rather than literal
# copies of the LJ subject line - a looser threshold produced too much
# noise in a manual spot check. Revisit if the real report comes back
# either empty or overwhelming.
SIMILARITY_THRESHOLD = 0.55


def series_key(subject):
    """Return (normalized base title with numbering stripped, number) or
    (None, None) if no series-numbering pattern is found."""
    for pat in SERIES_PATTERNS:
        m = pat.search(subject)
        if m:
            base = pat.sub("", subject).strip(" -:\u2014")
            base = re.sub(r"\s+", " ", base).lower()
            return base, int(m.group(1))
    return None, None


def load_index(bucket):
    data = json.loads(INDEX_PATH.read_text())
    return [d for d in data if d.get("primary_bucket") == bucket]


def load_post(post_id):
    path = POSTS_DIR / f"{post_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def scan_existing_archive():
    """Walk every .md file under Ideas/, collecting (a) all post IDs cited
    in backticks anywhere in the text, and (b) every file's title (first
    '# ' header) with its path, for fuzzy matching."""
    cited_ids = defaultdict(list)  # post_id (str) -> [archive file paths]
    titles = []  # (title, path)
    for md_path in [_p for _p in IDEAS_DIR.rglob("*.md") if _p.relative_to(IDEAS_DIR).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        try:
            text = md_path.read_text()
        except Exception:
            continue
        for m in BACKTICK_ID_PATTERN.finditer(text):
            cited_ids[m.group(1)].append(str(md_path))
        title_match = re.search(r"^#\s+(.+)$", text, re.M)
        if title_match:
            titles.append((title_match.group(1).strip(), str(md_path)))
    return cited_ids, titles


def find_fuzzy_duplicates(subject, titles):
    matches = []
    for title, path in titles:
        ratio = difflib.SequenceMatcher(None, subject.lower(), title.lower()).ratio()
        if ratio >= SIMILARITY_THRESHOLD:
            matches.append({"title": title, "path": path, "similarity": round(ratio, 2)})
    matches.sort(key=lambda m: -m["similarity"])
    return matches


def union_find_series(entries_by_id):
    """Group post IDs into series clusters via subject-numbering base-title
    matches and explicit intra-LJ hyperlinks."""
    parent = {pid: pid for pid in entries_by_id}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    base_groups = defaultdict(list)
    for pid, info in entries_by_id.items():
        base, _num = series_key(info["subject"])
        if base:
            base_groups[base].append(pid)
    for group in base_groups.values():
        for pid in group[1:]:
            union(pid, group[0])

    for pid, info in entries_by_id.items():
        for linked_id in info["linked_ids"]:
            if linked_id in entries_by_id:
                union(pid, linked_id)

    clusters = defaultdict(list)
    for pid in entries_by_id:
        clusters[find(pid)].append(pid)
    return {root: members for root, members in clusters.items() if len(members) > 1}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", default="vignette")
    args = ap.parse_args()

    report_json, report_md = report_paths(args.bucket)

    hits = load_index(args.bucket)
    print(f"Loaded {len(hits)} '{args.bucket}' entries from treasure_map.json")

    cited_ids, titles = scan_existing_archive()
    print(
        f"Scanned archive: {len(cited_ids)} distinct post IDs already cited, "
        f"{len(titles)} existing idea files"
    )

    entries_by_id = {}
    already_catalogued = []
    fuzzy_flagged = []
    missing_source = []

    for hit in hits:
        pid = str(hit["post_id"])
        if pid in cited_ids:
            already_catalogued.append(
                {
                    "post_id": pid,
                    "word_count": hit["word_count"],
                    "already_in": cited_ids[pid],
                }
            )
            continue  # confirmed duplicate - no need to fetch source

        post = load_post(hit["post_id"])
        if post is None:
            missing_source.append(pid)
            continue

        subject = post["post"].get("subject", "") or ""
        raw_html = post["post"].get("raw_html", "") or ""
        linked_ids = LJ_LINK_PATTERN.findall(raw_html)

        entries_by_id[pid] = {
            "subject": subject,
            "word_count": hit["word_count"],
            "linked_ids": linked_ids,
            "date": post["post"].get("date"),
        }

        fuzzy = find_fuzzy_duplicates(subject, titles)
        if fuzzy:
            fuzzy_flagged.append(
                {
                    "post_id": pid,
                    "subject": subject,
                    "word_count": hit["word_count"],
                    "candidates": fuzzy[:3],
                }
            )

    series_clusters = union_find_series(entries_by_id)

    report = {
        "bucket": args.bucket,
        "total_entries": len(hits),
        "already_catalogued_count": len(already_catalogued),
        "already_catalogued": already_catalogued,
        "fuzzy_flagged_count": len(fuzzy_flagged),
        "fuzzy_flagged": fuzzy_flagged,
        "series_cluster_count": len(series_clusters),
        "series_clusters": [
            {
                "post_ids": members,
                "subjects": {pid: entries_by_id[pid]["subject"] for pid in members},
                "word_counts": {pid: entries_by_id[pid]["word_count"] for pid in members},
            }
            for members in series_clusters.values()
        ],
        "missing_source_files": missing_source,
    }
    report_json.write_text(json.dumps(report, indent=2))

    lines = [
        f"# Treasure Map series/duplicate check \u2014 bucket: {args.bucket}",
        "",
        f"- Total flagged entries checked: {len(hits)}",
        f"- Already catalogued elsewhere in the archive (skip on read): {len(already_catalogued)}",
        f"- Possible fuzzy-match duplicates (confirm before writing up): {len(fuzzy_flagged)}",
        f"- Series clusters detected (read/write up together): {len(series_clusters)}",
        f"- Source files not found on disk: {len(missing_source)}",
        "",
        "## Already catalogued (skip on next read pass)",
    ]
    for item in already_catalogued:
        names = ", ".join(Path(p).name for p in item["already_in"])
        lines.append(f"- `{item['post_id']}` ({item['word_count']} words) \u2014 cited in: {names}")

    lines.append("\n## Series clusters (read/write up together, not separately)")
    for cluster in report["series_clusters"]:
        lines.append(f"\n- Cluster: {', '.join(cluster['post_ids'])}")
        for pid in cluster["post_ids"]:
            lines.append(
                f"    - `{pid}` ({cluster['word_counts'][pid]} words): "
                f"{cluster['subjects'][pid]!r}"
            )

    lines.append("\n## Possible fuzzy-match duplicates (confirm before writing up)")
    for item in fuzzy_flagged:
        lines.append(f"\n- `{item['post_id']}` ({item['word_count']} words): {item['subject']!r}")
        for cand in item["candidates"]:
            lines.append(
                f"    - {cand['similarity']} match -> {cand['title']} "
                f"({Path(cand['path']).name})"
            )

    if missing_source:
        lines.append("\n## Source files not found")
        for pid in missing_source:
            lines.append(f"- `{pid}`")

    report_md.write_text("\n".join(lines))
    print(f"Wrote {report_json}")
    print(f"Wrote {report_md}")


if __name__ == "__main__":
    main()

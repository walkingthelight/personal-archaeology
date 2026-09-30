#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_dedupe_recommend.py. Not maintained; may reference paths or services that no longer exist.
"""Recommend keep/delete choices within Rename Simulation duplicate/collision
clusters, gated on page count.

Every row in Rename Simulation carrying a "LIKELY DUPLICATE" or "COLLISION"
flag is grouped by (Category, Proposed Filename) - the same grouping the
sheet's own collision detection uses. Within each cluster, members are then
sub-grouped by exact page count (from Sheet Music Inventory): only a
sub-group with 2+ files sharing the same page count is treated as candidate
copies of the same content and gets an automated keep/delete recommendation.
A cluster whose members have differing page counts is a set of different
arrangements/editions, not true duplicates - those are left as "MANUAL
REVIEW" with no recommendation, never auto-deleted. This mirrors what the
size-ratio spot check found in this library (e.g. three "Bohemian Rhapsody"
files at 8/9/34 pages are different arrangements, not scan-quality tiers of
one file).

Matching page counts alone isn't quite enough, though: a page-count-matched
"Watermark" pair turned out to be a piano-vocal arrangement and an unrelated
solo arrangement that both happened to be 2 pages. So each page-count-matched
sub-group is also checked for page-1 physical dimensions (the PDF MediaBox).
A scan of the same document at a different resolution keeps the same page
size; two different documents usually don't. A relative width/height ratio
above DIMENSION_MISMATCH_RATIO (calibrated against this library: 69 of 73
genuine-duplicate sub-groups fall within 1.17x just from ordinary Letter/A4
scan variance, while true mismatches like Watermark and Colors of the Wind
sit at 1.35x-2.0x - well clear of that band) downgrades the sub-group to
MANUAL REVIEW instead of an automated recommendation.

Dimensions can still agree by coincidence: "The Longest Time" (TTBB, Tom
Gentry arrangement) passed both gates as a 5-page, near-identical-dimension
pair, but the two files are actually different publisher printings of the
same arrangement - one has a boxed logo header, the other doesn't. So each
surviving sub-group gets one more check, on the actual rendered page-1
content rather than its metadata:
  - if every member's page 1 is a raster scan, compare a 16x16 grayscale
    average-hash (aHash) of that image pairwise across the group; a large
    Hamming distance means the pages don't look alike
  - if every member's page 1 has real extracted text instead, compare that
    text pairwise with difflib's SequenceMatcher ratio
  - if the group mixes scanned and text-based pages, no consistent check can
    be run at all
Thresholds (IMAGE_HASH_MISMATCH_BITS, TEXT_SIMILARITY_MISMATCH_RATIO) were
calibrated against every sub-group that survived the first two gates in this
library: confirmed-identical pairs cluster at 0-0.8% hash difference / 87-
100% text similarity, while real mismatches (including "The Longest Time")
sit at 16.8%+ hash difference / 25-52% text similarity - a wide gap on both
signals, so a conservative cutoff in the middle of each gap catches real
mismatches without flagging ordinary OCR/compression noise.

Within a page-count-matched sub-group, the keep candidate is chosen by:
  1. has_text - a real/OCR'd text layer beats a raw image scan with none
  2. avg_megapixels_per_page - among scans, a higher-resolution scan wins
  3. file size - final tiebreaker only, never the primary signal (a bloated,
     poorly-compressed scan can outsize a cleaner one of the same content)

This script only reads PDFs and the workbook - it never deletes, renames, or
modifies any file. Output is a report for manual confirmation before any
deletion happens.

Usage:
    python3 smi_dedupe_recommend.py
        Writes dedupe_report.md and dedupe_report.csv to the project folder.
"""
import csv
import os
import re
import sys
from collections import defaultdict

import difflib

import openpyxl
import pypdf
from PIL import Image

PROJECT_DIR = (
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/sheet_music_inventory"
)
WORKBOOK = os.path.join(PROJECT_DIR, "Sheet_Music_Inventory v2.xlsx")
LIBRARY_ROOT = os.path.join(PROJECT_DIR, "Sheet Music Box")
REPORT_MD = os.path.join(PROJECT_DIR, "dedupe_report.md")
REPORT_CSV = os.path.join(PROJECT_DIR, "dedupe_report.csv")

TEXT_CHARS_PER_PAGE_THRESHOLD = 20  # below this, treat the page as having no real text layer
DIMENSION_MISMATCH_RATIO = 1.3  # max/min page-1 width or height ratio above which we bail to manual review
AHASH_SIZE = 16  # 16x16 -> 256-bit average hash
IMAGE_HASH_MISMATCH_BITS = 26  # ~10% of 256 bits; confirmed dupes sit at 0-2 bits, mismatches at 43+
TEXT_SIMILARITY_MISMATCH_RATIO = 0.70  # confirmed dupes sit at 0.87-1.0, mismatches at 0.25-0.52


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def resolve_path(folder, filename):
    if folder == "(root)":
        return os.path.join(LIBRARY_ROOT, filename)
    return os.path.join(LIBRARY_ROOT, folder, filename)


def load_data():
    wb = openpyxl.load_workbook(WORKBOOK, read_only=True, data_only=True)
    inv_rows = list(wb["Sheet Music Inventory"].iter_rows(values_only=True))[1:]
    sim_rows = list(wb["Rename Simulation"].iter_rows(values_only=True))[1:]
    # Row N in Sheet Music Inventory and Row N in Rename Simulation refer to the same file.
    inv_by_row = {i: r for i, r in enumerate(inv_rows, start=2)}
    return inv_by_row, sim_rows


def cluster_flagged_rows(sim_rows):
    clusters = defaultdict(list)
    for r in sim_rows:
        row_n, cur, subj, cat, proposed, flags, size = r
        if flags and ("DUPLICATE" in flags or "COLLISION" in flags):
            key = (cat, norm(proposed))
            clusters[key].append(
                {"row": row_n, "cur": cur, "flags": flags, "proposed": proposed, "size": size}
            )
    return clusters


def page1_dimensions(path):
    try:
        reader = pypdf.PdfReader(path)
        mb = reader.pages[0].mediabox
        return round(float(mb.width), 1), round(float(mb.height), 1)
    except Exception:
        return None


def dimension_mismatch(group_paths):
    """Returns (mismatch: bool, max_ratio: float|None) for a page-count-matched group."""
    dims = [page1_dimensions(p) for p in group_paths]
    dims = [d for d in dims if d is not None]
    if len(dims) < 2:
        return False, None
    widths = [w for w, h in dims]
    heights = [h for w, h in dims]
    max_ratio = max(max(widths) / min(widths), max(heights) / min(heights))
    return max_ratio > DIMENSION_MISMATCH_RATIO, round(max_ratio, 3)


def page1_image_and_text(path):
    try:
        reader = pypdf.PdfReader(path)
        page = reader.pages[0]
        imgs = list(page.images)
        img = imgs[0].image if imgs else None
        text = (page.extract_text() or "").strip()
        return img, text
    except Exception:
        return None, None


def ahash(img, size=AHASH_SIZE):
    g = img.convert("L").resize((size, size), Image.LANCZOS)
    pixels = list(g.getdata())
    avg = sum(pixels) / len(pixels)
    return "".join("1" if p > avg else "0" for p in pixels)


def hamming(a, b):
    return sum(c1 != c2 for c1, c2 in zip(a, b))


def content_mismatch(group_paths):
    """Returns (mismatch: bool, detail: str) comparing actual page-1 content
    (image or text) pairwise across a page-count-and-dimension-matched group."""
    pairs = [page1_image_and_text(p) for p in group_paths]
    imgs = [img for img, text in pairs]
    texts = [text for img, text in pairs]

    if all(img is not None for img in imgs):
        hashes = [ahash(img) for img in imgs]
        max_dist = max(
            hamming(hashes[i], hashes[j])
            for i in range(len(hashes))
            for j in range(i + 1, len(hashes))
        )
        pct = round(max_dist / (AHASH_SIZE * AHASH_SIZE) * 100, 1)
        if max_dist > IMAGE_HASH_MISMATCH_BITS:
            return True, f"page-1 images differ visually (up to {pct}% of pixels flipped)"
        return False, f"page-1 images match visually ({pct}% difference)"

    if all(t for t in texts):
        min_ratio = min(
            difflib.SequenceMatcher(None, texts[i], texts[j]).ratio()
            for i in range(len(texts))
            for j in range(i + 1, len(texts))
        )
        pct = round(min_ratio * 100, 1)
        if min_ratio < TEXT_SIMILARITY_MISMATCH_RATIO:
            return True, f"page-1 text differs (only {pct}% similar)"
        return False, f"page-1 text matches ({pct}% similar)"

    return True, "could not run a consistent content check (mixed scan/digital-text pages in group)"


def quality_score(path):
    try:
        reader = pypdf.PdfReader(path)
    except Exception as e:
        return {"error": str(e)}
    n_pages = len(reader.pages)
    if n_pages == 0:
        return {"error": "zero pages"}
    text_chars = 0
    image_pixels = 0
    image_count = 0
    for page in reader.pages:
        try:
            text_chars += len((page.extract_text() or "").strip())
        except Exception:
            pass
        try:
            for img in page.images:
                w, h = img.image.size
                image_pixels += w * h
                image_count += 1
        except Exception:
            pass
    return {
        "text_chars_per_page": round(text_chars / n_pages, 1),
        "has_text": (text_chars / n_pages) >= TEXT_CHARS_PER_PAGE_THRESHOLD,
        "avg_megapixels_per_page": round(image_pixels / n_pages / 1_000_000, 2),
        "image_count": image_count,
    }


def rank(group):
    def sort_key(m):
        q = m["quality"]
        return (
            bool(q.get("has_text", False)),
            q.get("avg_megapixels_per_page", 0) or 0,
            m["size"] or 0,
        )

    return sorted(group, key=sort_key, reverse=True)


def main():
    if not os.path.isfile(WORKBOOK):
        sys.exit(f"Workbook not found: {WORKBOOK}")

    inv_by_row, sim_rows = load_data()
    clusters = cluster_flagged_rows(sim_rows)
    print(f"{len(clusters)} flagged clusters found in Rename Simulation")

    report_rows = []
    n_auto_clusters = 0
    n_manual_clusters = 0
    n_dimension_mismatch = 0
    n_content_mismatch = 0

    for (cat, proposed_norm), members in clusters.items():
        for m in members:
            inv = inv_by_row[m["row"]]
            m["folder"] = inv[0]
            m["pages"] = inv[3]

        by_pages = defaultdict(list)
        for m in members:
            by_pages[m["pages"]].append(m)

        cluster_label = members[0]["proposed"]

        for pages, group in by_pages.items():
            if len(group) < 2:
                m = group[0]
                report_rows.append(
                    {
                        "category": cat,
                        "cluster": cluster_label,
                        "row": m["row"],
                        "folder": m["folder"],
                        "current_filename": m["cur"],
                        "pages": pages,
                        "size_bytes": m["size"],
                        "has_text": "",
                        "avg_megapixels_per_page": "",
                        "recommendation": "MANUAL REVIEW",
                        "reason": "unique page count within cluster - likely a different arrangement/edition, not a true duplicate",
                    }
                )
                n_manual_clusters += 1
                continue

            group_paths = [resolve_path(m["folder"], m["cur"]) for m in group]
            mismatch, max_ratio = dimension_mismatch(group_paths)
            if mismatch:
                n_dimension_mismatch += 1
                for m in group:
                    report_rows.append(
                        {
                            "category": cat,
                            "cluster": cluster_label,
                            "row": m["row"],
                            "folder": m["folder"],
                            "current_filename": m["cur"],
                            "pages": pages,
                            "size_bytes": m["size"],
                            "has_text": "",
                            "avg_megapixels_per_page": "",
                            "recommendation": "MANUAL REVIEW",
                            "reason": (
                                f"page count matches but page-1 dimensions differ by up to "
                                f"{max_ratio}x - likely a different arrangement/edition despite "
                                f"matching page count"
                            ),
                        }
                    )
                continue

            mismatch, detail = content_mismatch(group_paths)
            if mismatch:
                n_content_mismatch += 1
                for m in group:
                    report_rows.append(
                        {
                            "category": cat,
                            "cluster": cluster_label,
                            "row": m["row"],
                            "folder": m["folder"],
                            "current_filename": m["cur"],
                            "pages": pages,
                            "size_bytes": m["size"],
                            "has_text": "",
                            "avg_megapixels_per_page": "",
                            "recommendation": "MANUAL REVIEW",
                            "reason": (
                                f"page count and dimensions match but {detail} - likely a "
                                f"different edition/printing of the same piece despite matching "
                                f"page count and page size"
                            ),
                        }
                    )
                continue

            n_auto_clusters += 1
            for m, path in zip(group, group_paths):
                m["quality"] = quality_score(path)

            ranked = rank(group)
            for i, m in enumerate(ranked):
                q = m["quality"]
                if "error" in q:
                    recommendation = "MANUAL REVIEW"
                    reason = f"could not read PDF for quality check: {q['error']}"
                else:
                    recommendation = "KEEP" if i == 0 else "DELETE (candidate)"
                    reason = (
                        f"{'has' if q.get('has_text') else 'no'} text layer, "
                        f"{q.get('avg_megapixels_per_page', 0)} MP/page avg image resolution"
                    )
                report_rows.append(
                    {
                        "category": cat,
                        "cluster": cluster_label,
                        "row": m["row"],
                        "folder": m["folder"],
                        "current_filename": m["cur"],
                        "pages": pages,
                        "size_bytes": m["size"],
                        "has_text": q.get("has_text", ""),
                        "avg_megapixels_per_page": q.get("avg_megapixels_per_page", ""),
                        "recommendation": recommendation,
                        "reason": reason,
                    }
                )

    # --- CSV ---
    with open(REPORT_CSV, "w", newline="", encoding="utf-8") as f:
        fieldnames = [
            "category",
            "cluster",
            "row",
            "folder",
            "current_filename",
            "pages",
            "size_bytes",
            "has_text",
            "avg_megapixels_per_page",
            "recommendation",
            "reason",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(report_rows)

    # --- Markdown ---
    n_keep = sum(1 for r in report_rows if r["recommendation"] == "KEEP")
    n_delete = sum(1 for r in report_rows if r["recommendation"] == "DELETE (candidate)")
    n_manual = sum(1 for r in report_rows if r["recommendation"] == "MANUAL REVIEW")

    with open(REPORT_MD, "w", encoding="utf-8") as f:
        f.write("# Duplicate Cleanup Recommendations\n\n")
        f.write(
            "Advisory report only - no files were modified or deleted. "
            "Review DELETE candidates before removing anything.\n\n"
        )
        f.write(
            f"- {len(clusters)} flagged clusters ({n_auto_clusters} sub-groups passed all three gates "
            f"(page count, page dimensions, page-1 content) and got an automated recommendation; "
            f"{n_manual_clusters} had no page-count match at all; {n_dimension_mismatch} matched on "
            f"page count but failed the dimension check; {n_content_mismatch} matched page count and "
            f"dimensions but failed the page-1 content check - all three failure modes go to manual "
            f"review, never an automated delete)\n"
        )
        f.write(f"- {n_keep} KEEP, {n_delete} DELETE (candidate), {n_manual} MANUAL REVIEW\n\n")

        by_cluster = defaultdict(list)
        for r in report_rows:
            by_cluster[(r["category"], r["cluster"])].append(r)

        for (cat, cluster), rows in sorted(by_cluster.items()):
            f.write(f"## {cat} / {cluster}\n\n")
            for r in sorted(rows, key=lambda x: (-x["pages"], x["row"])):
                f.write(
                    f"- **{r['recommendation']}** — row {r['row']}, "
                    f"`{r['folder']}/{r['current_filename']}` "
                    f"({r['pages']} pages, {r['size_bytes']:,} bytes"
                    + (
                        f", text={r['has_text']}, {r['avg_megapixels_per_page']} MP/page"
                        if r["has_text"] != ""
                        else ""
                    )
                    + f") — {r['reason']}\n"
                )
            f.write("\n")

    print(
        f"\n{n_keep} KEEP, {n_delete} DELETE (candidate), {n_manual} MANUAL REVIEW "
        f"({n_dimension_mismatch} caught by the dimension check, "
        f"{n_content_mismatch} caught by the page-1 content check)"
    )
    print(f"Wrote {REPORT_CSV}")
    print(f"Wrote {REPORT_MD}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Compares two CSVs produced by hash_one_root.py, entirely offline - no drive
access at all. Matches by SHA-256 (full content hash), reporting what's in
both, what's only in A, and what's only in B.

Usage:
    python3 compare_hash_lists.py --a m2_01_hashes.csv --a-label M2_01 \\
        --b newspare_hashes.csv --b-label NewSpare --out compare_result.csv

Project: M2_01 Photos → NewSpare
Status: paused
Needs: stdlib only
"""

import argparse
import csv
from collections import defaultdict


def load(path):
    by_digest = defaultdict(list)
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            by_digest[row["sha256"]].append(row)
    return by_digest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="First hash-list CSV")
    ap.add_argument("--b", required=True, help="Second hash-list CSV")
    ap.add_argument("--a-label", default="A")
    ap.add_argument("--b-label", default="B")
    ap.add_argument("--out", default="compare_result.csv")
    args = ap.parse_args()

    print(f"Loading {args.a} ({args.a_label})...")
    a = load(args.a)
    print(f"  {sum(len(v) for v in a.values())} files, {len(a)} distinct hashes")

    print(f"Loading {args.b} ({args.b_label})...")
    b = load(args.b)
    print(f"  {sum(len(v) for v in b.values())} files, {len(b)} distinct hashes")

    a_digests = set(a.keys())
    b_digests = set(b.keys())

    common = a_digests & b_digests
    a_only = a_digests - b_digests
    b_only = b_digests - a_digests

    print()
    print("=" * 60)
    print(f"Matched (same content, present in both): {len(common)} distinct files")
    print(f"Only in {args.a_label}: {len(a_only)} distinct files")
    print(f"Only in {args.b_label}: {len(b_only)} distinct files")
    print("=" * 60)

    with open(args.out, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["status", "sha256", "size_bytes", "path", "mtime"])
        for d in sorted(a_only):
            for row in a[d]:
                writer.writerow([f"ONLY_IN_{args.a_label}", d, row["size_bytes"], row["relative_path"], row["mtime"]])
        for d in sorted(b_only):
            for row in b[d]:
                writer.writerow([f"ONLY_IN_{args.b_label}", d, row["size_bytes"], row["relative_path"], row["mtime"]])

    print(f"\nDetails (only-in-A / only-in-B rows) written to: {args.out}")
    print(f"(Matched files aren't written out in detail - only the counts above - since there's nothing to act on for those.)")


if __name__ == "__main__":
    main()

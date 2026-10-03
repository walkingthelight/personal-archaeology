#!/usr/bin/env python3
"""
Companion to compare_hash_lists.py. Where that script reports counts and the
only-in-one-side files, this one lists the opposite: every file in --a whose
exact content (sha256) is confirmed present in --b, i.e. safe deletion
candidates from A because a verified byte-identical copy already exists in B.
Read-only, no drive access, no deletion - just produces the candidate list
and total reclaimable size for review.

Usage:
    python3 list_confirmed_duplicates.py --a m2_01_hashes.csv --b newspare_hashes.csv \\
        --out confirmed_duplicates.csv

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
    ap.add_argument("--a", required=True, help="Hash-list CSV to find deletion candidates in")
    ap.add_argument("--b", required=True, help="Hash-list CSV to confirm duplicates against")
    ap.add_argument("--out", default="confirmed_duplicates.csv")
    args = ap.parse_args()

    a = load(args.a)
    b = load(args.b)
    b_digests = set(b.keys())

    rows = []
    total_size = 0
    for digest, entries in a.items():
        if digest in b_digests:
            match = b[digest][0]
            for row in entries:
                rows.append([row["relative_path"], row["size_bytes"], digest, match["relative_path"]])
                total_size += int(row["size_bytes"])

    rows.sort(key=lambda r: r[0])

    with open(args.out, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["a_relative_path", "size_bytes", "sha256", "confirmed_match_in_b"])
        writer.writerows(rows)

    print(f"{len(rows)} confirmed-duplicate files, {total_size:,} bytes ({total_size / (1024**3):.2f} GB) reclaimable")
    print(f"Written to: {args.out}")


if __name__ == "__main__":
    main()

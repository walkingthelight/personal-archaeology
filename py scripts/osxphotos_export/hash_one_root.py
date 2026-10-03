#!/usr/bin/env python3
"""
Hashes every file under a single root and saves results to a CSV, one row at
a time - written and flushed to disk immediately after each file, not held
in memory and written at the end. If the process crashes (e.g. another
kernel panic) or is interrupted, rerunning the exact same command resumes
from where it left off instead of starting over: it reads whatever's already
in the output CSV and skips those files.

Each file is hashed in a background thread with a timeout (default 120s).
If a file's read hangs (e.g. a bad sector causing the drive to stop
responding), the main loop gives up on that one file after the timeout and
moves on to the next, instead of the whole run hanging indefinitely. The
stuck thread is abandoned (daemon thread; doesn't block process exit) rather
than force-killed, since Python can't interrupt a blocking OS-level read.

Designed to be run against ONE drive at a time - never touches a second
drive, so it can't trigger the kind of concurrent multi-bay contention
that's been implicated in the enclosure's kernel panics.

Usage:
    python3 hash_one_root.py --root /Volumes/M2_01/Photos/Photos\\ Library.photoslibrary/originals --out m2_01_hashes.csv
    python3 hash_one_root.py --root /Volumes/NewSpare --out newspare_hashes.csv --timeout 180

Project: M2_01 Photos → NewSpare
Status: paused
Needs: stdlib only
"""

import argparse
import csv
import hashlib
import os
import threading
from datetime import datetime


def iter_files(root, skip_dirs=None):
    """
    skip_dirs: set of relative directory paths (from root) to prune entirely -
    neither their files nor subdirectories are walked at all. More efficient
    than skipping files one at a time when excluding a whole folder tree.
    """
    skip_dirs = skip_dirs or set()
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        if rel_dir in skip_dirs:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in filenames:
            if fn == ".DS_Store" or fn.startswith("._"):
                continue
            yield os.path.join(dirpath, fn)


def sha256_of_file(path, bufsize=4 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(bufsize)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def hash_file_with_timeout(path, timeout_sec):
    """
    Runs size+hash computation for one file in a background thread.
    Returns (size, digest, mtime, error). error is a string on failure/timeout,
    None on success. If the thread is still running after timeout_sec, it is
    abandoned (left as a daemon thread) and a TIMEOUT error is returned - the
    read itself cannot be cancelled, only given up on.
    """
    result = {}

    def worker():
        try:
            result["size"] = os.path.getsize(path)
            result["digest"] = sha256_of_file(path)
            result["mtime"] = datetime.fromtimestamp(os.path.getmtime(path)).isoformat(
                sep=" ", timespec="seconds"
            )
        except Exception as e:
            result["error"] = str(e)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout_sec)

    if t.is_alive():
        return None, None, None, f"TIMEOUT after {timeout_sec}s (read hung, abandoning file)"
    if "error" in result:
        return None, None, None, result["error"]
    return result["size"], result["digest"], result["mtime"], None


def load_already_done(out_path):
    """Returns the set of relative paths already recorded in a prior run."""
    done = set()
    if not os.path.exists(out_path):
        return done
    with open(out_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            done.add(row["relative_path"])
    return done


def load_skip_list(skip_file):
    """Returns a set of relative paths to skip entirely (never even attempted)."""
    skip = set()
    if not skip_file:
        return skip
    with open(skip_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                skip.add(line)
    return skip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="Root folder to hash (one drive/folder only)")
    ap.add_argument("--out", required=True, help="Output CSV path")
    ap.add_argument("--timeout", type=int, default=120,
                    help="Seconds to wait for a single file's read before giving up on it (default 120)")
    ap.add_argument("--skip", action="append", default=[],
                    help="Relative path (from --root) to skip entirely, never attempted. Repeatable.")
    ap.add_argument("--skip-file", default=None,
                    help="Path to a text file of relative paths to skip, one per line (# comments allowed)")
    ap.add_argument("--skip-dir", action="append", default=[],
                    help="Relative directory path (from --root) to prune entirely - none of its files or "
                         "subdirectories are walked. Repeatable. Use for excluding a whole problem folder "
                         "(e.g. --skip-dir _FromPhotos_Missing) rather than listing files one at a time.")
    ap.add_argument("--start-after", default=None,
                    help="Relative path (from --root) to fast-forward past. The file list is sorted by "
                         "relative path, and everything up to and including this path is skipped without "
                         "even checking it against --out or the skip list - for jumping straight back to a "
                         "known trouble spot (e.g. the file a previous run hung on) instead of re-walking "
                         "and skipping thousands of already-done files one at a time.")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    print(f"Root: {root}")
    print(f"Per-file timeout: {args.timeout}s")

    skip_set = set(args.skip) | load_skip_list(args.skip_file)
    if skip_set:
        print(f"Skip-list active: {len(skip_set)} path(s) will not be attempted:")
        for s in sorted(skip_set):
            print(f"  - {s}")

    skip_dirs = set(args.skip_dir)
    if skip_dirs:
        print(f"Skip-dir active: {len(skip_dirs)} folder(s) pruned entirely (not walked at all):")
        for s in sorted(skip_dirs):
            print(f"  - {s}")

    already_done = load_already_done(args.out)
    if already_done:
        print(f"Resuming: {len(already_done)} files already recorded in {args.out}, will skip those.")

    print("Scanning file list...")
    files = sorted(iter_files(root, skip_dirs=skip_dirs), key=lambda p: os.path.relpath(p, root))
    grand_total = len(files)
    print(f"{grand_total} files found on disk.")

    fast_forwarded = 0
    if args.start_after:
        rels = [os.path.relpath(p, root) for p in files]
        try:
            cut = next(i for i, rel in enumerate(rels) if rel > args.start_after)
        except StopIteration:
            cut = len(files)
        fast_forwarded = cut
        files = files[cut:]
        print(f"Start-after active: fast-forwarded past {fast_forwarded} file(s) up to and including "
              f"'{args.start_after}' (sorted order), without checking them individually.")

    total = len(files)

    file_exists = os.path.exists(args.out)
    out_f = open(args.out, "a", newline="")
    writer = csv.writer(out_f)
    if not file_exists:
        writer.writerow(["relative_path", "size_bytes", "sha256", "mtime"])
        out_f.flush()
        os.fsync(out_f.fileno())

    err_path = args.out + ".errors.csv"
    err_exists = os.path.exists(err_path)
    err_f = open(err_path, "a", newline="")
    err_writer = csv.writer(err_f)
    if not err_exists:
        err_writer.writerow(["path", "error"])
        err_f.flush()
        os.fsync(err_f.fileno())

    hashed_this_run = 0
    skipped = 0
    skipped_deliberately = 0
    error_count = 0

    try:
        for i, path in enumerate(files, 1):
            rel = os.path.relpath(path, root)
            if rel in skip_set:
                skipped_deliberately += 1
            elif rel in already_done:
                skipped += 1
            else:
                size, digest, mtime, error = hash_file_with_timeout(path, args.timeout)
                if error is None:
                    writer.writerow([rel, size, digest, mtime])
                    out_f.flush()
                    os.fsync(out_f.fileno())
                    hashed_this_run += 1
                else:
                    err_writer.writerow([path, error])
                    err_f.flush()
                    os.fsync(err_f.fileno())
                    error_count += 1

            if i % 50 == 0 or i == total:
                print(f"  [{i}/{total}] hashed_this_run={hashed_this_run} "
                      f"skipped(already done)={skipped} skipped(deliberate)={skipped_deliberately} "
                      f"errors={error_count}", flush=True)
    finally:
        out_f.close()
        err_f.close()

    print(f"\nDone. {hashed_this_run} new files hashed this run "
          f"(+{skipped} already done from before, +{skipped_deliberately} deliberately skipped). "
          f"{error_count} errors this run.")
    print(f"Results in: {args.out}")
    print(f"Errors in: {err_path}")


if __name__ == "__main__":
    main()

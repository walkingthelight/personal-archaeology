#!/usr/bin/env python3
"""
Copies every file under a source root to a matching path under a destination
root, one file at a time. Safely resumable: a file is considered already done
if the destination exists and its size matches the source (a cheap stat, not
a full read), so rerunning the exact same command picks up where it left off.

Each file is copied in a background thread with a timeout (default 120s). If
a file's read hangs (e.g. a bad sector causing the drive to stop responding),
the main loop gives up on that one file after the timeout and moves on to the
next, instead of the whole run hanging indefinitely. The stuck thread is
abandoned (daemon thread; doesn't block process exit) rather than force-killed,
since Python can't interrupt a blocking OS-level read.

Copies land at "<name>.partial" and are atomically renamed to the final name
only on success, so a crash or kill mid-copy never leaves a truncated file
that looks complete on the next resume.

If several files in a row fail/timeout, that's treated as a sign the drive
itself has dropped (not just one bad file) - the run stops early with a clear
message rather than burning through the rest of the file list as errors.
Physically reseat/power-cycle the drive and rerun the same command to resume.

Usage:
    python3 rescue_copy.py \\
        --src /Volumes/NewSpare/_FromPhotos_Missing \\
        --dst "/Volumes/MamaCub/NewSpare Rescue/_FromPhotos_Missing" \\
        --skip-dir 0 \\
        --skip-file newspare_rescue_skip.txt

Project: M2_01 Photos → NewSpare
Status: paused
Needs: stdlib only
"""

import argparse
import os
import shutil
import threading
from datetime import datetime


def iter_files(root, skip_dirs=None):
    """
    skip_dirs: set of relative directory paths (from root) to prune entirely -
    neither their files nor subdirectories are walked at all.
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


def copy_file_with_timeout(src_path, dst_path, timeout_sec):
    """
    Copies one file in a background thread. Returns error string on
    failure/timeout, None on success. Writes to dst_path + '.partial' first,
    then renames to dst_path only on success.
    """
    partial_path = dst_path + ".partial"
    result = {}

    def worker():
        try:
            os.makedirs(os.path.dirname(dst_path), exist_ok=True)
            shutil.copy2(src_path, partial_path)
            src_size = os.path.getsize(src_path)
            dst_size = os.path.getsize(partial_path)
            if src_size != dst_size:
                raise IOError(f"size mismatch after copy: src={src_size} dst={dst_size}")
            os.replace(partial_path, dst_path)
        except Exception as e:
            result["error"] = str(e)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout_sec)

    if t.is_alive():
        return f"TIMEOUT after {timeout_sec}s (read hung, abandoning file)"
    if "error" in result:
        return result["error"]
    return None


def already_done(src_path, dst_path):
    if not os.path.exists(dst_path):
        return False
    try:
        return os.path.getsize(src_path) == os.path.getsize(dst_path)
    except OSError:
        return False


def load_skip_list(skip_file):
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
    ap.add_argument("--src", required=True, help="Source root to copy from")
    ap.add_argument("--dst", required=True, help="Destination root to copy to")
    ap.add_argument("--timeout", type=int, default=120,
                    help="Seconds to wait for a single file's copy before giving up on it (default 120)")
    ap.add_argument("--skip-dir", action="append", default=[],
                    help="Relative directory path (from --src) to prune entirely - none of its files or "
                         "subdirectories are walked. Repeatable.")
    ap.add_argument("--skip-file", default=None,
                    help="Path to a text file of relative paths (from --src) to skip entirely, one per "
                         "line (# comments allowed). Use for known-bad files.")
    ap.add_argument("--max-consecutive-errors", type=int, default=4,
                    help="Abort the run if this many files in a row fail/timeout, on the assumption the "
                         "drive itself dropped rather than hitting isolated bad files (default 4)")
    ap.add_argument("--log", default=None,
                    help="Path to append a CSV log of errors/timeouts this and future runs "
                         "(default: <dst>/rescue_copy_errors.csv)")
    args = ap.parse_args()

    src_root = os.path.abspath(args.src)
    dst_root = os.path.abspath(args.dst)
    log_path = args.log or os.path.join(dst_root, "rescue_copy_errors.csv")

    print(f"Source: {src_root}")
    print(f"Dest:   {dst_root}")
    print(f"Per-file timeout: {args.timeout}s")

    skip_set = load_skip_list(args.skip_file)
    if skip_set:
        print(f"Skip-file active: {len(skip_set)} path(s) will not be attempted:")
        for s in sorted(skip_set):
            print(f"  - {s}")

    skip_dirs = set(args.skip_dir)
    if skip_dirs:
        print(f"Skip-dir active: {len(skip_dirs)} folder(s) pruned entirely (not walked at all):")
        for s in sorted(skip_dirs):
            print(f"  - {s}")

    print("Scanning file list...")
    files = sorted(iter_files(src_root, skip_dirs=skip_dirs), key=lambda p: os.path.relpath(p, src_root))
    total = len(files)
    print(f"{total} files found under source (after skip-dir pruning).")

    os.makedirs(dst_root, exist_ok=True)
    log_exists = os.path.exists(log_path)
    log_f = open(log_path, "a")
    if not log_exists:
        log_f.write("timestamp,relative_path,error\n")
        log_f.flush()

    copied = 0
    already_had = 0
    skipped_deliberately = 0
    error_count = 0
    consecutive_errors = 0
    aborted = False

    try:
        for i, src_path in enumerate(files, 1):
            rel = os.path.relpath(src_path, src_root)
            dst_path = os.path.join(dst_root, rel)

            if rel in skip_set:
                skipped_deliberately += 1
                continue

            if already_done(src_path, dst_path):
                already_had += 1
                continue

            error = copy_file_with_timeout(src_path, dst_path, args.timeout)
            if error is None:
                copied += 1
                consecutive_errors = 0
            else:
                error_count += 1
                consecutive_errors += 1
                ts = datetime.now().isoformat(sep=" ", timespec="seconds")
                log_f.write(f'{ts},"{rel}","{error}"\n')
                log_f.flush()
                print(f"  [{i}/{total}] ERROR on {rel}: {error}")

                if consecutive_errors >= args.max_consecutive_errors:
                    print(f"\n{consecutive_errors} consecutive failures - assuming the drive dropped, "
                          f"not just a bad file. Stopping early.")
                    print("Physically reseat/power-cycle the drive, confirm it remounts, then rerun the "
                          "exact same command to resume - already-copied files are skipped automatically.")
                    aborted = True
                    break

            if i % 25 == 0 or i == total:
                print(f"  [{i}/{total}] copied={copied} already_had={already_had} "
                      f"skipped(deliberate)={skipped_deliberately} errors={error_count}", flush=True)
    finally:
        log_f.close()

    print(f"\n{'Aborted early' if aborted else 'Done'}. {copied} files copied this run "
          f"(+{already_had} already present from before, +{skipped_deliberately} deliberately skipped). "
          f"{error_count} errors this run.")
    print(f"Error log: {log_path}")


if __name__ == "__main__":
    main()

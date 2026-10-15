#!/usr/bin/env python3
"""Off-site backup of the scripts repo as a git BUNDLE in an iCloud folder (Carlos, 2026-10-14).

Why a bundle and not a live bare repo as a remote: iCloud syncs files one at a time, so a bare repo (thousands of small files) can be caught half-synced, gain conflict
copies, or have objects evicted by "Optimize Mac Storage" (docs/decisions/0001 already records that iCloud risks corrupting a .git directory). A bundle is ONE file that
holds the whole history: it is written atomically, checked with `git bundle verify`, and restored with `git clone <bundle>`. Dated bundles also give history, which a sync
folder does not (iCloud replicates a bad file).

What it does: writes `scripts_repo_<date>_<time>_<sha>.bundle` (all branches and tags) to the destination, verifies it, keeps the newest `--keep` (default 10) and moves older
ones to the Trash (send2trash), and leaves a README.txt with the restore commands. It skips when the newest bundle already holds the current HEAD. `--verify-restore` clones the
newest bundle into a temp folder and checks that HEAD and the commit count match. Dry run by default; `--apply` writes.

Usage:
    python3 repo_backup.py                      # dry run: what it would do
    python3 repo_backup.py --apply [--keep 10] [--dest DIR] [--force]
    python3 repo_backup.py --verify-restore     # clone the newest bundle to a temp folder and compare

Restore (anywhere):  git clone "<...>/scripts_repo_<...>.bundle" "_Python Working Folder"

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: git; pip: send2trash (pruning only)
"""
import argparse
import datetime
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_DEST = Path.home() / "Library/Mobile Documents/com~apple~CloudDocs/_backup/Script_Repo_Backup"
NAME_RE = re.compile(r"^scripts_repo_(\d{4}-\d{2}-\d{2})_(\d{6})_([0-9a-f]{7,40})\.bundle$")
README = """Scripts repo backup (git bundles)

Each scripts_repo_<date>_<time>_<sha>.bundle is the whole history of the Personal Archaeology scripts repo
(/Users/carlosdeleon/_Python Working Folder) as one file. Written by py scripts/repo_backup.py.

Restore:
    git clone "scripts_repo_<...>.bundle" "_Python Working Folder"
Check a bundle:
    git bundle verify "scripts_repo_<...>.bundle"
List what it holds:
    git bundle list-heads "scripts_repo_<...>.bundle"

The newest bundle is the one with the latest date and time in its name. This folder is not the working copy; never edit files here.
Data (cards, Archive Index) is NOT in the repo: see _Project Archives/ for the snapshots.
"""


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def bundles_in(dest):
    """-> list of (name, date, time, sha) sorted oldest to newest."""
    out = []
    for f in Path(dest).glob("scripts_repo_*.bundle"):
        m = NAME_RE.match(f.name)
        if m:
            out.append((f.name, m.group(1), m.group(2), m.group(3)))
    return sorted(out, key=lambda t: (t[1], t[2]))


def plan(repo, dest, keep, force=False, now=None):
    """-> dict(action: 'skip' | 'write', head, name, prune: [names]). Pure apart from reading git and the folder."""
    head = git(repo, "rev-parse", "HEAD")
    short = head[:7]
    existing = bundles_in(dest) if Path(dest).exists() else []
    if existing and head.startswith(existing[-1][3]) and not force:
        return {"action": "skip", "head": head, "reason": f"the newest bundle ({existing[-1][0]}) already holds HEAD {short}", "prune": []}
    now = now or datetime.datetime.now()
    name = f"scripts_repo_{now:%Y-%m-%d}_{now:%H%M%S}_{short}.bundle"
    all_names = [b[0] for b in existing] + [name]
    prune = all_names[:-keep] if len(all_names) > keep else []
    return {"action": "write", "head": head, "name": name, "prune": prune}


def write_bundle(repo, dest, name):
    """Create, verify, and atomically move the bundle into dest. -> final path. The bundle is built in a local temp folder first so iCloud never sees a partial file."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp) / name
        git(repo, "bundle", "create", str(tmp_path), "--all")
        git(repo, "bundle", "verify", str(tmp_path))
        final = dest / name
        os.replace(tmp_path, final)  # same volume: an atomic rename, not a copy
    return final


def verify_restore(bundle, repo):
    """Clone the bundle into a temp folder; True when its HEAD and commit count match the repo's."""
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp) / "restore"
        subprocess.run(["git", "clone", "-q", str(bundle), str(clone)], check=True, capture_output=True)
        return (git(clone, "rev-parse", "HEAD") == git(repo, "rev-parse", "HEAD")
                and git(clone, "rev-list", "--count", "HEAD") == git(repo, "rev-list", "--count", "HEAD"))


def prune(dest, names):
    if not names:
        return
    from send2trash import send2trash
    for n in names:
        send2trash(str(Path(dest) / n))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dest", default=str(DEFAULT_DEST))
    ap.add_argument("--keep", type=int, default=10)
    ap.add_argument("--force", action="store_true", help="write a new bundle even if the newest already holds HEAD")
    ap.add_argument("--verify-restore", action="store_true")
    a = ap.parse_args()
    dest = Path(a.dest)
    if a.verify_restore:
        newest = bundles_in(dest)
        if not newest:
            sys.exit(f"no bundle in {dest}")
        ok = verify_restore(dest / newest[-1][0], REPO)
        print(f"restore check of {newest[-1][0]}: {'OK (HEAD and commit count match)' if ok else 'MISMATCH'}")
        return 0 if ok else 1
    dirty = git(REPO, "status", "--porcelain")
    if dirty:
        print(f"note: {len(dirty.splitlines())} uncommitted change(s) are NOT in a bundle (a bundle holds commits only)")
    p = plan(REPO, dest, a.keep, a.force)
    if p["action"] == "skip":
        print(f"nothing to do: {p['reason']}")
        return 0
    print(f"would write {p['name']} ({'+ prune ' + str(len(p['prune'])) + ' older' if p['prune'] else 'no pruning'}) in {dest}")
    if not a.apply:
        print("(dry run: nothing written; use --apply)")
        return 0
    final = write_bundle(REPO, dest, p["name"])
    readme = dest / "README.txt"
    if not readme.exists():
        readme.write_text(README, encoding="utf-8")
    prune(dest, p["prune"])
    print(f"wrote {final} ({final.stat().st_size / 1e6:.1f} MB); pruned {len(p['prune'])}")
    ok = verify_restore(final, REPO)
    print(f"restore check: {'OK' if ok else 'MISMATCH'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

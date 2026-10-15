"""Snapshot gate (Carlos, 2026-10-14): scripts that edit cards in bulk (the handle-correction apply, the resonance write-back) must not run unless a recent
snapshot that INCLUDES the cards exists and covers every card change so far. `project_archive_snapshot.py` writes a manifest beside each snapshot; this module
builds it and checks it. Pure functions plus two small file readers; nothing here writes a card.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import datetime
import json
from pathlib import Path

from pa import paths

SNAPSHOT_DIR = paths.WORKING_FOLDER / "_Project Archives"
MAX_AGE_HOURS = 24


class SnapshotRequired(Exception):
    pass


def manifest_path_for(snapshot_path):
    p = Path(snapshot_path)
    return p.with_name(p.name.replace(".tar.zst", ".manifest.json"))


def newest_catalog_change(catalog):
    """Latest modification time (epoch seconds) of any card under Catalog/ (0 when there are none)."""
    return max((f.stat().st_mtime for f in Path(catalog).rglob("*.md")), default=0.0)


def build_manifest(snapshot_path, members, cited_raw_files, catalog, now=None):
    now = now or datetime.datetime.now().astimezone()
    cards = sum(1 for _ in Path(catalog).rglob("*.md"))
    newest = newest_catalog_change(catalog)
    return {"snapshot": Path(snapshot_path).name, "created_at": now.isoformat(timespec="seconds"), "created_epoch": now.timestamp(),
            "members": list(members), "includes_catalog": "Catalog" in members, "catalog_cards": cards,
            "newest_catalog_change_epoch": newest,
            "newest_catalog_change": datetime.datetime.fromtimestamp(newest).astimezone().isoformat(timespec="seconds") if newest else None,
            "cited_raw_files": cited_raw_files}


def evaluate(manifest, newest_card_change_epoch, now_epoch, max_age_hours=MAX_AGE_HOURS):
    """-> list of reasons the snapshot is not good enough (empty = fine to proceed)."""
    problems = []
    if not manifest.get("includes_catalog"):
        problems.append("the newest snapshot does not include Catalog/ (the cards)")
    age_h = (now_epoch - manifest.get("created_epoch", 0)) / 3600
    if age_h > max_age_hours:
        problems.append(f"the newest snapshot is {age_h:.1f} hours old (limit {max_age_hours})")
    if newest_card_change_epoch > manifest.get("created_epoch", 0) + 1:
        problems.append("a card changed after the snapshot was taken")
    return problems


def latest_manifest(snapshot_dir=None):
    d = Path(snapshot_dir or SNAPSHOT_DIR)
    files = sorted(d.glob("personal_archaeology_snapshot_*.manifest.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def require_snapshot(catalog=None, snapshot_dir=None, now_epoch=None, max_age_hours=MAX_AGE_HOURS):
    """Raise SnapshotRequired unless the newest snapshot includes Catalog/, is recent, and is newer than every card change. Returns the manifest."""
    manifest = latest_manifest(snapshot_dir)
    if manifest is None:
        raise SnapshotRequired("no snapshot manifest found: run py scripts/project_archive_snapshot.py first")
    now_epoch = now_epoch if now_epoch is not None else datetime.datetime.now().timestamp()
    problems = evaluate(manifest, newest_catalog_change(catalog or paths.CATALOG), now_epoch, max_age_hours)
    if problems:
        raise SnapshotRequired("; ".join(problems) + ". Run py scripts/project_archive_snapshot.py first.")
    return manifest

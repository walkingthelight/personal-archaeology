"""'Not ready for print' marker (Carlos, 2026-10-14): a patchable JSONL registry of things that must not be written to cards, or treated as final, yet.

One row per hold: `hold_id` (deterministic: group:key), `group`, `kind` (`pair` = a resonance request custom_id, `card` = a Card UID, `unit` = a raw source path,
`group` = a whole population kept as a pointer to its file and a count), `key`, `label`, `reason`, `blocker` (what would clear it), `owner` (Desktop / Carlos / Code),
`status` (`open` or `released`), `created`, `source`. Additive, like the Project Log: a hold is released by APPENDING a row with the same hold_id and
`status: released` (with who and why); the latest row per hold_id wins; nothing is rewritten or deleted. The write-back list builder and any other tool that is about
to put something into a card calls `partition()` / `is_held()` and skips what is held. Nothing in a card marks it: the registry is a sidecar.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import json
from collections import defaultdict

from pa import paths

FILE = paths.ARCHIVE_INDEX / "not_ready_holds.jsonl"
KINDS = ("pair", "card", "unit", "group")


def hold_id(group, key):
    return f"{group}:{key}"


def make_row(group, kind, key, label, reason, blocker, owner, created, source, count=None):
    assert kind in KINDS, kind
    r = {"hold_id": hold_id(group, key), "group": group, "kind": kind, "key": key, "label": label, "reason": reason, "blocker": blocker, "owner": owner,
         "status": "open", "created": created, "source": source}
    if count is not None:
        r["count"] = count
    return r


def release_row(hold_id_, released_by, why, date):
    return {"hold_id": hold_id_, "status": "released", "released_by": released_by, "why": why, "released_on": date}


def load(path=None):
    """-> {hold_id: current row}: the latest row per hold_id wins; a release row inherits the fields of the row it releases."""
    path = path or FILE
    cur = {}
    if not path.exists():
        return cur
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        base = cur.get(r["hold_id"], {})
        cur[r["hold_id"]] = {**base, **r}
    return cur


def append(rows, path=None):
    """Add rows whose hold_id is not already present (open or released). -> number added. Idempotent."""
    path = path or FILE
    have = set(load(path))
    new = [r for r in rows if r["hold_id"] not in have or r.get("status") == "released"]
    if new:
        with open(path, "a", encoding="utf-8") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(new)


def open_rows(path=None, kind=None, group=None):
    return [r for r in load(path).values() if r.get("status") == "open" and (kind is None or r["kind"] == kind) and (group is None or r["group"] == group)]


def held_keys(kind, path=None):
    """Keys of open holds of one kind (a pair custom_id, a Card UID, or a raw source path)."""
    return {r["key"] for r in open_rows(path, kind=kind)}


def is_held(kind, key, path=None):
    return key in held_keys(kind, path)


def partition(items, kind, key_fn, path=None):
    """Split items into (ready, held) by the open holds of `kind`."""
    held = held_keys(kind, path)
    ready, blocked = [], []
    for it in items:
        (blocked if key_fn(it) in held else ready).append(it)
    return ready, blocked


def summary(path=None):
    """-> {group: dict(open, released, owner, blocker, kind, count)} for the report."""
    out = defaultdict(lambda: {"open": 0, "released": 0, "items": 0})
    for r in load(path).values():
        g = out[r["group"]]
        g["owner"], g["blocker"], g["kind"], g["reason"] = r.get("owner"), r.get("blocker"), r.get("kind"), r.get("reason")
        g["source"] = r.get("source")
        g["open" if r.get("status") == "open" else "released"] += 1
        g["items"] += r.get("count", 1) if r.get("kind") == "group" and r.get("status") == "open" else 1
    return dict(out)

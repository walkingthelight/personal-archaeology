#!/usr/bin/env python3
"""
migrate_registries_to_card_uid.py

Per `Unified UID Scheme -- Spec for Code.md`: adds a `card_uid` field to the
path-keyed registries that have broken before whenever cards got renamed
(the 2026-09-08 kebab-to-title rename required hand-patching all of these).
Purely additive -- every existing key (`card_path`, `key`, the dict's own
path key, `target_path`) is left exactly as-is, so nothing that already
reads these files breaks. Joined against
Archive Catalog/JTI_Batching/card_uid_index.jsonl (built by
mint_card_uids.py).

Registries touched:
  resonance_links_registry.jsonl  -- top-level `card_path` + each
                                      connection's `targets[].target_path`
  phaseB_embeddings.jsonl         -- top-level `key`
  tags_index.json                 -- the dict's own path key
  tags_index_reconciled.json      -- the dict's own path key

Any path that doesn't resolve against the card index is reported, not
silently dropped or guessed at -- almost certainly a stale entry for a card
since renamed or deleted.

Usage:
    python3 migrate_registries_to_card_uid.py            # dry run, report only
    python3 migrate_registries_to_card_uid.py --apply    # writes card_uid fields

Project: Personal Archaeology — identity/registry infra
Status: active
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

JTI = paths.ARCHIVE_INDEX
CARD_UID_INDEX = JTI / "card_uid_index.jsonl"


def load_path_to_uid():
    rows = [json.loads(l) for l in CARD_UID_INDEX.open(encoding="utf-8")]
    return {r["path"]: r["uid"] for r in rows}


def migrate_resonance(path_to_uid, apply):
    p = JTI / "resonance_links_registry.jsonl"
    rows = [json.loads(l) for l in p.open(encoding="utf-8")]
    misses = set()
    for r in rows:
        uid = path_to_uid.get(r["card_path"])
        if uid:
            r["card_uid"] = uid
        else:
            misses.add(r["card_path"])
        for conn in r.get("connections", []):
            for t in conn.get("targets", []) or []:
                tp = t.get("target_path")
                if not tp:
                    continue
                tuid = path_to_uid.get(tp)
                if tuid:
                    t["target_uid"] = tuid
                else:
                    misses.add(tp)
    if apply:
        with p.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(rows), misses


def migrate_embeddings(path_to_uid, apply):
    p = JTI / "phaseB_embeddings.jsonl"
    misses = set()
    out_lines = []
    n = 0
    with p.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            n += 1
            uid = path_to_uid.get(r["key"])
            if uid:
                r["card_uid"] = uid
            else:
                misses.add(r["key"])
            out_lines.append(json.dumps(r, ensure_ascii=False))
    if apply:
        p.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return n, misses


def migrate_tags_index(filename, path_to_uid, apply):
    p = JTI / filename
    data = json.loads(p.read_text(encoding="utf-8"))
    misses = set()
    for path, rec in data.items():
        uid = path_to_uid.get(path)
        if uid:
            rec["card_uid"] = uid
        else:
            misses.add(path)
    if apply:
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(data), misses


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    path_to_uid = load_path_to_uid()
    print(f"Card UID index: {len(path_to_uid)} cards")

    n, misses = migrate_resonance(path_to_uid, args.apply)
    print(f"\nresonance_links_registry.jsonl: {n} rows, {len(misses)} unresolved paths")
    for m in list(misses)[:10]:
        print(f"  MISS: {m}")

    n, misses = migrate_embeddings(path_to_uid, args.apply)
    print(f"\nphaseB_embeddings.jsonl: {n} rows, {len(misses)} unresolved paths")
    for m in list(misses)[:10]:
        print(f"  MISS: {m}")

    for fname in ("tags_index.json", "tags_index_reconciled.json"):
        n, misses = migrate_tags_index(fname, path_to_uid, args.apply)
        print(f"\n{fname}: {n} rows, {len(misses)} unresolved paths")
        for m in list(misses)[:10]:
            print(f"  MISS: {m}")

    if not args.apply:
        print("\nDry run only -- re-run with --apply to write card_uid fields.")


if __name__ == "__main__":
    main()

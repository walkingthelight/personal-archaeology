#!/usr/bin/env python3
"""Apply the motif renames, merges and parent co-tags to the live tag index (Addendum 4). PROPOSED:
do not run with --apply until Desktop has reviewed the migration plan and Carlos has said go.

Default is a dry run that prints counts and writes nothing. With --apply it first copies the index to
`tags_index_reconciled.pre-motif-merge-<timestamp>.json.bak`, then rewrites each card's `motifs` list
(renames/merges via pa.motif_vocab.MAPPING, duplicates dropped, parent tag appended for sub-case terms).
Stops if the vocabulary draft is missing or any orphan tag exists. Idempotent: a second run changes nothing.
Rollback: copy the .bak back over `tags_index_reconciled.json`.

Usage:
    ./motif_migration_apply.py            # dry run
    ./motif_migration_apply.py --apply    # backup, then write

Project: Personal Archaeology — tagging prep (Addendum 4)
Status: unfinished (written and dry-run tested; apply awaits Desktop review and Carlos's go)
Needs: stdlib only
"""
import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

INDEX = paths.ARCHIVE_INDEX / "tags_index_reconciled.json"
VOCAB = paths.ARCHIVE_INDEX / "motif_vocabulary_v3_draft.json"
CANDIDATES = paths.ARCHIVE_INDEX / "motif_candidates.json"


def apply_to_index(index, vocab, candidates):
    """-> (new index, summary). Pure; the caller writes."""
    rep = mv.migration_report(index, vocab, candidates)
    if rep["orphans"]:
        raise mv.VocabError(f"orphan tags present, refusing: {rep['orphans']}")
    parents = mv.parent_map(vocab)
    new, changed = {}, 0
    for path, card in index.items():
        motifs, info = mv.migrate_motifs(card["motifs"], parents)
        changed += info["changed"]
        new[path] = dict(card, motifs=motifs)
    return new, {"cards_changed": changed, "parent_gains": {k: v["cards_gaining"] for k, v in rep["parent_gains"].items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write (default: dry run)")
    args = ap.parse_args()
    if not VOCAB.exists() or not CANDIDATES.exists():
        print("missing vocabulary draft or candidates file; run motif_vocab_v3_build.py --write first")
        return 1
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    new, summary = apply_to_index(index, json.loads(VOCAB.read_text(encoding="utf-8")),
                                  json.loads(CANDIDATES.read_text(encoding="utf-8")))
    print(f"cards to change: {summary['cards_changed']} of {len(index)}; parent tags added: {summary['parent_gains']}")
    if not args.apply:
        print("dry run: nothing written")
        return 0
    if summary["cards_changed"] == 0:
        print("nothing to change (already applied)")
        return 0
    backup = INDEX.with_name(f"{INDEX.stem}.pre-motif-merge-{datetime.datetime.now():%Y%m%d-%H%M%S}.json.bak")
    shutil.copy2(INDEX, backup)
    INDEX.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"backup: {backup.name}; wrote {INDEX.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

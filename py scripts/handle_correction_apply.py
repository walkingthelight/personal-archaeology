#!/usr/bin/env python3
"""Handle correction, apply (Resonance close-out brief, Step 1). DO NOT RUN WITH --apply until Desktop has read the plan and said go.

Applies exactly the edits in `handle_correction_plan_2026-10_partNN.json`: exact, section-scoped whole-sentence replacements (`pa.passes.handle_correction.apply_edits`).
Only cards whose status is `change` (every mechanical check passed) are touched; a card in `needs_desktop_review` is touched only if its id is listed in
`--approve FILE` (one custom_id per line, Desktop's say-so), and `--exclude FILE` removes ids. For each card: a backup to `Archive Index/handle_correction_2026-10/`
first; `Card Modified Date` set to today; then a check that the new text, with each replacement reversed and the date restored, equals the old text (nothing else
changed). Idempotent: a card whose edits are already in place is skipped. Dry run by default; `--apply` required. After the writes, the changed cards' rows are removed
from `phaseB_embeddings.jsonl` (backed up) and `phaseB_generate_embeddings.py` (local Ollama qwen3-embedding:4b) re-embeds them. Source Files, tags and every
other section are untouched.

Requires (for --apply) a fresh snapshot that includes Catalog/ (`pa.snapshot_gate`; run `project_archive_snapshot.py` first).

Usage:
    python3 handle_correction_apply.py                 # dry run
    python3 handle_correction_apply.py --apply [--approve ids.txt] [--exclude ids.txt]

Project: Personal Archaeology — resonance close-out
Status: unfinished (written and tested on synthetic data; awaits Desktop's go on the plan)
Needs: Ollama (qwen3-embedding:4b) for the re-embedding; stdlib otherwise (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import datetime
import glob
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths, snapshot_gate  # noqa: E402
from pa.passes import handle_correction as hc  # noqa: E402

AI = paths.ARCHIVE_INDEX
BACKUP = AI / "handle_correction_2026-10"


def set_modified(text, today):
    new, n = re.subn(r"^(Card Modified Date:)[ \t]*.*$", rf"\g<1> {today}", text, count=1, flags=re.M)
    if n != 1:
        raise ValueError("Card Modified Date header not found")
    return new


def already_applied(text, edits):
    """True when every edit is in place: the corrected text is present and the original is gone."""
    return all(e["corrected"] in text and e["original"] not in text for e in edits)


def apply_to_text(before, edits, today):
    """-> new text. Applies the exact replacements and the date, then proves nothing else changed (raises ValueError if it did)."""
    after = set_modified(hc.apply_edits(before, edits), today)
    back = after
    for e in edits:
        back = back.replace(e["corrected"], e["original"], 1)
    old_date = re.search(r"^Card Modified Date:[ \t]*(.*)$", before, re.M).group(1)
    back = set_modified(back, old_date)
    if back != before:
        raise ValueError("something other than the planned replacements and the modified date changed")
    return after


def selected(plan, approve=(), exclude=()):
    """{custom_id: record} the apply will touch: status `change`, plus approved needs_desktop_review ids, minus excluded ids."""
    out = {}
    for cid, r in plan.items():
        if cid in exclude:
            continue
        if (r["status"] == "change" or (r["status"] == "needs_desktop_review" and cid in approve)) and r["edits"]:
            out[cid] = r
    return out


def load_plan():
    plan = {}
    for f in sorted(glob.glob(str(AI / "handle_correction_plan_2026-10_part*.json"))):
        plan.update(json.loads(Path(f).read_text(encoding="utf-8")))
    return plan


def run(plan, catalog, approve=(), exclude=(), apply=False, today=None, backup=BACKUP, out=print):
    today = today or datetime.date.today().isoformat()
    todo, skipped, changed = selected(plan, approve, exclude), [], []
    for cid, r in sorted(todo.items(), key=lambda kv: kv[1]["path"]):
        f = Path(catalog) / r["path"]
        before = f.read_text(encoding="utf-8")
        if already_applied(before, r["edits"]):
            skipped.append(r["path"])
            continue
        refused = [f"{e['section']}: {g}" for e in r["edits"] for g in hc.guard_edit(e["original"], e["corrected"])]
        if refused:
            out(f"REFUSED {r['path']}: " + "; ".join(refused))
            skipped.append(r["path"])
            continue
        after = apply_to_text(before, r["edits"], today)
        changed.append((r["path"], len(r["edits"])))
        if apply:
            dst = Path(backup) / r["path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                shutil.copy2(f, dst)
            f.write_text(after, encoding="utf-8")
    out(f"cards to change: {len(changed)} ({sum(n for _p, n in changed)} edits); already applied: {len(skipped)}; {'APPLIED' if apply else 'dry run, nothing written'}")
    return changed, skipped


def reembed(changed_paths):
    emb = paths.EMBEDDINGS
    shutil.copy2(emb, Path(BACKUP) / "phaseB_embeddings.before.jsonl")
    keys = set(changed_paths)
    kept = [l for l in emb.read_text(encoding="utf-8").splitlines() if not (l.startswith('{"key": ') and json.loads(l)["key"] in keys)]
    emb.write_text("\n".join(kept) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(Path(__file__).parent / "phaseB_generate_embeddings.py")], check=True)
    have = {json.loads(l)["key"] for l in emb.read_text(encoding="utf-8").splitlines() if l.strip()}
    missing = keys - have
    if missing:
        raise SystemExit(f"re-embedding left {len(missing)} changed card(s) without a row: {sorted(missing)[:3]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approve", help="file of custom_ids from needs_desktop_review that Desktop approved")
    ap.add_argument("--exclude", help="file of custom_ids to leave out")
    ap.add_argument("--skip-snapshot-check", action="store_true", help="tests only: do not require a fresh snapshot that includes Catalog/")
    a = ap.parse_args()
    read = lambda f: set(Path(f).read_text(encoding="utf-8").split()) if f else set()  # noqa: E731
    plan = load_plan()
    if not plan:
        print("REFUSED: no plan files; run handle_correction_plan.py first")
        return 1
    if a.apply and not a.skip_snapshot_check:
        try:  # Carlos, 2026-10-14: no bulk card edit without a fresh snapshot of the cards
            m = snapshot_gate.require_snapshot()
            print(f"snapshot gate ok: {m['snapshot']} ({m['catalog_cards']} cards, taken {m['created_at']})")
        except snapshot_gate.SnapshotRequired as e:
            print(f"REFUSED: {e}")
            return 1
    changed, _skipped = run(plan, paths.CATALOG, read(a.approve), read(a.exclude), apply=a.apply)
    if a.apply and changed:
        reembed([p for p, _n in changed])
        print(f"re-embedded {len(changed)} card(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

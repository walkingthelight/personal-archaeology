#!/usr/bin/env python3
"""Apply the nine same-source essay merges (Addendum 6, Steps 6, 7 and 9). PROPOSED: do not run with --apply until
Desktop has reviewed `same_source_merge_plan_2026-10.md` and told Code to proceed.

Applies exactly what the plan saved (`same_source_merge_2026-10/proposed/*.md`, checked against the plan's SHA-256
values): the nine survivors (merged Source Files, carried connection notes, Card Modified Date) and the other cards
whose notes are retargeted to a survivor. Then removes each older card without ever hard-deleting it (Desktop,
2026-10-12): the `send2trash` library, else Finder via `osascript`, else a move to
`same_source_merge_2026-10/removed_cards/<same relative path>` (the handback then asks Carlos to delete or keep them;
the Facebook cleanup scripts hard-deleted). It then drops its row from `card_uid_index.jsonl` and
`phaseB_embeddings.jsonl`, re-keys its `tags_index_reconciled.json` row to the survivor (marked `carried_from_merge`),
and rebuilds `resonance_links_registry.jsonl` with `build_resonance_registry.py`. A timestamped backup of every file it
touches goes to `same_source_merge_2026-10/applied_<timestamp>/` first. Dry run by default; idempotent (a second run finds
every card already in its final state and changes nothing). Refuses to run if the plan is missing, any pair is stopped,
a card is in neither its planned before nor after state, or the archive count would not be 11,203 -> 11,194.

Usage:
    ./same_source_merge_apply.py            # dry run
    ./same_source_merge_apply.py --apply    # backup, write, remove, re-index, rebuild the registry

Project: Personal Archaeology — tagging prep (Addendum 6)
Status: unfinished (written and tested on synthetic data; apply awaits Desktop review and Carlos's go)
Needs: pip: send2trash; programs: osascript
"""
import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402
from pa import same_source_merge as ssm  # noqa: E402

LOG_DIR_NAME = "same_source_merge_2026-10"
PLAN_NAME = "same_source_merge_plan_2026-10.json"


def remove_card(path, rel, park_dir):
    """Remove a card without hard-deleting it. -> the method used: "send2trash", "finder" or "parked"."""
    path = Path(path)
    try:
        import send2trash
        send2trash.send2trash(str(path))
        if not path.exists():
            return "send2trash"
    except Exception:
        pass
    try:
        script = f'tell application "Finder" to delete (POSIX file {json.dumps(str(path))} as alias)'
        subprocess.run(["osascript", "-e", script], check=True, capture_output=True, timeout=60)
        if not path.exists():
            return "finder"
    except Exception:
        pass
    dest = Path(park_dir) / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(dest))
    return "parked"


def blocking_flags(plan):
    """Addendum 12 gate: the flags that stop an apply. A stopped pair, a scope question, an overlap-screen DISJOINT result, a
    retarget conflict (duplicate target), a chain, or a count mismatch block; an uncited author comment, an Idea Date change and an
    item 1-5 note not carried are informational and do not. -> list of str (empty = clear to apply)."""
    out = []
    for p in plan.get("pairs", []):
        if p.get("status") != "ready":
            out.append(f"pair stopped: {p.get('flags')}")
        for f in p.get("flags", []):
            low = f.lower()
            if "disjoint" in low or "chain" in low or "scope" in low or "another card already holds a note" in low:
                out.append(f)
    if plan.get("duplicate_targets"):
        out.append(f"retarget conflict: {len(plan['duplicate_targets'])} duplicate target(s)")
    if "MISMATCH" in str(plan.get("count", {}).get("check", "")):
        out.append("archive count mismatch: " + plan["count"]["check"])
    return out


def default_ctx():
    ai = paths.ARCHIVE_INDEX
    return {"catalog": paths.CATALOG, "index_dir": ai, "card_uid_index": paths.CARD_UID_INDEX,
            "tags": ai / "tags_index_reconciled.json", "embeddings": ai / "phaseB_embeddings.jsonl",
            "registry": ai / "resonance_links_registry.jsonl",
            "plan": ai / PLAN_NAME, "log": ai / LOG_DIR_NAME, "remove": remove_card,
            "rebuild_registry": lambda: subprocess.run(
                [sys.executable, str(Path(__file__).parent / "build_resonance_registry.py")], check=True)}


def _sha(path):
    return ssm.sha256_text(Path(path).read_text(encoding="utf-8"))


def assess(ctx, plan):
    """Classify every file the plan touches. -> (actions, problems). Never writes."""
    actions, problems = [], []
    cat, log = ctx["catalog"], ctx["log"]
    if plan.get("stopped") or any(p["status"] != "ready" for p in plan["pairs"]):
        problems.append("plan has stopped or unresolved pairs")
    for rel, v in plan["proposed"].items():
        f = cat / rel
        proposed = log / v["file"]
        if not proposed.exists() or _sha(proposed) != v["after_sha256"]:
            problems.append(f"proposed text missing or changed: {v['file']}")
            continue
        cur = _sha(f) if f.exists() else None
        if cur == v["after_sha256"]:
            continue  # already applied
        if cur != v["before_sha256"]:
            problems.append(f"{rel}: current text is neither the planned before nor after state")
            continue
        actions.append(("write", rel, v["file"]))
    for p in plan["pairs"]:
        o = p["older"]["path"]
        f = cat / o
        if f.exists():
            if _sha(f) != p["older"]["sha256"]:
                problems.append(f"{o}: older card changed since the plan")
            else:
                actions.append(("remove", o, None))
    return actions, problems


def apply_plan(ctx, apply=False, now=None, out=print):
    plan = json.loads(Path(ctx["plan"]).read_text(encoding="utf-8"))
    actions, problems = assess(ctx, plan)
    if problems:
        for pr in problems:
            out("REFUSED: " + pr)
        return {"status": "refused", "problems": problems}
    older = {p["older"]["path"]: p for p in plan["pairs"]}
    older_uids = {p["older"]["card_uid"] for p in plan["pairs"]}
    rows = [json.loads(l) for l in Path(ctx["card_uid_index"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    live_uids = {r["uid"] for r in rows}
    to_drop = older_uids & live_uids
    tags = json.loads(Path(ctx["tags"]).read_text(encoding="utf-8"))
    rekey = [(o, p["survivor"]["path"], p["survivor"]["card_uid"]) for o, p in older.items() if o in tags]
    removals = [a for a in actions if a[0] == "remove"]
    # count check: rows after = rows now - rows to drop must equal the plan's expected after
    expected_after = plan["count"]["expected_after"]
    if len(rows) - len(to_drop) != expected_after and to_drop:
        msg = f"archive count would be {len(rows) - len(to_drop)}, expected {expected_after}"
        out("REFUSED: " + msg)
        return {"status": "refused", "problems": [msg]}
    summary = {"writes": sum(a[0] == "write" for a in actions), "removals": len(removals), "uid_rows_to_drop": len(to_drop),
               "tag_rows_to_rekey": len(rekey)}
    out(f"cards to write: {summary['writes']}; older cards to remove: {summary['removals']}; card_uid_index rows to drop: {summary['uid_rows_to_drop']}; "
        f"tag rows to re-key: {summary['tag_rows_to_rekey']}")
    if not (actions or to_drop or rekey):
        out("nothing to change (already applied)")
        return {"status": "noop", **summary}
    if not apply:
        out("dry run: nothing written")
        return {"status": "dry-run", **summary}

    stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    backup = Path(ctx["log"]) / f"applied_{stamp}"
    for _kind, rel, _f in actions:
        src = Path(ctx["catalog"]) / rel
        dst = backup / "cards" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for key in ("card_uid_index", "tags", "embeddings", "registry"):
        if ctx.get(key) and Path(ctx[key]).exists():
            shutil.copy2(ctx[key], backup / Path(ctx[key]).name)
    out(f"backup: {backup}")

    for kind, rel, f in actions:
        if kind == "write":
            (Path(ctx["catalog"]) / rel).write_text((Path(ctx["log"]) / f).read_text(encoding="utf-8"), encoding="utf-8")
    methods = {}
    for _kind, rel, _f in removals:
        m = ctx["remove"](Path(ctx["catalog"]) / rel, rel, Path(ctx["log"]) / "removed_cards")
        methods[rel] = m
    out("older cards removed by: " + ", ".join(f"{m} x{sum(1 for v in methods.values() if v == m)}" for m in sorted(set(methods.values()))))
    Path(ctx["card_uid_index"]).write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows if r["uid"] not in to_drop) + "\n", encoding="utf-8")
    for o, s_path, s_uid in rekey:
        row = dict(tags.pop(o), card_uid=s_uid, carried_from_merge=True)
        tags[s_path] = row
    Path(ctx["tags"]).write_text(json.dumps(tags, ensure_ascii=False, indent=2), encoding="utf-8")
    kept, dropped = [], 0
    for line in Path(ctx["embeddings"]).read_text(encoding="utf-8").splitlines():
        if line.startswith('{"key": "') and any(line.startswith('{"key": ' + json.dumps(o, ensure_ascii=False)) for o in older):
            dropped += 1
            continue
        kept.append(line)
    Path(ctx["embeddings"]).write_text("\n".join(kept) + "\n", encoding="utf-8")
    out(f"phaseB_embeddings.jsonl: {dropped} rows removed")
    if ctx.get("rebuild_registry"):
        ctx["rebuild_registry"]()
    return {"status": "applied", "backup": str(backup), "removal_methods": methods, **summary}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write (default: dry run)")
    ap.add_argument("--covering", action="store_true", help="Addendum 12 Part A: apply covering_merge_plan_2026-10.json (log in same_source_merge_2026-10/covering_2026-10)")
    args = ap.parse_args()
    ctx = default_ctx()
    if args.covering:
        ctx["plan"] = paths.ARCHIVE_INDEX / "covering_merge_plan_2026-10.json"
        ctx["log"] = paths.ARCHIVE_INDEX / LOG_DIR_NAME / "covering_2026-10"
    if not ctx["plan"].exists():
        print("REFUSED: plan file missing; run same_source_merge_plan.py first")
        return 1
    if args.covering:
        blockers = blocking_flags(json.loads(ctx["plan"].read_text(encoding="utf-8")))
        if blockers:
            print("REFUSED (Addendum 12 gate): " + "; ".join(blockers))
            return 1
    r = apply_plan(ctx, apply=args.apply)
    return 1 if r["status"] == "refused" else 0


if __name__ == "__main__":
    sys.exit(main())

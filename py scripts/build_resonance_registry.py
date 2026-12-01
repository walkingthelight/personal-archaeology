#!/usr/bin/env python3
"""
build_resonance_registry.py

Resonance Registry (Part 1 of `Resonance Registry + Source Resolvability —
Spec for Code.md`). Extracts every inline reciprocal connection note from the
live archive into an external, structured file, so future card edits (a
redraft, or anything that touches ## Open Questions) have something mechanical
to verify against instead of a prompt instruction.

READ-ONLY on cards. Writes resonance_links_registry.jsonl (full rebuild, each row
and target carrying card_uid / target_uid from card_uid_index.jsonl).
Status: active (re-run after any write-back)

--- corrections applied vs. the spec (Code review, 2026-09-06) ---

1. Reconciliation is a SUBSET check, not an equality check. The live archive
carries far more connection notes than resonance_writeback.jsonl (Phase B,
2,316 notes): draft-time notes, August step2 batches, and later write-backs.
Because that file is frozen, its paths are matched to live cards by filename
when the original path no longer exists; pairs whose source card is gone are
reported as informational. Only a live source card missing its note is a
real gap. (docs/decisions/0002)

2. "Any Open Questions item numbered 6+" is the wrong filter. 201 connection
   notes sit at item positions 1-5 (cards with fewer than 5 real questions);
   19 genuine questions sit at positions >=6 (collection cards, "Added
   2026.08.02" changelog items). The filter here is the text pattern
   `**Connection[s] to <title>:**`, at any item number.

3. The spec says reuse phaseB_resonance_build_writeback.py's "item-6+ parsing
   logic" -- that script has none (it works from resonance_parsed.json). The
   reusable pattern is step2_apply_reciprocal_edits.py's
   `\\*\\*(Connection to [^*]+):\\*\\*`.

4. ~537 notes name multiple targets (`**Connection to "X" and "Y":**`) and
   ~78 name no resolvable card (`**Connection to existing essays:**`). Each
   connection row carries a list of resolved targets plus the unresolved
   raw string, rather than assuming one clean target per note.

5. Connection notes are NOT confined to one `## Open Questions` section.
   Some cards carry a second numbered list (`## Open Questions (One-Act
   Draft)` on Ocean City.md) or float the notes after a `## Source`
   subsection (A Gallery of Teachers, and a Small Pride.md). The scan is
   whole-file for the numbered `**Connection[s] to <title>:**` pattern, which
   is distinctive enough not to false-positive; `## Questions` / `## Open
   Questions` headers are irrelevant to it.

Usage:
    python3 build_resonance_registry.py --dry-run
    python3 build_resonance_registry.py
    python3 build_resonance_registry.py --spot-check 10

Project: Personal Archaeology — identity/registry infra
Needs: stdlib only
"""

import argparse
import difflib
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS = paths.CATALOG
JTI = paths.ARCHIVE_INDEX
WRITEBACK_PATH = paths.RESONANCE_WRITEBACK
CARD_UID_INDEX = paths.CARD_UID_INDEX
OUT_PATH = paths.RESONANCE_LINKS_REGISTRY

KNOWN_WRITEBACK_COUNT = 2316          # Phase B, resonance_writeback.jsonl
KNOWN_WRITEBACK_CARDS = 1818

H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)
ITEM_RE = re.compile(r"^\s*(\d+)\.\s+(.*)$")
# target = everything up to the FIRST ':**'; explanation may itself contain colons
CONN_RE = re.compile(r"^\*\*Connections?\s+to\s+(.+?):\*\*\s*(.*)$", re.I)
VAGUE_RE = re.compile(
    r"\b(essays?|archive|elsewhere|other\b.*\bessays?|depression-related|"
    r"relationship'?s?\s+(full\s+)?arc)\b", re.I
)


def norm_title(s: str) -> str:
    s = s.strip().strip('"“”\'')
    s = re.sub(r"[“”\"]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def load_jsonl(path):
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def load_path_to_uid():
    """Live card path -> Card UID, from mint_card_uids.py's index. Carried into
    the registry (top-level `card_uid`, per-target `target_uid`) so a full
    rebuild reproduces what migrate_registries_to_card_uid.py used to bolt on
    afterwards -- without this, a rebuild silently drops every UID field."""
    return {r["path"]: r["uid"] for r in load_jsonl(CARD_UID_INDEX)}


def build_title_index():
    """H1 title -> [relative paths]. Also a normalized-title -> [paths] map."""
    exact = defaultdict(list)
    norm = defaultdict(list)
    for p in [_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        rel = str(p.relative_to(IDEAS))
        m = H1_RE.search(p.read_text(encoding="utf-8", errors="replace"))
        if not m:
            continue
        title = m.group(1).strip()
        exact[title].append(rel)
        norm[norm_title(title)].append(rel)
    return dict(exact), dict(norm)


def connection_lines(text: str):
    """Every numbered `**Connection[s] to <title>:**` line in the whole file,
    as (item_number, raw_target, explanation). Whole-file, not section-scoped
    -- some cards carry the notes in a second numbered list or after a
    `## Source` subsection (see module docstring, correction 5)."""
    out = []
    for line in text.splitlines():
        im = ITEM_RE.match(line)
        if not im:
            continue
        cm = CONN_RE.match(im.group(2).strip())
        if cm:
            out.append((int(im.group(1)), cm.group(1).strip(), cm.group(2).strip()))
    return out


def resolve_target(raw: str, exact_idx, norm_idx, norm_keys):
    """Return (targets, unresolved_raw_list). targets is a list of
    {target_title, target_path, ambiguous, match}. Resolution order per
    candidate string: exact H1 -> normalized H1 -> unique normalized-prefix
    (connection notes routinely drop a card's parenthetical subtitle, e.g.
    'Kicking a Dog for Not Being Better at Calculus' for the card
    '...Calculus (On Judging Films by Craft vs. Art)') -> difflib >=0.90.
    Tries the whole string first (so 'NFL Films and the Historians of a
    Losing Battle' stays one card), then quoted segments, then ' and '
    splits."""
    def lookup(s):
        s = s.strip().strip('"“”').strip()
        if not s:
            return None
        n = norm_title(s)
        if s in exact_idx:
            return _hit(s, exact_idx[s], "exact")
        if n in norm_idx:
            return _hit(s, norm_idx[n], "normalized")
        pref = [k for k in norm_keys if k.startswith(n + " ") or n.startswith(k + " ")]
        # keep only if it collapses to one distinct card
        pref_paths = {p for k in pref for p in norm_idx[k]}
        if len(pref) >= 1 and len(pref_paths) == 1:
            return _hit(s, list(pref_paths), "prefix")
        close = difflib.get_close_matches(n, norm_keys, n=1, cutoff=0.90)
        if close:
            return _hit(s, norm_idx[close[0]], "fuzzy")
        return None

    def _hit(title, paths, how):
        return {"target_title": title, "target_path": paths[0],
                "ambiguous": len(paths) > 1,
                "all_paths": paths if len(paths) > 1 else None,
                "match": how}

    whole = lookup(raw)
    if whole:
        return [whole], []

    # multiple quoted segments: "X" and "Y" and "Z"
    quoted = re.findall(r"[\"“]([^\"”]+)[\"”]", raw)
    if len(quoted) > 1:
        got, missing = [], []
        for q in quoted:
            r = lookup(q)
            (got.append(r) if r else missing.append(q.strip()))
        if got:
            return got, missing

    if re.search(r"\s+and\s+|,\s|\s+&\s+", raw):
        got, missing = [], []
        for part in re.split(r"\s+and\s+|,\s+(?:and\s+)?|\s+&\s+", raw):
            part = part.strip().strip('"“”').strip()
            if not part:
                continue
            r = lookup(part)
            (got.append(r) if r else missing.append(part))
        if got:
            return got, missing

    return [], [raw.strip()]


def extract(exact_idx, norm_idx, path_to_uid):
    rows = []
    stats = defaultdict(int)
    item_positions = defaultdict(int)
    norm_keys = list(norm_idx)
    for p in sorted([_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        rel = str(p.relative_to(IDEAS))
        text = p.read_text(encoding="utf-8", errors="replace")
        connections = []
        for item_num, raw_target, note_expl in connection_lines(text):
            item_positions[item_num] += 1
            targets, unresolved = resolve_target(raw_target, exact_idx, norm_idx, norm_keys)
            for t in targets:
                tuid = path_to_uid.get(t["target_path"])
                if tuid:
                    t["target_uid"] = tuid
            full_note = f"**Connection to {raw_target}:** {note_expl}".strip()
            connections.append({
                "raw_target": raw_target,
                "note": full_note,
                "explanation": note_expl,
                "targets": targets,
                "unresolved_targets": unresolved,
                "vague": bool(VAGUE_RE.search(raw_target)) and not targets,
            })
            stats["connection_notes"] += 1
            stats["target_refs"] += len(targets) + len(unresolved)
            if not targets:
                stats["notes_fully_unresolved"] += 1
            if len(targets) + len(unresolved) > 1:
                stats["multi_target_notes"] += 1
        if connections:
            row = {"card_path": rel, "connections": connections}
            if rel in path_to_uid:
                row["card_uid"] = path_to_uid[rel]
            else:
                stats["cards_without_uid"] += 1
            rows.append(row)
            stats["cards_with_connections"] += 1
    stats["item_position_hist"] = dict(sorted(item_positions.items()))
    return rows, stats


def merged_title_aliases():
    """{normalized older title: normalized survivor title} from the same-source merge plans (the nine Addendum 6 pairs and the
    Addendum 12 Covering pair), if they exist."""
    out = {}
    for name in ("same_source_merge_plan_2026-10.json", "covering_merge_plan_2026-10.json"):
        plan = paths.ARCHIVE_INDEX / name
        if plan.exists():
            pairs = json.loads(plan.read_text(encoding="utf-8")).get("pairs", [])
            out.update({norm_title(p["older"]["title"]): norm_title(p["survivor"]["title"]) for p in pairs if p.get("status") == "ready"})
    return out


def reconcile(rows):
    """Subset check: every resonance_writeback.jsonl (source card, target
    title) pair must be present in the registry.

    resonance_writeback.jsonl is a frozen Phase B artifact, so its
    `target_file` paths predate later reorganizations (the 2026-09-20/21
    subfolder moves, filename normalization, dedup removals). A path that no
    longer exists is therefore NOT evidence of a lost note. Each stale path
    is re-resolved by filename (filename == title convention); a pair whose
    source card is no longer live at all (removed by dedup/renamed) is
    reported separately as `gone`, and only pairs whose source card IS live
    but whose note is absent count as genuinely `missing`.

    A note whose target card was merged away (Addendum 6, the same-source essay merges)
    now names the surviving card; the plan file `same_source_merge_plan_2026-10.json` and `covering_merge_plan_2026-10.json`
    supply older-title -> survivor-title aliases so such a pair is not counted missing.

    Returns (writeback_records, missing, stats)."""
    wb = load_jsonl(WRITEBACK_PATH)
    aliases = merged_title_aliases()
    reg = {}
    by_name = defaultdict(list)
    for r in rows:
        norm_targets = set()
        for c in r["connections"]:
            norm_targets.add(norm_title(c["raw_target"]))
            for t in c["targets"]:
                norm_targets.add(norm_title(t["target_title"]))
        reg[r["card_path"]] = norm_targets
    live_by_name = defaultdict(list)
    for p in [_p for _p in IDEAS.rglob("*.md") if _p.relative_to(IDEAS).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        live_by_name[p.name].append(str(p.relative_to(IDEAS)))

    missing = []
    stats = {"exact_path": 0, "re_resolved_by_name": 0, "gone": 0, "missing": 0}
    gone = []
    for w in wb:
        src = w["target_file"]
        m = re.match(r"\*\*Connection to (.+?):\*\*", w["note"])
        tgt_norm = norm_title(m.group(1)) if m else None
        if (IDEAS / src).exists():
            live_src, how = src, "exact_path"
        else:
            cands = live_by_name.get(Path(src).name, [])
            if len(cands) == 1:
                live_src, how = cands[0], "re_resolved_by_name"
            else:
                stats["gone"] += 1
                gone.append({"source": src, "target": m.group(1) if m else w["note"][:60]})
                continue
        stats[how] += 1
        tgt_alt = aliases.get(tgt_norm) if tgt_norm else None
        if live_src not in reg or (tgt_norm and tgt_norm not in reg[live_src] and tgt_alt not in reg[live_src]):
            stats["missing"] += 1
            missing.append({"source": src, "live_source": live_src,
                            "target": m.group(1) if m else w["note"][:60]})
    stats["gone_pairs"] = gone
    return wb, missing, stats


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--spot-check", type=int, default=0,
                    help="print N random registry rows next to the raw card lines")
    args = ap.parse_args()

    if not IDEAS.exists():
        raise SystemExit(f"missing: {IDEAS}")

    exact_idx, norm_idx = build_title_index()
    path_to_uid = load_path_to_uid()
    rows, stats = extract(exact_idx, norm_idx, path_to_uid)
    wb, missing, rstats = reconcile(rows)

    print("=" * 70)
    print("Resonance Registry extraction")
    print("=" * 70)
    print(f"cards with >=1 connection note : {stats['cards_with_connections']}")
    print(f"connection notes total         : {stats['connection_notes']}")
    print(f"  fully unresolved target      : {stats['notes_fully_unresolved']}")
    print(f"  multi-target notes           : {stats['multi_target_notes']}")
    print(f"target references (resolved+unresolved): {stats['target_refs']}")
    print(f"item-number positions          : {stats['item_position_hist']}")
    print()
    print(f"--- reconciliation (SUBSET check vs resonance_writeback.jsonl) ---")
    print(f"Phase B writeback notes         : {len(wb)}  (known: {KNOWN_WRITEBACK_COUNT})")
    print(f"registry connection notes       : {stats['connection_notes']}")
    print(f"non-Phase-B notes (draft-time + Aug batches): "
          f"{stats['connection_notes'] - len(wb)}")
    print(f"  source path still live as-is          : {rstats['exact_path']}")
    print(f"  source path stale, re-resolved by name: {rstats['re_resolved_by_name']}")
    print(f"  source card no longer live (removed/renamed since Phase B; informational): {rstats['gone']}")
    print(f"cards without a Card UID in card_uid_index: {stats['cards_without_uid']}")
    if missing:
        print(f"\n!!! {len(missing)} Phase B writeback pairs whose source card IS live but whose note is NOT in the registry:")
        for m in missing[:40]:
            print(f"    {m['live_source']}  ->  {m['target']}")
        print("    (this IS a real problem -- a parse gap or a lost note. Investigate.)")
    else:
        print("OK - every Phase B writeback pair with a live source card is present in the registry.")

    if args.spot_check:
        print(f"\n--- spot check: {args.spot_check} random cards ---")
        for r in random.sample(rows, min(args.spot_check, len(rows))):
            print(f"\n{r['card_path']}")
            raw = (IDEAS / r["card_path"]).read_text(encoding="utf-8", errors="replace")
            raw_conn = connection_lines(raw)
            print(f"  card has {len(raw_conn)} connection line(s); registry has "
                  f"{len(r['connections'])}")
            for c in r["connections"]:
                tp = ", ".join(t["target_path"] for t in c["targets"]) or \
                     f"(UNRESOLVED: {c['unresolved_targets']})"
                print(f"    - {c['raw_target']}  ->  {tp}")

    if args.dry_run:
        print("\nDRY RUN - nothing written.")
        return

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(rows)} rows -> {OUT_PATH}")
    if missing:
        print("NOTE: reconciliation gaps above -- registry written anyway so the "
              "gap list can be worked, but do not treat this as done until it's clear.")


if __name__ == "__main__":
    main()

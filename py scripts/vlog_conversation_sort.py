#!/usr/bin/env python3
"""
vlog_conversation_sort.py

Sort vlog Summary cards of entries that are primarily talking into the Conversation category (Carlos, 2026-11-30:
Conversation sits beside Ideas and Journaling; entries that are mainly Carlos talking to himself or to another person need
their own handling and, like Journaling, can be a source of Ideas).

The set: entries whose Idea review gave the idea type `monologue: talking` and no other type (213 on 2026-11-30). Entries
that have talking plus another type (essay-worthy, premise ...) stay in Journaling: talking is not their main mode.
Subfolder = who he is talking to: a person's first name when the entry's one-line or title says he is addressing that
person (names taken from `name_context.json`), only if at least three entries do, `Other People` for the rest of the
named listeners, and `Self` when no listener is named (him, the camera, a recording to himself).

For each sorted entry the Summary card moves from `Catalog/Journaling/<year>/<month>/` to
`Catalog/Conversation/<subfolder>/` (same file name); its header becomes `Category: Conversation` plus
`Conversation: <subfolder>`; a Cataloguing Note records the move; its path in `vlog_summary_cards.jsonl` becomes
`../Conversation/<subfolder>/<file>` (relative to Catalog/Journaling, so the resonance and name scripts still find it);
`Archive Index/conversation_sort.json` records source uid -> subfolder so the move can be repeated. Idempotent: a card
already moved is left alone, and a card that a re-render of the Summary cards put back into Journaling is moved again.
The summary-card writer (`vlog_summary_write_cards.py`) is not changed: after any re-render run this script again.
A zip of the cards it moves is saved first in `Archive Index/_backups/`. Dry run (counts, samples) unless --apply.

Usage:
    python3 "py scripts/vlog_conversation_sort.py"
    python3 "py scripts/vlog_conversation_sort.py" --apply

Project: Personal Archaeology — Cataloguing (Conversation)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only (imports pa.passes.vlog_summary, which uses ANTHROPIC_API_KEY only to submit and fetch; no API call here)
"""
import argparse
import json
import re
import shutil
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import paths  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402
import names_variants_csv as nv  # noqa: E402

JOURNALING = paths.CATALOG / "Journaling"
CONVERSATION = paths.CATALOG / "Conversation"
REGISTRY = paths.ARCHIVE_INDEX / "vlog_summary_cards.jsonl"
SIDECAR = paths.ARCHIVE_INDEX / "conversation_sort.json"
BACKUPS = paths.ARCHIVE_INDEX / "_backups"
TALKING = "monologue: talking"
MIN_PER_NAME = 3
LISTENER_RE = re.compile(
    r"\b(?:speak(?:s|ing)?|talk(?:s|ing)?|address(?:es|ing)?|tell(?:s|ing)?|writ(?:es|ing)|record(?:s|ing)?|messag(?:e|es|ing)|"
    r"vent(?:s|ing)?|rehears(?:es|ing)|confront(?:s|ing)?)\b[^.;]{0,70}?\b(?:to|for|with|at)\s+(?:his |her |their |the )?"
    r"(?:(?:ex|ex-boyfriend|former partner|friend|boyfriend|dog|cat|therapist|mother|sister|brother|late|old|best friend) )?"
    r"([A-Z][a-z]+)")


def listener_names():
    """First names Carlos refers to (from the names index context), the only words accepted as a listener."""
    out = {e["name"] for e in nv.context().values() if e["category"] == "Persons" and e["name"].isalpha() and e["name"][:1].isupper()}
    return out | {"Bryan", "John"}


def listener(record, names):
    for text in (record.get("one_line", ""), record.get("title", "")):
        m = LISTENER_RE.search(text)
        if m and m.group(1) in names:
            return m.group(1)
    return None


def plan(parsed, manifest, registry, names):
    """-> [(source_uid, card file name, subfolder)] for the talking-only entries that have a Summary card."""
    raw = {}
    for cid, rec in parsed.items():
        types = rec.get("idea_types") or []
        src = manifest[cid]["source_uid"]
        if types and set(types) == {TALKING} and src in registry:
            raw[src] = listener(rec, names)
    counts = Counter(v for v in raw.values() if v)
    out = []
    for src, who in raw.items():
        sub = "Self" if not who else who if counts[who] >= MIN_PER_NAME else "Other People"
        out.append((src, Path(registry[src]["path"]).name, sub))
    return sorted(out, key=lambda x: (x[2], x[1]))


def locate(registry_row):
    """The card's file wherever it is now: its registry path, or Conversation/ if already moved."""
    return (JOURNALING / registry_row["path"]).resolve()


def move_card(src_file, dest_dir, sub, today="2026-11-30"):
    text = src_file.read_text(encoding="utf-8")
    text = text.replace("Category: Journaling\nCard Type: Summary", f"Category: Conversation\nConversation: {sub}\nCard Type: Summary", 1)
    note = (f"- Sorted into Conversation/{sub} on {today}: an entry that is primarily Carlos talking (Idea review type "
            f"{TALKING} only), so it is handled as a conversation, not a journal entry.")
    if "- Sorted into Conversation/" not in text:
        text = text.rstrip("\n") + "\n" + note + "\n"
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / src_file.name).write_text(text, encoding="utf-8")
    src_file.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    parsed = json.loads(vs.SPEC.parsed_path.read_text(encoding="utf-8"))["parsed"]
    manifest = json.loads(vs.SPEC.manifest_path.read_text(encoding="utf-8"))
    registry = {}
    for line in REGISTRY.open(encoding="utf-8"):
        r = json.loads(line)
        registry[r["source_uid"]] = r
    items = plan(parsed, manifest, registry, listener_names())
    print(f"entries to sort {len(items)}: {dict(Counter(sub for _, _, sub in items))}")
    todo = [(s, f, sub) for s, f, sub in items if locate(registry[s]).exists() and "Journaling" in locate(registry[s]).parts]
    print(f"cards still in Journaling to move now: {len(todo)}")
    for s, f, sub in items[:3] + items[-2:]:
        print(f"  {sub:14} {f[:100]}")
    if not args.apply:
        print("\nDRY RUN - nothing moved. Re-run with --apply.")
        return
    if todo:
        BACKUPS.mkdir(exist_ok=True)
        with zipfile.ZipFile(BACKUPS / "conversation_sort_cards_pre_move_2026-11-30.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for s, f, sub in todo:
                z.write(locate(registry[s]), arcname=Path(registry[s]["path"]).as_posix())
            z.write(REGISTRY, arcname="vlog_summary_cards.jsonl")
    for s, f, sub in todo:
        move_card(locate(registry[s]), CONVERSATION / sub, sub)
    for s, f, sub in items:
        registry[s]["path"] = f"../Conversation/{sub}/{f}"
    tmp = REGISTRY.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in registry.values()), encoding="utf-8")
    tmp.replace(REGISTRY)
    SIDECAR.write_text(json.dumps({"about": "source uid -> Conversation subfolder, written by vlog_conversation_sort.py",
                                   "entries": {s: sub for s, _, sub in items}}, indent=1), encoding="utf-8")
    print(f"\nMoved {len(todo)} cards; registry and {SIDECAR.name} updated.")


if __name__ == "__main__":
    main()

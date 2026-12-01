#!/usr/bin/env python3
"""
vlog_summary_write_cards.py

Card writer for the vlog summary-card pass (Pass 1). Turns the model's validated output into
markdown summary cards in the layout Carlos set on 2026-11-29:

    Catalog/Journaling/YYYY/MM_MONTH/YYYY.MM.DD <entry title>.md
    Catalog/Journaling/_undated/undated <entry title>.md          (no usable date)

The 5-10 word title comes from the model and is the same on the card (H1) and in the file name;
characters that cannot go in a file name (/ : \\ * ? " < > |) are stripped from the file name
only. If two cards would get the same name the second gets " (2)", " (3)", ...

A card carries the same header block as an idea card (Category, dates, Idea Date, Source Word
Count(s), Card UID) with `Category: Journaling` and `Card Type: Summary`, so it can never be
mistaken for an idea card; then the one-line summary, the detailed summary (one block per topic,
with specifics and exact quotes), names, location and metadata, voice, the Idea? result (types,
confidence, the quote behind each type, note), a Resonance section left for the later resonance
step, and `## Source Files` citing the vlog transcript by `source-uid:`.

Card UIDs are random uuid4, minted once, and remembered in `Archive Index/vlog_summary_cards.jsonl`
(source uid -> card uid, path), so a re-run keeps each card's UID and path and only rewrites
the content (the Created date is kept).

Not written as Journaling cards:
  * conversations (CONVERSATIONS in vlog_summary_pilot.py; "Talk with Bryan"): held in
    `Catalog/Conversation/<name>/` (Carlos, 2026-11-29: not a journaling
    entry; likely future work), never in Catalog;
  * entries with no usable record, or with problems a retry could still fix (an inexact quote, a missing
    idea quote, a block with no quote; a bad span anchor alone, or a few quotes under the minimum, does not hold a card): listed in the report as held for review. Accepted
    notes (summary over its length band, titles over 10 words) do not hold a card.

Inputs: the batch result (`vlog_summary_parsed.json`, after fetch and retry) or, with
`--source pilot`, the 35-entry pilot (`vlog_summary_pilot/results.jsonl`).

DRY RUN BY DEFAULT: prints what would be written (counts, folders, collisions, held entries, a
sample card path) and writes nothing. --apply writes the cards and the registry. `--dest` writes
the cards somewhere else (for review) without touching the registry.

Guard (2026-11-29): the scripts that read every .md under Catalog now skip `Catalog/Journaling/`, so
summary cards are not picked up as idea cards (tests/test_catalog_guard.py keeps it that way). The
two snapshot files are exempt on purpose: a backup must include the Journaling cards. Summary cards are
not in card_uid_index.jsonl (mint_card_uids.py skips them); their UIDs are in vlog_summary_cards.jsonl.

Usage:
    python3 "py scripts/vlog_summary_write_cards.py"                       # dry run on the batch result
    python3 "py scripts/vlog_summary_write_cards.py" --source pilot        # dry run on the pilot
    python3 "py scripts/vlog_summary_write_cards.py" --source pilot --include-held --dest /tmp/cards --apply

Project: Personal Archaeology — Cataloguing (Journaling, vlog)
Status: active (new 2026-11-29; dry-run default)
Needs: stdlib only (the imported pilot module needs pip anthropic and ANTHROPIC_API_KEY only for API calls, which this script never makes)
"""
import argparse
import json
import re
import sys
import uuid
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import paths  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402
import vlog_summary_pilot as pilot  # noqa: E402  (CONVERSATIONS, MONTHS)
import vlog_summary_retry as vretry  # noqa: E402  (retryable)

DEST = paths.CATALOG / "Journaling"
REGISTRY = paths.ARCHIVE_INDEX / "vlog_summary_cards.jsonl"
HOLD_DIR = paths.CATALOG / "Conversation"      # Carlos, 2026-11-30: conversations live in Catalog/Conversation/<name>/
BAD_FILE_CHARS = re.compile(r'[/:\\*?"<>|]')
DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}:\d{2}))?$")
PROMPT_FILE = "Briefs and Documentation/Vlog Summary Prompt - DRAFT for sign-off.md"


def load_batch():
    data = json.loads(vs.SPEC.parsed_path.read_text(encoding="utf-8"))
    manifest = json.loads(vs.SPEC.manifest_path.read_text(encoding="utf-8"))
    out = []
    for cid, m in manifest.items():
        out.append({"source_uid": m["source_uid"], "file": m["file"], "words": m["words"], "date": m["date"],
                    "prompt_version": m["prompt_version"], "record": data["parsed"].get(cid),
                    "problems": data["flagged"].get(cid, [])})
    return out


def load_pilot():
    out = []
    for line in (pilot.OUT_DIR / "results.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        d = pilot.parse_date(Path(r["file"]).name)
        dt = ("-".join(d[:3]) + (f" {d[3][:2]}:{d[3][2:]}" if d[3] else "")) if d else None
        out.append({"source_uid": r["source_uid"], "file": r["file"], "words": r["words"], "date": dt,
                    "prompt_version": r["prompt_version"], "record": r.get("output"), "problems": r.get("problems", [])})
    return out


def card_location(title, dt):
    """(folder relative to the destination, file stem) for a title and an entry date string or None."""
    clean = re.sub(r"\s+", " ", BAD_FILE_CHARS.sub("", title)).strip().rstrip(".")
    m = DATE_RE.match(dt or "")
    if m and m.group(3) != "00":
        y, mo, d = m.group(1), m.group(2), m.group(3)
        return f"{y}/{mo}_{pilot.MONTHS[int(mo) - 1]}", f"{y}.{mo}.{d} {clean}"
    return "_undated", f"undated {clean}"


def render(rec, item, card_uid, created, today):
    dt = item["date"]
    m = DATE_RE.match(dt or "")
    idea_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m and m.group(3) != "00" else "undated"
    types = rec["idea_types"]
    L = ["Category: Journaling", "Card Type: Summary", f"Card Created Date: {created}", f"Card Modified Date: {today}",
         f"Idea Date: {idea_date}", f"Source Word Count(s): {item['words']}", f"Card UID: {card_uid}",
         f"Idea?: {'TRUE' if rec['idea'] else 'FALSE'}", f"Idea Types: {', '.join(types) if types else 'none'}",
         f"Idea Confidence: {rec['idea_confidence']}", f"Voice: {rec['voice']}", "",
         f"# {rec['title']}", "", "## One Line", rec["one_line"], "", "## Detailed Summary"]
    if dt:
        L.insert(L.index("## One Line"), f"Entry date and time: {dt}\n")
    for i, b in enumerate(rec["blocks"], 1):
        L += ["", f"### Part {i}", b.get("summary", "")]
        if b.get("specifics"):
            L += ["", "Specifics: " + "; ".join(b["specifics"])]
        for q in b.get("quotes") or []:
            L += ["", f"> {q}"]
    n = rec["names"]
    L += ["", "## Names"] + [f"- {k.capitalize()}: {', '.join(v)}" for k, v in n.items() if v]
    if not any(n.values()):
        L.append("- none named")
    L += ["", "## Location and Metadata"] + ([f"- {x}" for x in rec["location_and_metadata"]] or ["- none stated"])
    L += ["", "## Idea?", f"{'TRUE' if rec['idea'] else 'FALSE'} ({rec['idea_confidence']})."]
    for t, q in (rec.get("idea_quotes") or {}).items():
        L.append(f"- {t}: > {q}")
    if rec.get("idea_note"):
        L += ["", f"Note: {rec['idea_note']}"]
    L += ["", "## Resonance", "Not yet run.", "", "## Source Files",
          f"- `{idea_date}` | vlog_transcript | whole | Vlog transcript (validated), summarized in full | source-uid:{item['source_uid']}",
          "", "## Cataloguing Notes",
          f"- Summary written by {pilot.MODEL} with prompt {item['prompt_version']} (`{PROMPT_FILE}`); quotes checked against the transcript by code.",
          f"- Source: {item['file']}"]
    if rec.get("snapped_pieces"):
        L.append(f"- {rec['snapped_pieces']} quote(s) or anchor(s) differed from the transcript only in case or edge punctuation and were replaced with the transcript's exact text.")
    if rec.get("snapped_fuzzy"):
        L.append(f"- {rec['snapped_fuzzy']} of those differed by a word or two from the transcript (a dropped or added filler word, or a transcription error the model had corrected) and now carry the transcript's wording.")
    held = [p for p in item["problems"]]
    if held:
        L.append("- Check notes kept: " + "; ".join(held))
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Write vlog summary cards; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true", help="write the cards (and the registry, unless --dest is given)")
    ap.add_argument("--source", choices=["batch", "pilot"], default="batch")
    ap.add_argument("--dest", help="write cards under this folder instead of Catalog/Journaling (registry untouched)")
    ap.add_argument("--include-held", action="store_true", help="also write cards that still have retryable problems (for testing)")
    args = ap.parse_args()
    dest = Path(args.dest) if args.dest else DEST
    items = load_pilot() if args.source == "pilot" else load_batch()

    registry = {}
    if REGISTRY.exists():
        for line in REGISTRY.open(encoding="utf-8"):
            r = json.loads(line)
            registry[r["source_uid"]] = r
    used = {r["path"] for r in registry.values()}
    plan, held, conv, missing = [], [], [], []
    counts = Counter()
    for item in sorted(items, key=lambda i: (i["date"] or "9999", i["file"])):
        rec = item["record"]
        if rec is None:
            missing.append(item)
            continue
        if Path(item["file"]).name in pilot.CONVERSATIONS:
            conv.append(item)
            continue
        # A span anchor only locates a passage for later segmentation; it is not shown on the card. A card is held
        # for a bad quote, not for a bad anchor (the anchor problem is kept in the card's Cataloguing Notes).
        fix = [p for p in vretry.retryable(item["problems"]) if "span_start" not in p and "span_end" not in p and " quotes, need " not in p]   # a few quotes under the 1-per-400-words minimum is a note, not a hold (Carlos, 2026-11-29)
        if fix and not args.include_held:
            held.append((item, fix))
            continue
        prior = registry.get(item["source_uid"])
        folder, stem = card_location(rec["title"], item["date"])
        rel = f"{folder}/{stem}.md"
        if prior and prior["path"] == rel:
            used.add(rel)
            plan.append((item, rel, prior))
            counts["idea_true"] += bool(rec["idea"])
            counts["undated"] += folder == "_undated"
            continue
        if prior:                                   # the model gave a new title: the file is renamed, the card UID kept
            used.discard(prior["path"])
            counts["renamed"] += 1
        k, base = 2, rel
        while rel in used:
            rel = base[:-3] + f" ({k}).md"
            k += 1
            counts["collisions"] += 1
        used.add(rel)
        plan.append((item, rel, prior))
        counts["undated"] += folder == "_undated"
        counts["idea_true"] += bool(rec["idea"])
        counts["new"] += prior is None
    print(f"source: {args.source}; entries {len(items)}; cards to write {len(plan)} "
          f"({counts['new']} new, {len(plan) - counts['new']} already registered); "
          f"held for review {len(held)}; conversations {len(conv)}; no usable record {len(missing)}")
    print(f"Idea? TRUE {counts['idea_true']} of {len(plan)}; undated (in _undated/) {counts['undated']}; "
          f"name collisions resolved {counts['collisions']}; renamed after a new title {counts['renamed']}")
    print(f"destination: {dest}{'' if not args.dest else '  (registry will not be updated)'}")
    for item, rel, _ in plan[:3]:
        print(f"  e.g. {rel}")
    if conv:
        for item in conv:
            print(f"  conversation held (not Catalog): {Path(item['file']).name} -> {HOLD_DIR / pilot.CONVERSATIONS[Path(item['file']).name]}")
    if held:
        print("held for review (retryable problems):")
        for item, fix in held[:12]:
            print(f"  {Path(item['file']).name}: {fix[0][:70]}{' (+%d more)' % (len(fix) - 1) if len(fix) > 1 else ''}")
        if len(held) > 12:
            print(f"  ... and {len(held) - 12} more")
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    today = date.today().isoformat()
    new_rows = []
    for item, rel, prior in plan:
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        created = today
        card_uid = str(uuid.uuid4())
        if prior:
            card_uid = prior["card_uid"]
            created = prior.get("created", today)
        if prior and prior["path"] != rel and not args.dest and (dest / prior["path"]).exists():
            (dest / prior["path"]).unlink()           # renamed card: the old file goes (same UID, new name)
        path.write_text(render(item["record"], item, card_uid, created, today), encoding="utf-8")
        new_rows.append({"source_uid": item["source_uid"], "card_uid": card_uid, "path": rel, "created": created,
                         "prompt_version": item["prompt_version"]})
    for item in conv:
        name = pilot.CONVERSATIONS[Path(item["file"]).name]
        rec = item["record"]
        folder, stem = card_location(rec["title"], item["date"])
        out = ((dest / "_conversations" if args.dest else HOLD_DIR) / name / f"{stem}.md")
        out.parent.mkdir(parents=True, exist_ok=True)
        text = render(rec, item, str(uuid.uuid4()), today, today).replace(
            "Category: Journaling\nCard Type: Summary", f"Category: Conversation\nConversation: {name}\nCard Type: Summary", 1)
        out.write_text(text, encoding="utf-8")
    if not args.dest:
        registry.update({r["source_uid"]: r for r in new_rows})
        REGISTRY.parent.mkdir(parents=True, exist_ok=True)
        tmp = REGISTRY.with_suffix(".jsonl.tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for r in registry.values():
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        tmp.replace(REGISTRY)
    print(f"\nwrote {len(plan)} cards under {dest}" + ("" if args.dest else f" and updated {REGISTRY.name}"))


if __name__ == "__main__":
    main()

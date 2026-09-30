#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_fix_composer_shorthand.py. Not maintained; may reference paths or services that no longer exist.
"""Use shorthand composer/team names in the collision-disambiguation suffix
of proposed filenames (e.g. 'Kander & Ebb' instead of 'John Kander', 'JRB'
instead of 'Jason Robert Brown').

Scope: category == 'Musical Theater' only. That's the domain the "composing
team" framing came from (Kander & Ebb, R & H, etc.); Classical/Pop-Rock/Opera
entries keep full composer names for now, since fixed-team conventions don't
generalize cleanly there (e.g. several pop composers in this library are
stored under legal name rather than stage name, so a mechanical last-name
shorthand would be wrong for them — a separate issue from this one).

Recomputes _proposed_name for ALL entries from scratch (same per-folder
collision algorithm as smi_full_run.cmd_collect) so multi-way collisions
still resolve correctly, then rewrites full_results.json and regenerates
reports. Does not touch any real sheet-music files.
"""
import json
import shutil
from pathlib import Path

from smi_pilot_inventory import sanitize_filename
from smi_full_run import OUT_JSON, write_reports

# Fixed, well-known musical-theater songwriting teams. Subset-matched against
# a file's composers list, so an incidental extra collaborator (e.g. Rupert
# Holmes finishing "Curtains" after Fred Ebb's death) doesn't break the match.
TEAM_SHORTHANDS = [
    ({"John Kander", "Fred Ebb"}, "Kander & Ebb"),
    ({"Richard Rodgers", "Oscar Hammerstein II"}, "R & H"),
    ({"Richard Rodgers", "Oscar Hammerstein"}, "R & H"),
    ({"Frederick Loewe", "Alan Jay Lerner"}, "Lerner & Loewe"),
    ({"Jerry Bock", "Sheldon Harnick"}, "Bock & Harnick"),
    ({"Stephen Flaherty", "Lynn Ahrens"}, "Ahrens & Flaherty"),
    ({"Claude-Michel Schönberg", "Alain Boublil"}, "B & S"),
    ({"Harvey Schmidt", "Tom Jones"}, "Schmidt & Jones"),
    ({"Benny Andersson", "Bjorn Ulvaeus"}, "ABBA"),
]

# Solo composers whose plain last name would be ambiguous, non-idiomatic, or
# collide with something else — explicit shorthand instead.
SOLO_OVERRIDES = {
    "Jason Robert Brown": "JRB",
    "Andrew Lloyd Webber": "ALW",
    "Michael R. Jackson": "M.R. Jackson",  # avoid collision with Michael Jackson
}

NAME_SUFFIXES = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}


def shorthand_last_name(name: str) -> str:
    parts = name.split()
    while parts and parts[-1].strip(".").lower() in NAME_SUFFIXES:
        parts.pop()
    if not parts:
        return name
    last = parts[-1]
    if len(last.strip(".")) <= 2:
        # likely a bare initial / mononym-style credit (e.g. "Lebo M.") —
        # truncating further would lose the identifying part of the name.
        return name
    return last


def composer_shorthand(composers: list[str], category: str | None) -> str:
    if not composers:
        return "Unknown"
    if category != "Musical Theater":
        return composers[0]
    cset = set(composers)
    for team_set, label in TEAM_SHORTHANDS:
        if team_set <= cset:
            return label
    primary = composers[0]
    return SOLO_OVERRIDES.get(primary, shorthand_last_name(primary))


def main() -> None:
    data = json.loads(OUT_JSON.read_text())
    backup = OUT_JSON.with_suffix(".json.bak2")
    shutil.copy(OUT_JSON, backup)

    by_folder: dict[str, dict[str, str]] = {}
    changes = []
    for cid in sorted(data):
        r = data[cid]
        if "error" in r:
            continue
        folder = str(Path(r["_path"]).parent)
        taken = by_folder.setdefault(folder, {})
        name = sanitize_filename(r["title"])
        if name.lower() in taken:
            comp = composer_shorthand(r.get("composers") or [], r.get("category"))
            name = sanitize_filename(f"{r['title']} ({comp})")
            n = 2
            while name.lower() in taken:
                name = sanitize_filename(f"{r['title']} ({comp}) {n}")
                n += 1
        taken[name.lower()] = cid
        if name != r["_proposed_name"]:
            changes.append((r["_path"], r["_proposed_name"], name))
        r["_proposed_name"] = name

    OUT_JSON.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    write_reports(data)

    print(f"\n{len(changes)} filenames changed (backup at {backup.name}):\n")
    for path, before, after in changes:
        print(f"- {path}\n    before: {before}\n    after:  {after}")


if __name__ == "__main__":
    main()

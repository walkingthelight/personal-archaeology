#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_fix_disambiguation.py. Not maintained; may reference paths or services that no longer exist.
"""Rebuild proposed filenames for same-title collision groups using a better
signal than a bare running number, and apply it *consistently* to every
member of a group (previously only the 2nd+ occurrence got any suffix at
all, which silently left one arbitrary file with no distinguishing info).

Per colliding group (same folder + same sanitized title), each member's
descriptor is chosen in priority order:
  1. Musical key, parsed from the file's *original* filename (e.g. "Snow Song
     Amaj.pdf" -> "A") — this is what forScore's keysf/keymi keywords get
     populated from too (see smi_keysig.py). Only used when it disambiguates.
  2. Voicing/arrangement text (e.g. "Piano/Conductor Score" vs "Piano/Vocal
     Score"), when distinct across the members that lack a key.
  3. Composer/team shorthand alone (previous behavior), applied to every
     member of the group now, not just the collision-losers.
A final numeric suffix only kicks in if two members still land on the exact
same candidate name after all of the above.

Edits full_run/full_results.json in place (backup written alongside),
regenerates reports. Does not touch any real sheet-music files — that's a
separate smi_sync_pending.py sync pass after this.
"""
import json
import re
import shutil
from pathlib import Path

from smi_pilot_inventory import sanitize_filename, forscore_fields
from smi_fix_composer_shorthand import composer_shorthand
from smi_keysig import parse_key, key_display
from smi_full_run import OUT_JSON, write_reports

# short arrangement/voicing tokens worth surfacing in a filename, in place of
# the model's full voicing sentence (e.g. "SATB" instead of "SATB and Piano
# with Optional Instrumental Accompaniment")
VOICING_TOKEN_RE = re.compile(
    r"\b(TTBB|TTB|SATB|SSAA|SSA|SAB|SAT|SA|Octavo|2-?Part|3-?Part|4-?Part|"
    r"Solo|Duet|Reprise|Unison|A ?Cappella|Piano/Conductor|Piano/Vocal|"
    r"Piano-Conductor|Piano-Vocal|Vocal Score|Lead Sheet)\b",
    re.IGNORECASE,
)


def voicing_token(voicing: str) -> str | None:
    m = VOICING_TOKEN_RE.search(voicing)
    return m.group(1) if m else None


def main() -> None:
    data = json.loads(OUT_JSON.read_text())
    backup = OUT_JSON.with_suffix(".json.bak4")
    shutil.copy(OUT_JSON, backup)

    by_group: dict[tuple[str, str], list[str]] = {}
    for cid in sorted(data):
        r = data[cid]
        if "error" in r:
            continue
        folder = str(Path(r["_path"]).parent)
        title_key = sanitize_filename(r["title"]).lower()
        by_group.setdefault((folder, title_key), []).append(cid)

    changes = []
    keyed = 0
    for (folder, _), cids in by_group.items():
        if len(cids) == 1:
            cid = cids[0]
            r = data[cid]
            name = sanitize_filename(r["title"])
            if name != r["_proposed_name"]:
                changes.append((r["_path"], r["_proposed_name"], name))
            r["_proposed_name"] = name
            r.pop("_key", None)
            continue

        members = [data[cid] for cid in cids]
        title = members[0]["title"]

        key_by_cid = {}
        for cid, r in zip(cids, members):
            orig_stem = Path(r["_path"]).stem
            k = parse_key(orig_stem)
            if k:
                key_by_cid[cid] = k
        # only use key as a descriptor where it's actually unique per member
        key_values = list(key_by_cid.values())
        if len(set(key_values)) != len(key_values):
            key_by_cid = {}  # collision within the key itself -- bail to next tier

        no_key_cids = [cid for cid in cids if cid not in key_by_cid]
        voicing_by_cid = {}
        if len(no_key_cids) > 1:
            tokens = {cid: voicing_token(data[cid].get("voicing") or "") for cid in no_key_cids}
            found = {cid: t for cid, t in tokens.items() if t}
            if len(found) > 1 and len(set(found.values())) == len(found):
                voicing_by_cid = found

        taken: dict[str, str] = {}
        for cid, r in zip(cids, members):
            comp = composer_shorthand(r.get("composers") or [], r.get("category"))
            descriptor = None
            if cid in key_by_cid:
                descriptor = key_display(*key_by_cid[cid])
                keyed += 1
                r["_key"] = key_by_cid[cid]
            elif cid in voicing_by_cid:
                descriptor = voicing_by_cid[cid]
            else:
                r.pop("_key", None)

            if descriptor:
                name = sanitize_filename(f"{title} ({comp}, {descriptor})")
            else:
                name = sanitize_filename(f"{title} ({comp})")

            n = 2
            base = name
            while name.lower() in taken:
                name = sanitize_filename(f"{Path(base).stem} {n}")
                n += 1
            taken[name.lower()] = cid

            if name != r["_proposed_name"]:
                changes.append((r["_path"], r["_proposed_name"], name))
            r["_proposed_name"] = name

    # refresh Keywords for every entry: migrated difficulty:N keyword
    # (dropping the deprecated forScore-difficulty:N) plus any new keysf/keymi
    # from a _key we just set above -- applies library-wide, not just to
    # collision groups.
    for r in data.values():
        if "error" in r:
            continue
        r["_forscore"] = forscore_fields(r)

    OUT_JSON.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    write_reports(data)

    print(f"\n{len(changes)} filenames changed (backup at {backup.name}); "
          f"{keyed} entries got a musical key tag.\n")
    for path, before, after in changes:
        print(f"- {path}\n    before: {before}\n    after:  {after}")


if __name__ == "__main__":
    main()

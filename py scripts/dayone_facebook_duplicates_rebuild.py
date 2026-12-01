#!/usr/bin/env python3
"""
dayone_facebook_duplicates_rebuild.py

Rebuilds the Day One <-> Facebook cross-posting duplicate check
(`dayone_facebook_duplicates.jsonl`, originally built 2026-09-19) to fix a
real gap found 2026-09-23 while investigating why a live duplicate card
pair ("The Black-Friend Quota") evaded the checks meant to catch it.

ROOT CAUSE (confirmed in code, not guessed): `mint_source_uids.py`'s
`mint_facebook()` deliberately hashes RAW Facebook post text -- its own
docstring documents this as an intentional identity-anchoring choice, not
a bug (raw-byte identity shouldn't shift based on how you choose to
interpret encoding). Facebook's export has a well-known mojibake bug
(UTF-8 double-encoded as Latin-1); the main Cataloguing pipeline's
`facebook_extract_text.py` already found and fixed this for card-drafting
purposes, verified clean against all 8,527 non-ASCII posts in the export.
But the original `dayone_facebook_duplicates.jsonl` (whose own build
script no longer exists under any name in this scripts folder) compared
this RAW, uncorrected Facebook text against ALREADY-CLEAN Day One text for
SIMILARITY -- not identity -- which silently suppresses the similarity
score for any post containing an affected character (apostrophes, curly
quotes, em-dashes -- i.e. nearly all natural writing). This script does
NOT change `mint_source_uids.py` or its content_hash convention (Carlos,
2026-09-23: no re-minting) -- it fixes the downstream SIMILARITY
comparison only, while still recording the same raw-byte content_hash
Facebook posts already carry, so `mint_source_uids.py`'s existing
(content_hash, timestamp) skip-list join keeps working unchanged.

SECOND FIX: widens the date-matching window. The original script's exact
matching approach is unknown (no source survives), but Carlos's own
instinct (2026-09-23) -- some cross-posted pairs may be off by a day due
to a mistyped date in the source material -- is real and worth guarding
against even though it did NOT explain the Black-Friend-Quota miss (that
pair's two dates agreed exactly; the mojibake fix alone explains it, see
the write-up doc). This script matches every Day One entry against every
Facebook post within +/-1 calendar day, not just the same day.

Candidate pool: same four journals as the original 2026-09-19 pass (Main
Journal / Musings / Just The Ideas, sir. / My Dream Theater) -- no
evidence surfaced that this scope was itself the problem, so it's kept
as-is rather than widened speculatively.

DRY-RUN ONLY. Writes a new diagnostic file
(`dayone_facebook_duplicates_rebuild_candidates.jsonl`), never touches the
live `dayone_facebook_duplicates.jsonl` or any index. Reports a diff
against the existing registry: how many candidate pairs are already known
(sanity check), how many are new because of the encoding fix, how many
are new only because of the wider date window, and how many of the new
ones already have a live card on both sides (needing the same
content-verification + pointer-stub treatment as the Same-Batch Duplicate
Cleanup spec, once Carlos gives the go-ahead to execute).

Usage:
    ./dayone_facebook_duplicates_rebuild.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import json
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHIVE
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive Index"
RSD = ARCHAEOLOGY / "Raw Source Data"
CATALOG = ARCHAEOLOGY / "Catalog"

DAYONE_DIR = RSD / "DayOne" / "09-06-2026_DayOne Export"
DAYONE_JOURNALS = ["Main Journal.json", "Musings.json", "Just The Ideas, sir..json", "My Dream Theater.json"]

FACEBOOK_TEXT_EXTRACTED = ARCHIVE_INDEX / "facebook_text_extracted.jsonl"
EXISTING_REGISTRY = ARCHIVE_INDEX / "dayone_facebook_duplicates.jsonl"
SOURCE_UID_INDEX = ARCHIVE_INDEX / "source_uid_index.jsonl"
OUT_PATH = ARCHIVE_INDEX / "dayone_facebook_duplicates_rebuild_candidates.jsonl"

SIMILARITY_THRESHOLD = 0.85  # matches the original registry's documented anchor point
DATE_WINDOW_DAYS = 1


def sha256_text(s):
    import hashlib
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


def load_dayone_candidates():
    """Every entry in the four candidate journals: (uuid, journal, date, text)."""
    entries = []
    for jf in DAYONE_JOURNALS:
        path = DAYONE_DIR / jf
        if not path.exists():
            print(f"  WARNING: missing journal file {jf}")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        raw_entries = data["entries"] if isinstance(data, dict) and "entries" in data else data
        for e in raw_entries:
            cd = e.get("creationDate")
            if not cd:
                continue
            try:
                dt = datetime.fromisoformat(cd.replace("Z", "+00:00"))
            except ValueError:
                continue
            entries.append({
                "uuid": e.get("uuid"), "journal": jf.rsplit(".json", 1)[0],
                "date": dt.date(), "text": e.get("text", "") or "",
            })
    return entries


def load_facebook_posts():
    """Every Facebook post from the already-fixed extraction file: (uid, date, text, raw content_hash)."""
    posts = []
    for line in FACEBOOK_TEXT_EXTRACTED.open(encoding="utf-8"):
        r = json.loads(line)
        posts.append(r)
    # need date + raw content_hash per post -- join against source_uid_index
    uid_to_meta = {}
    for line in SOURCE_UID_INDEX.open(encoding="utf-8"):
        r = json.loads(line)
        if r["corpus"] == "facebook":
            uid_to_meta[r["uid"]] = {"date": r.get("date"), "content_hash": r.get("content_hash")}
    out = []
    for p in posts:
        meta = uid_to_meta.get(p["uid"])
        if not meta or not meta["date"]:
            continue
        out.append({
            "uid": p["uid"], "date": datetime.fromisoformat(meta["date"]).date(),
            "text": p["text"], "raw_content_hash": meta["content_hash"],
            "timestamp_placeholder": None,
        })
    return out


def load_existing_registry_keys():
    keys = set()
    if not EXISTING_REGISTRY.exists():
        return keys
    for line in EXISTING_REGISTRY.open(encoding="utf-8"):
        r = json.loads(line)
        keys.add((r["dayone_uuid"], r["facebook_content_hash"]))
    return keys


def load_card_paths_by_source_uid():
    """uid -> live card path, for both dayone entries and facebook posts, via
    Source Files citations across the whole catalog (cheap, one pass)."""
    source_uid_re = re.compile(r"source-uid:([0-9a-fA-F-]{36})")
    uid_index = {}
    for line in (ARCHIVE_INDEX / "source_uid_index.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        uid_index[r["uid"]] = r

    # dayone/facebook raw items don't carry their card path directly; scan cards once.
    card_by_source_uid = {}
    for p in [_p for _p in CATALOG.rglob("*.md") if _p.relative_to(CATALOG).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]:
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in source_uid_re.finditer(text):
            card_by_source_uid.setdefault(m.group(1), str(p.relative_to(CATALOG)))
    return card_by_source_uid


def main():
    print("Loading Day One candidate entries (4 journals)...")
    dayone_entries = load_dayone_candidates()
    print(f"  {len(dayone_entries)} entries")

    print("Loading Facebook posts (already mojibake-fixed text)...")
    fb_posts = load_facebook_posts()
    print(f"  {len(fb_posts)} posts with a resolved date")

    print("Loading existing registry for diff...")
    existing_keys = load_existing_registry_keys()
    print(f"  {len(existing_keys)} existing (dayone_uuid, facebook_content_hash) pairs")

    fb_by_date = {}
    for p in fb_posts:
        fb_by_date.setdefault(p["date"], []).append(p)

    print(f"\nMatching within +/-{DATE_WINDOW_DAYS} day window, similarity >= {SIMILARITY_THRESHOLD}...")
    candidates = []
    for i, d in enumerate(dayone_entries):
        if i % 500 == 0:
            print(f"  {i}/{len(dayone_entries)}...")
        window_posts = []
        for delta in range(-DATE_WINDOW_DAYS, DATE_WINDOW_DAYS + 1):
            window_posts.extend(fb_by_date.get(d["date"] + timedelta(days=delta), []))
        for p in window_posts:
            if not d["text"] or not p["text"]:
                continue
            ratio = SequenceMatcher(None, d["text"], p["text"]).ratio()
            if ratio >= SIMILARITY_THRESHOLD:
                candidates.append({
                    "dayone_uuid": d["uuid"], "dayone_journal": d["journal"], "dayone_date": str(d["date"]),
                    "facebook_uid": p["uid"], "facebook_date": str(p["date"]),
                    "facebook_content_hash": p["raw_content_hash"], "similarity_ratio": round(ratio, 4),
                    "date_offset_days": (p["date"] - d["date"]).days,
                })

    print(f"\nFound {len(candidates)} candidate pairs at similarity >= {SIMILARITY_THRESHOLD}")

    already_known = [c for c in candidates if (c["dayone_uuid"], c["facebook_content_hash"]) in existing_keys]
    new_pairs = [c for c in candidates if (c["dayone_uuid"], c["facebook_content_hash"]) not in existing_keys]
    new_same_day = [c for c in new_pairs if c["date_offset_days"] == 0]
    new_off_by_one = [c for c in new_pairs if c["date_offset_days"] != 0]

    print(f"  already known (sanity check, should reproduce most of the existing 2,689): {len(already_known)}")
    print(f"  NEW pairs, same day (encoding-fix-only finds): {len(new_same_day)}")
    print(f"  NEW pairs, +/-1 day (date-window-only or combined finds): {len(new_off_by_one)}")

    print("\nChecking which new pairs already have a LIVE CARD on both sides...")
    card_by_source_uid = load_card_paths_by_source_uid()
    # facebook posts are hash-anchored; source_uid_index uid IS the source-uid used in cards for facebook.
    # dayone entries: source_uid_index uid (uuid5 of the dayone uuid) is what cards cite.
    dayone_uuid_to_source_uid = {}
    for line in (ARCHIVE_INDEX / "source_uid_index.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r["corpus"] == "dayone" and r["native_ids"]:
            dayone_uuid_to_source_uid[r["native_ids"][0]] = r["uid"]

    both_carded = []
    for c in new_pairs:
        do_source_uid = dayone_uuid_to_source_uid.get(c["dayone_uuid"])
        do_card = card_by_source_uid.get(do_source_uid) if do_source_uid else None
        fb_card = card_by_source_uid.get(c["facebook_uid"])
        c["dayone_card_path"] = do_card
        c["facebook_card_path"] = fb_card
        if do_card and fb_card:
            both_carded.append(c)

    print(f"  {len(both_carded)} new pairs where BOTH sides already have a live card "
          f"(these are live duplicate cards needing content-verification + pointer-stub treatment)")
    for c in both_carded:
        print(f"    sim={c['similarity_ratio']} offset={c['date_offset_days']}d: "
              f"{c['dayone_card_path']}  <->  {c['facebook_card_path']}")

    OUT_PATH.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in new_pairs) + ("\n" if new_pairs else ""),
        encoding="utf-8",
    )
    print(f"\n[dry-run] Wrote {len(new_pairs)} new candidate pairs to {OUT_PATH} (diagnostic only, "
          f"live registry untouched)")


if __name__ == "__main__":
    main()

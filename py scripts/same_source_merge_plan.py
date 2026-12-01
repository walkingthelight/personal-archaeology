#!/usr/bin/env python3
"""Dry-run plan for merging the nine Essays/Essays same-source card pairs (Addendum 6, Steps 0-8).

For each pair (the nine shared source-uids named in the addendum): verify both cards are live and share the
source-uid; choose the survivor by the later `Card Created Date` (a tie or an unexpected survivor stops that pair);
snapshot both cards and their index rows into `same_source_merge_2026-10/` (the merge log, Step 1); build the
survivor's merged `## Source Files`, recomputed `Source Word Count(s):` and `Card Modified Date:` (Steps 2, 4);
report every LiveJournal author comment in the thread that neither card cites (Step 3); carry the older card's
connection notes (D1) and find the other cards whose notes name the older title (Step 5); list every place still
referencing the older card (Step 6); check the archive count; and screen each pair's Detailed Descriptions for
disjoint quoted passages. Changes nothing outside the new merge-log folder and the plan files.

Output (Archive Index/): same_source_merge_plan_2026-10.md (+ _partN if over 240 KB) and .json, and the folder
same_source_merge_2026-10/. Refuses to overwrite unless --force. The apply is `same_source_merge_apply.py`
(dry run by default; not run without Desktop's go).

Usage:
    ./same_source_merge_plan.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 6)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import datetime
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).parent))
from pa import cardtext  # noqa: E402
from pa import paths  # noqa: E402
from pa import same_source_merge as ssm  # noqa: E402
from source_word_count_backfill import compute_card_value  # noqa: E402
from source_word_count_resolve import WordCountResolver  # noqa: E402

AI = paths.ARCHIVE_INDEX
CAT = paths.CATALOG
PAIRS_FILE = AI / "resonance_new75_same_source_pairs_2026-10-05.jsonl"
LOG_DIR = AI / "same_source_merge_2026-10"
PLAN_MD = AI / "same_source_merge_plan_2026-10.md"
PLAN_JSON = AI / "same_source_merge_plan_2026-10.json"
LJ_COMMENTS = paths.ARCHIVE / "Raw Source Data" / "LiveJournal" / "export" / "comments-json" / "all.json"
LJ_POSTS = paths.ARCHIVE / "Raw Source Data" / "LiveJournal" / "export" / "posts-json"
CHUNK_BYTES = 240_000
EXPECTED_SURVIVOR_CREATED = "2026-10-03"
EXPECTED_BEFORE, EXPECTED_AFTER = 11203, 11194
NINE = [  # addendum section 1
    "0629d297-2baa-5a00-8c97-8d23e95cfc2e", "1f4af66b-8af4-5467-9abb-ab26b5020ac1",
    "449751c4-c15e-58fc-aae9-3379c9d035f2", "4e26f695-0e38-5f8d-863a-86f694d87251",
    "6b9e1188-bdd5-5245-bbe7-3e102cacf77a", "a9287e5d-4e29-513e-8c24-08fa833e4f59",
    "d087a787-7b96-5431-947d-abc0ff533e6e", "d1d1b6dc-a3d2-5872-b527-5db7dc563d93",
    "e70baa5e-2ff4-5598-94ad-830c0abe53f3"]
QUOTE_RE = re.compile(r"[\"“]([^\"“”]{15,})[\"”]")


def read(path):
    return (CAT / path).read_text(encoding="utf-8")


def norm(s):
    return re.sub(r"\W+", " ", s.lower()).strip()


def card_summary(path, uid_by_path):
    t = read(path)
    p = cardtext.parse_card(t)
    return {"path": path, "title": p["title"], "card_uid": cardtext.header_field(t, "Card UID"),
            "created": cardtext.header_field(t, "Card Created Date"), "modified": cardtext.header_field(t, "Card Modified Date"),
            "idea_date": cardtext.header_field(t, "Idea Date"), "swc": cardtext.header_field(t, "Source Word Count(s)"),
            "live": path in uid_by_path, "sha256": ssm.sha256_text(t)}


def set_header(text, name, value):
    new, n = re.subn(rf"^({re.escape(name)}:)[ \t]*.*$", rf"\g<1> {value}", text, count=1, flags=re.M)
    if n != 1:
        raise ssm.MergeStop(f"header {name} not found")
    return new


def source_dates(lines, comments_by_item):
    """Earliest source date among LiveJournal lines (post date from posts-json, comment dates from the export)."""
    dates = []
    for l in lines:
        post = re.search(r"post `(\d+)`", l)
        if not post or "LiveJournal" not in l:
            continue
        pj = LJ_POSTS / f"{post.group(1)}.json"
        if pj.exists():
            d = json.loads(pj.read_text(encoding="utf-8")).get("post", {}).get("date")
            if d:
                dates.append(d[:10])
        for cid in ssm.cited_comment_ids([l]).get(post.group(1), set()):
            for c in comments_by_item.get(int(post.group(1)) >> 8, []):
                if str(c["id"]) == cid and c.get("date"):
                    dates.append(c["date"][:10])
    return min(dates) if dates else None


COVERING = {  # Addendum 12, Part A: one Essays/Essays pair tied by the same LiveJournal post, not by a shared source-uid
    "older": "Essays/Media & Pop Culture Criticism/Covering (On Why Cover Songs Are a Creative Act).md",
    "older_uid": "1ddc6c79-b70d-4127-af7c-80b2573de473",
    "survivor": "Essays/Media & Pop Culture Criticism/On Cover Songs as Creative Acts, Not Creative Bankruptcy.md",
    "survivor_uid": "beb2d4ca-8fe6-4752-b8ac-3cb907f3eb6a",
    "key": "lj-post-910106 + writings 0b9c0c77-b50a-5e10-9cac-dfd18ecec3a6", "similarity": 0.9044}


def main():
    global LOG_DIR, PLAN_MD, PLAN_JSON, EXPECTED_BEFORE, EXPECTED_AFTER
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--covering", action="store_true", help="Addendum 12 Part A: the single Covering pair (log in a covering_ subfolder, plan covering_merge_plan_2026-10.*)")
    args = ap.parse_args()
    if args.covering:
        LOG_DIR = AI / "same_source_merge_2026-10" / "covering_2026-10"
        PLAN_MD, PLAN_JSON = AI / "covering_merge_plan_2026-10.md", AI / "covering_merge_plan_2026-10.json"
        EXPECTED_BEFORE, EXPECTED_AFTER = 11194, 11193
    if not args.force and (PLAN_MD.exists() or PLAN_JSON.exists() or LOG_DIR.exists()):
        print("plan or merge log exists; use --force")
        return 1
    merge_date = datetime.date.today().isoformat()

    uid_by_path = {}
    for line in paths.CARD_UID_INDEX.open(encoding="utf-8"):
        r = json.loads(line)
        uid_by_path[r["path"]] = r["uid"]
    tags = json.loads((AI / "tags_index_reconciled.json").read_text(encoding="utf-8"))
    comments = json.loads(LJ_COMMENTS.read_text(encoding="utf-8"))
    by_item = {}
    for c in comments:
        by_item.setdefault(c["jitemid"], []).append(c)
    if args.covering:
        ess = [{"a": {"path": COVERING["survivor"]}, "b": {"path": COVERING["older"]}, "shared_source_uids": [COVERING["key"]],
                "similarity": COVERING["similarity"]}]
    else:
        rows = [json.loads(l) for l in PAIRS_FILE.open(encoding="utf-8")]
        ess = [r for r in rows if r.get("kind") == "same-source" and r["a"]["path"].startswith("Essays/") and r["b"]["path"].startswith("Essays/")]
        if sorted(u for r in ess for u in r["shared_source_uids"]) != sorted(NINE):
            print("STOP: the Essays/Essays same-source pairs in the pairs file are not the nine named in the addendum")
            return 1

    resolver = WordCountResolver()
    resolver.build()
    pair_plans, stops, all_titles = [], [], {}
    # --- Step 0 and survivor choice
    for r in sorted(ess, key=lambda r: r["shared_source_uids"][0]):
        uid = r["shared_source_uids"][0]
        a, b = (card_summary(r[k]["path"], uid_by_path) for k in "ab")
        plan = {"source_uid": uid, "similarity": r["similarity"], "cards": [a, b], "flags": [], "status": "ready"}
        try:
            for c in (a, b):
                if not c["live"]:
                    raise ssm.MergeStop(f"not live: {c['path']}")
                if not args.covering and uid not in cardtext.source_uids(read(c["path"])):
                    raise ssm.MergeStop(f"does not carry shared source-uid: {c['path']}")
            survivor, older = ssm.choose_survivor(a, b)
            if args.covering and (survivor["path"], survivor["card_uid"], older["path"], older["card_uid"]) != (
                    COVERING["survivor"], COVERING["survivor_uid"], COVERING["older"], COVERING["older_uid"]):
                raise ssm.MergeStop("survivor or older card is not the pair named in Addendum 12")
            if survivor["created"] != EXPECTED_SURVIVOR_CREATED:
                raise ssm.MergeStop(f"survivor {survivor['path']} created {survivor['created']}, expected {EXPECTED_SURVIVOR_CREATED}")
            plan["survivor"], plan["older"] = survivor, older
        except ssm.MergeStop as e:
            plan["status"] = "stopped"
            plan["flags"].append(f"STOP (Step 0): {e}")
            stops.append((uid, str(e)))
        pair_plans.append(plan)
        for c in (a, b):
            all_titles[c["path"]] = c["title"]
    ready = [p for p in pair_plans if p["status"] == "ready"]
    title_map = {p["older"]["title"]: p["survivor"]["title"] for p in ready}
    path_map = {p["older"]["path"]: p["survivor"]["path"] for p in ready}

    # --- Step 1 merge log (snapshot; new folder only)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    emb_wanted = {c["path"] for p in ready for c in (p["survivor"], p["older"])}
    emb_rows = {}
    for line in (AI / "phaseB_embeddings.jsonl").open(encoding="utf-8"):
        m = re.match(r'\{"key": ("(?:[^"\\]|\\.)*")', line)
        key = json.loads(m.group(1)) if m else None
        if key in emb_wanted:
            d = json.loads(line)
            emb_rows[d["key"]] = {"key": d["key"], "dim": d.get("dim"), "embedding_sha256": hashlib.sha256(json.dumps(d["embedding"]).encode()).hexdigest()}
    reg_rows = {}
    for line in (AI / "resonance_links_registry.jsonl").open(encoding="utf-8"):
        d = json.loads(line)
        if d["card_path"] in emb_wanted:
            reg_rows[d["card_path"]] = d
    uid_rows = {}
    for line in paths.CARD_UID_INDEX.open(encoding="utf-8"):
        d = json.loads(line)
        if d["path"] in emb_wanted:
            uid_rows[d["path"]] = d
    for i, p in enumerate(ready, start=1):
        d = LOG_DIR / f"pair_{i:02d}"
        d.mkdir(exist_ok=True)
        for role in ("survivor", "older"):
            c = p[role]
            shutil.copy2(CAT / c["path"], d / f"{role}__{Path(c['path']).name}")
        (d / "index_rows.json").write_text(json.dumps({
            role: {"card_uid_index": uid_rows.get(p[role]["path"]), "tags_index_reconciled": tags.get(p[role]["path"]),
                   "phaseB_embeddings": emb_rows.get(p[role]["path"]), "resonance_links_registry": reg_rows.get(p[role]["path"])}
            for role in ("survivor", "older")}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        p["log_dir"] = d.name

    # --- Steps 2-4 per pair: new survivor text
    new_texts = {}
    for p in ready:
        s, o = p["survivor"], p["older"]
        s_text, o_text = read(s["path"]), read(o["path"])
        flags = p["flags"]
        try:
            merged, events = ssm.union_source_lines(cardtext.source_lines(s_text), cardtext.source_lines(o_text))
        except ssm.MergeStop as e:
            p["status"] = "stopped"
            flags.append(f"STOP (Step 2): {e}")
            stops.append((p["source_uid"], str(e)))
            continue
        p["source_events"] = events
        for ev in events:
            if ev["event"] == "line_without_source_uid":
                flags.append(f"Step 2: line without a source-uid: {ev['identifier']}")
            if ev["event"] == "same_source_deduped" and ev["note_info_added"]:
                flags.append(f"Step 2: note information carried over from the dropped line: {ev['note_info_added']}")
        new = ssm.replace_source_section(s_text, merged)
        # Step 3: uncited author comments (cited by either card; the union)
        cited = {}
        for k, v in ssm.cited_comment_ids(merged + cardtext.source_lines(o_text)).items():
            cited.setdefault(k, set()).update(v)
        p["threads"] = [ssm.thread_report(post, by_item, ids) for post, ids in cited.items()]
        for tr in p["threads"]:
            if tr["uncited_author_comments"]:
                flags.append(f"Step 3: {len(tr['uncited_author_comments'])} author comment(s) on post {tr['post']} cited by neither card")
            if tr["cited_not_in_export"]:
                flags.append(f"Step 3: cited comment ids not in the export on post {tr['post']}: {tr['cited_not_in_export']}")
        body = cardtext._sections(new).get("Source Files", "")
        wc, statuses = compute_card_value(resolver, body)
        p["source_word_count"] = {"before": s["swc"], "after": wc, "statuses": statuses}
        new = set_header(new, "Source Word Count(s)", wc)
        new = set_header(new, "Card Modified Date", merge_date)
        earliest = source_dates(merged, by_item)
        p["earliest_source_date"] = earliest
        p["idea_date_change"] = None
        if earliest and s["idea_date"] and s["idea_date"] != "unknown" and earliest < s["idea_date"]:
            # Desktop 2026-10-12 (Addendum 6 section 9.5): Idea Date = earliest source date in the union
            new = set_header(new, "Idea Date", earliest)
            p["idea_date_change"] = {"old": s["idea_date"], "new": earliest}
            flags.append(f"Step 4: Idea Date set to the earliest source date in the union: {s['idea_date']} -> {earliest}")
        p["source_files_before"] = cardtext.source_lines(s_text)
        p["source_files_after"] = merged
        p["older_source_files"] = cardtext.source_lines(o_text)
        new_texts[s["path"]] = new
        p["_o_text"] = o_text

    # --- Step 5: retarget other cards' notes; carry connection notes (D1)
    retargets, dup_targets = {}, []
    all_cards = {}
    for f in sorted([_p for _p in CAT.rglob("*.md") if _p.relative_to(CAT).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]]):
        rel = str(f.relative_to(CAT))
        all_cards[rel] = f
    titles_to_paths = {}
    for rel in all_cards:
        titles_to_paths.setdefault(Path(rel).stem, []).append(rel)
    known_titles = list(titles_to_paths)
    for rel, f in all_cards.items():
        if rel in path_map:  # an older card is removed; its own notes are handled by carry
            continue
        text = new_texts.get(rel) or f.read_text(encoding="utf-8")
        if "Connection" not in text:
            continue
        lines = text.split("\n")
        changed = False
        for n, note, idx in ssm.connection_notes(text):
            hdr = ssm.note_header_title(note) or ""
            for old_title, new_title in title_map.items():
                if old_title in hdr:
                    if new_title in hdr:
                        dup_targets.append({"card": rel, "item": n, "note": note})
                        continue
                    others = [nn for nn, note2, _ in ssm.connection_notes(text) if new_title in (ssm.note_header_title(note2) or "")]
                    if others:
                        dup_targets.append({"card": rel, "item": n, "note": note, "existing_note_item": others[0]})
                        continue
                    new_note, ch = ssm.retarget_note(note, old_title, new_title)
                    if ch:
                        prefix = re.match(r"^(\s*\d+\.\s+)", lines[idx]).group(1)
                        lines[idx] = prefix + new_note
                        note = new_note
                        changed = True
                        retargets.setdefault(rel, []).append({"item": n, "old_title": old_title, "new_title": new_title})
        if changed:
            new_texts[rel] = "\n".join(lines)
    if dup_targets:
        for p in ready:
            p["flags"].append("Step 5: another card already holds a note to the survivor; see duplicate_targets (not applied)")
    for p in ready:
        if p["status"] != "ready":
            continue
        o_text = p.pop("_o_text")
        # chain: map other older titles named in the older card's own notes to their survivors
        o_lines = o_text.split("\n")
        for n, note, idx in ssm.connection_notes(o_text):
            for ot, nt in title_map.items():
                nn, ch = ssm.retarget_note(note, ot, nt)
                if ch:
                    note = nn
                    prefix = re.match(r"^(\s*\d+\.\s+)", o_lines[idx]).group(1)
                    o_lines[idx] = prefix + nn
                    p["flags"].append(f"Step 5: chain: the older card's note names another older card ({ot}); mapped to {nt}")
        o_mapped = "\n".join(o_lines)
        s_text = new_texts[p["survivor"]["path"]]
        def low_item_ok(note, _p=p):
            hdr = ssm.note_header_title(note) or ""
            ok = False
            for t in ssm.titles_in_header(hdr, known_titles):
                for target_rel in titles_to_paths.get(t, []):
                    if target_rel in path_map:
                        continue
                    if ssm.has_inbound_link(all_cards[target_rel].read_text(encoding="utf-8"), _p["older"]["title"]):
                        ok = True
            return ok

        out, carried, skipped = ssm.carry_notes(o_mapped, s_text, p["survivor"]["title"], low_item_ok=low_item_ok)
        p["low_item_notes_carried"] = [n for n in carried if n not in {c for _no, c, _i in ssm.connection_notes(o_mapped) if _no >= 6}]
        new_texts[p["survivor"]["path"]] = out
        p["carried_notes"] = carried
        p["notes_not_carried"] = skipped
        low = [x for x in skipped if "item 1-5" in x["reason"]]
        if low:
            p["flags"].append(f"Step 5/D1: {len(low)} connection note(s) at the older card's items 1-5 not carried (their target holds no inbound link to the older card); "
                              f"kept in the merge log")
        if p["low_item_notes_carried"]:
            p["flags"].append(f"Step 5/9.1: {len(p['low_item_notes_carried'])} item 1-5 note(s) carried because the target card holds an inbound link to the older card (reciprocity)")
        inbound = sorted(rel for rel, lst in retargets.items() for x in lst if x["old_title"] == p["older"]["title"])
        p["retargeted_cards"] = inbound
        p["survivor_after_sha256"] = ssm.sha256_text(new_texts[p["survivor"]["path"]])
        post_id = next(re.search(r"post `(\d+)`", l).group(1) for l in p["source_files_after"] if "LiveJournal post `" in l)
        sources = {"post": json.loads((LJ_POSTS / f"{post_id}.json").read_text(encoding="utf-8"))["post"]["plain_text"]}
        for c in by_item.get(int(post_id) >> 8, []):
            sources[f"comment {c['id']}"] = c.get("body") or ""
        p["overlap_screen"] = ssm.screen_overlap(cardtext.parse_card(o_text)["detail"],
                                                 cardtext.parse_card(read(p["survivor"]["path"]))["detail"], sources)
        p["overlap_screen"]["survivor_cites_comment_ids"] = sorted({i for v in ssm.cited_comment_ids(p["source_files_after"]).values() for i in v}, key=int)
        p["overlap_screen"]["older_cites_comment_ids"] = sorted({i for v in ssm.cited_comment_ids(p["older_source_files"]).values() for i in v}, key=int)
        if p["overlap_screen"]["disjoint"]:
            p["flags"].append("Overlap screen: the two Detailed Descriptions quote DISJOINT passages; the merge would drop the older card's description (flag for Desktop before apply)")

    # --- retarget sha map (for apply verification)
    retarget_plan = {rel: {"before_sha256": ssm.sha256_text(all_cards[rel].read_text(encoding="utf-8")),
                           "after_sha256": ssm.sha256_text(new_texts[rel]), "changes": ch}
                     for rel, ch in retargets.items()}

    # --- Step 6: references to the older cards elsewhere
    needles = {}
    for p in ready:
        needles[p["older"]["card_uid"]] = ("uid", p["older"]["path"])
        needles[p["older"]["path"]] = ("path", p["older"]["path"])
    refs = {}
    for f in sorted(AI.rglob("*")):
        if not f.is_file() or f.suffix not in {".json", ".jsonl", ".md", ".txt"} or LOG_DIR in f.parents or f.name.startswith(("same_source_merge_plan", "covering_merge_plan")):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hit = {k: text.count(k) for k in needles if k in text}
        if hit:
            refs[f.name] = {"older_uids_or_paths": len(hit), "occurrences": sum(hit.values())}
    inv = AI / "story_idea_inventory.md"
    inv_text = inv.read_text(encoding="utf-8", errors="ignore") if inv.exists() else ""
    inventory_hits = [p["older"]["title"] for p in ready if p["older"]["title"] in inv_text]

    # --- archive count
    live_files = sum(1 for _ in [_p for _p in CAT.rglob("*.md") if _p.relative_to(CAT).parts[0] != "Journaling" and "Card Type: Summary" not in _p.read_text(encoding="utf-8", errors="ignore")[:600]])
    count = {"card_uid_index_rows": len(uid_by_path), "files_on_disk": live_files, "expected_before": EXPECTED_BEFORE,
             "expected_after": EXPECTED_AFTER, "removals": len(ready)}
    count_ok, count_msg = ssm.count_check(len(uid_by_path), len(ready), EXPECTED_AFTER, len(uid_by_path) - len(ready))
    count["check"] = count_msg if count_ok and len(uid_by_path) == live_files == EXPECTED_BEFORE else "MISMATCH: " + count_msg

    # proposed card texts, saved so the apply writes exactly what was reviewed
    proposed_dir = LOG_DIR / "proposed"
    proposed_dir.mkdir(exist_ok=True)
    proposed = {}
    for n, (rel, text) in enumerate(sorted(new_texts.items()), start=1):
        before = all_cards[rel].read_text(encoding="utf-8")
        fname = f"{n:03d}.md"
        (proposed_dir / fname).write_text(text, encoding="utf-8")
        proposed[rel] = {"file": f"proposed/{fname}", "before_sha256": ssm.sha256_text(before), "after_sha256": ssm.sha256_text(text),
                         "role": "survivor" if rel in {p["survivor"]["path"] for p in ready} else "retargeted"}
    plan = {"merge_date": merge_date, "proposed": proposed, "pairs": pair_plans, "retargets": retarget_plan, "duplicate_targets": dup_targets,
            "references_elsewhere": refs, "inventory_mentions": inventory_hits, "count": count,
            "tags_rows_to_rekey": {p["older"]["path"]: p["survivor"]["path"] for p in ready if p["older"]["path"] in tags},
            "survivor_already_tagged": [p["survivor"]["path"] for p in ready if p["survivor"]["path"] in tags],
            "stopped": stops, "log_dir": str(LOG_DIR)}
    PLAN_JSON.write_text(json.dumps(plan, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # --- markdown
    md = [("# Covering merge plan (Addendum 12, Part A, 2026-10)" if args.covering else "# Same-source essay merge plan (2026-10)") + " — DRY RUN, nothing applied", "",
          f"Merge date recorded: {merge_date}. Pairs: {len(pair_plans)} ({len(ready)} ready, {len(stops)} stopped). "
          f"Merge log (verbatim snapshots and index rows): `{LOG_DIR.name}/`. JSON twin: `{PLAN_JSON.name}`.", "",
          f"**Archive count:** {count['check']} (files on disk {live_files}).", "",
          f"**Tag rows to re-key to the survivor (D2):** {len(plan['tags_rows_to_rekey'])} of {len(ready)}; survivors already tagged: {len(plan['survivor_already_tagged'])}.",
          f"**Other cards whose notes would be retargeted:** {len(retarget_plan)}; duplicate-target cases: {len(dup_targets)}.", ""]
    for i, p in enumerate(pair_plans, start=1):
        if p["status"] != "ready":
            md += [f"## Pair {i} — STOPPED", "", *[f"- {f}" for f in p["flags"]], ""]
            continue
        s, o = p["survivor"], p["older"]
        md += [f"## Pair {i} — {s['title']}", "",
               f"- shared source-uid `{p['source_uid']}`, similarity {p['similarity']}",
               f"- **Survivor** (created {s['created']}, Card UID `{s['card_uid']}`): `{s['path']}`",
               f"- **Older, to be removed** (created {o['created']}, Card UID `{o['card_uid']}`): `{o['path']}`",
               f"- Source Word Count(s): `{p['source_word_count']['before']}` → `{p['source_word_count']['after']}`; earliest source date {p['earliest_source_date']}; survivor Idea Date {s['idea_date']}", "",
               "Source Files before (survivor):", ""]
        md += [f"    {l}" for l in p["source_files_before"]] + ["", "Older card's Source Files:", ""]
        md += [f"    {l}" for l in p["older_source_files"]] + ["", "Source Files after (union):", ""]
        md += [f"    {l}" for l in p["source_files_after"]] + [""]
        for tr in p["threads"]:
            md.append(f"- Post {tr['post']}: {tr['author_comments_in_thread']} author comments in the thread; cited {len(tr['cited'])}; "
                      f"**uncited author comments: {len(tr['uncited_author_comments'])}**; non-author comments (count only): {tr['non_author_comments']}")
            for c in tr["uncited_author_comments"]:
                md.append(f"    - `{c['id']}` ({c['date']}): {c['start']!r}")
        md += ["", f"- Carried connection notes (D1, item 6+): {len(p['carried_notes'])}"]
        md += [f"    - {n[:200]}" for n in p["carried_notes"]]
        if p["notes_not_carried"]:
            md.append(f"- Not carried: {len(p['notes_not_carried'])}")
            md += [f"    - item {x['item']} ({x['reason']}): {x['note'][:200]}" for x in p["notes_not_carried"]]
        if p.get("low_item_notes_carried"):
            md.append(f"- Carried from the older card's items 1-5 (target has an inbound link, Desktop 2026-10-12): {len(p['low_item_notes_carried'])}")
            md += [f"    - {n[:200]}" for n in p["low_item_notes_carried"]]
        if p.get("idea_date_change"):
            md.append(f"- Idea Date: {p['idea_date_change']['old']} -> {p['idea_date_change']['new']} (earliest source date in the union)")
        md.append(f"- Other cards that would be retargeted to the survivor: {len(p['retargeted_cards'])}")
        md += [f"    - {Path(x).stem}" for x in p["retargeted_cards"]]
        osr = p["overlap_screen"]
        md += [f"- Description-overlap screen: older card quotes {osr['older_quotes']} passage(s) ({osr['older_located']} located in the source: {', '.join(osr['older_sources']) or 'none'}); "
               f"survivor quotes {osr['survivor_quotes']} ({osr['survivor_located']} located: {', '.join(osr['survivor_sources']) or 'none'}); "
               f"older passages that the survivor also quotes: {osr['shared']} → **{'DISJOINT' if osr['disjoint'] else 'overlapping, or the older card quotes nothing locatable'}**; "
               f"older cites comment ids {osr['older_cites_comment_ids'] or 'none'}, survivor cites {osr['survivor_cites_comment_ids']}"]
        md += ["", "Flags:", ""] + ([f"- {f}" for f in p["flags"]] or ["- none"]) + [""]
    md += ["## Duplicate-target cases", ""] + ([f"- {d}" for d in dup_targets] or ["None."]) + ["",
           "## Places that still reference the older cards (UID or path), outside the cards", ""]
    md += [f"- `{k}`: {v['occurrences']} occurrence(s)" for k, v in sorted(refs.items())] or ["None."]
    md += ["", f"`story_idea_inventory.md` still lists these older titles: {len(inventory_hits)} (not edited; Desktop's inventory rebuild is pending)."]
    text = "\n".join(md) + "\n"
    parts = [text[i:i + CHUNK_BYTES] for i in range(0, len(text), CHUNK_BYTES)] if len(text.encode()) > CHUNK_BYTES else [text]
    names = [PLAN_MD.name] + [f"{PLAN_MD.stem}_part{i}.md" for i in range(2, len(parts) + 1)]
    for n, t in zip(names, parts):
        (AI / n).write_text(t, encoding="utf-8")
    print(f"pairs: {len(pair_plans)} ready {len(ready)} stopped {len(stops)}; retargeted cards {len(retarget_plan)}; "
          f"carried notes {sum(len(p.get('carried_notes', [])) for p in ready)}; disjoint {sum(p.get('overlap_screen', {}).get('disjoint', False) for p in ready)}")
    print("count:", count["check"])
    for n in names + [PLAN_JSON.name]:
        print(f"{n}: {(AI / n).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

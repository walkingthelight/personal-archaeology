#!/usr/bin/env python3
"""LiveJournal authorship audit (Resonance close-out brief, Step 1b widened), THREAD-AWARE version. LOCAL ONLY: no API call; no card, export or index is changed.

Handle set H = {`paladincub*` (any case, any suffix), `cubtop`} (Carlos, 2026-10-12). The structured export has no poster field on posts, so a post's author is the owner of
the journal the export came from (inferred; the evidence is recorded). A comment's author is recovered by joining `comments-xml` (`posterid`) with `comments-markdown`
(username) on the comment id; a posterid never seen with a username stays unresolved (so it can be neither confirmed nor ruled out as `cubtop`).

Outputs (Archive Index/): lj_source_labels.jsonl (one row per LiveJournal source unit keyed by source-uid, plus the raw files keyed by path; patchable line by line),
lj_authorship_audit_2026-10.md, handle_correction_post_author_2026-10.md (+ JSON twin parts), lj_non_carlos_exclusion_plan_2026-10.md. Files over 240 KB are split into parts.
Refuses to overwrite unless --force.

Usage:
    python3 lj_authorship_audit.py [--force]

Project: Personal Archaeology — resonance close-out
Status: active (read only)
Needs: stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call); pdftotext (poppler) for the PDF books
"""
import argparse
import collections
import glob
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, lj_audit as la, paths  # noqa: E402
from pa.passes import handle_correction as hc  # noqa: E402

AI = paths.ARCHIVE_INDEX
LJ = paths.ARCHIVE / "Raw Source Data" / "LiveJournal"
EXP, RAW = LJ / "export", LJ / "raw"
CHUNK = 240_000
CUBTOP_RE = re.compile(r"\bcubtop\b", re.I)
NARRATOR_RE = re.compile(r"\b(?:the )?narrator\b|\bthe (?:original )?poster\b", re.I)
SIDECAR = AI / "lj_source_labels.jsonl"


def write_parts(stem, ext, blocks, header=""):
    names, cur, size, n = [], [header], len(header.encode()), 1
    for b in blocks + [None]:
        if b is None or (size + len(b.encode()) > CHUNK and len(cur) > 1):
            name = f"{stem}.{ext}" if (b is None and not names) else f"{stem}_part{n:02d}.{ext}"
            (AI / name).write_text("".join(cur), encoding="utf-8")
            names.append(name)
            cur, size, n = [header], len(header.encode()), n + 1
        if b:
            cur.append(b)
            size += len(b.encode())
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if SIDECAR.exists() and not args.force:
        print("lj_source_labels.jsonl exists; use --force")
        return 1

    # ---- load the export
    posts = {}
    for f in glob.glob(str(EXP / "posts-json" / "*.json")):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if isinstance(d, dict) and "post" in d:  # posts-json/all.json is a list of every post, not one post
            posts[str(d["id"])] = d["post"]
    md = {}
    for f in glob.glob(str(EXP / "comments-markdown" / "*.md")):
        md.update(la.parse_md_authors(Path(f).read_text(encoding="utf-8", errors="ignore")))
    xml = {}
    for f in glob.glob(str(EXP / "comments-xml" / "*.xml")):
        for c in la.parse_xml_comments(Path(f).read_text(encoding="utf-8", errors="ignore")):
            xml[c["id"]] = c
    cjson = {c["id"]: c for c in json.loads((EXP / "comments-json" / "all.json").read_text(encoding="utf-8"))}
    comments = [dict(c, parentid=c["parentid"]) for c in xml.values()]
    pid_names, conflicts = la.posterid_names(comments, md)
    author_of, how_of, conf_of = {}, {}, {}
    for c in comments:
        author_of[c["id"]], how_of[c["id"]], conf_of[c["id"]] = la.resolve_author(c, md, pid_names)
    by_jit = collections.defaultdict(list)
    for c in comments:
        by_jit[c["jitemid"]].append(c)
    bodies = {c["id"]: c.get("body", "") for c in comments}
    posterid_of_h = sorted(p for p, n in pid_names.items() if la.is_h(n))

    # ---- journal owner evidence and handle counts
    owner_files = [str(p.relative_to(LJ)) for p in list(RAW.glob("**/*")) if "paladincub21" in p.name.lower()]
    cub_posts = [pid for pid, p in posts.items() if CUBTOP_RE.search(p.get("plain_text") or "")]
    cub_comments = [cid for cid, c in cjson.items() if CUBTOP_RE.search(c.get("body") or "")]
    cub_commenters = [c for c, a in author_of.items() if a.lower() == "cubtop"]
    raw_txt = {f.name: len(CUBTOP_RE.findall(f.read_text(encoding="utf-8", errors="ignore"))) for f in RAW.glob("*.txt")}
    unresolved = [c for c in comments if author_of[c["id"]].startswith("(unresolved")]
    unresolved_pids = sorted({c["posterid"] for c in unresolved})
    anonymous = [c for c in comments if author_of[c["id"]].lower() in ("(anonymous)", "anonym")]

    # ---- source units
    units = [json.loads(l) for l in (AI / "source_uid_index.jsonl").open(encoding="utf-8") if l.strip()]
    lj_units = [u for u in units if u["corpus"] == "livejournal"]
    post_uid = {u["native_ids"][0]: u["uid"] for u in lj_units if u["item_type"] == "post"}
    jit_to_postuid = {str(la.post_id_to_jitemid(pid)): uid for pid, uid in post_uid.items()}
    labels, repost = [], []
    for u in lj_units:
        if u["item_type"] == "post":
            pid = u["native_ids"][0]
            p = posts.get(pid, {})
            rp = bool(la.REPOST_RE.search(p.get("plain_text") or ""))
            if rp:
                repost.append(pid)
            labels.append({"uid": u["uid"], "kind": "post", "native_id": pid, "author_handle": "paladincub21", "author_is_carlos": True, "journal": "paladincub21",
                           "evidence": f"{u['locators'][0]}: no poster field in posts-json/posts-xml; one personal-journal export whose owner is paladincub21 (raw LJ Archive file names)",
                           "confidence": "medium (inferred from export provenance)", "possible_repost_text": rp, "excluded": False})
        else:
            jit, cid = u["native_ids"][0].split(":")
            c = xml.get(cid)
            if c is None:
                labels.append({"uid": u["uid"], "kind": "comment", "native_id": u["native_ids"][0], "author_handle": None, "author_is_carlos": "unknown", "journal": "paladincub21",
                               "evidence": "comment id not found in comments-xml", "confidence": "low", "excluded": False})
                continue
            a = author_of[cid]
            is_h = True if la.is_h(a) else ("unknown" if a.startswith("(unresolved") else False)
            par = c["parentid"]
            labels.append({"uid": u["uid"], "kind": "comment", "native_id": u["native_ids"][0], "author_handle": a, "author_is_carlos": is_h, "journal": "paladincub21",
                           "posterid": c["posterid"], "parent_post_source_uid": jit_to_postuid.get(jit), "parent_post_author_is_carlos": True,
                           "parent_comment_id": par, "parent_comment_author": author_of.get(par) if par else None,
                           "evidence": f"comments-xml id {cid} posterid {c['posterid']}; {how_of[cid]}", "confidence": conf_of[cid], "excluded": False})
    # raw material (not in the structured export)
    raw_rows = []
    for f in sorted(p for p in RAW.rglob("*") if p.is_file() and p.name != ".DS_Store"):
        rel = str(f.relative_to(LJ))
        info = {"path": rel, "kind": "other", "size": f.stat().st_size, "author_is_carlos": "unknown", "journal": "unknown", "excluded": False}
        if f.suffix == ".pdf":
            try:
                t = subprocess.run(["pdftotext", "-l", "3", str(f), "-"], capture_output=True, text=True, timeout=120).stdout
            except Exception:  # noqa: BLE001
                t = ""
            info["evidence"] = "PDF book; first pages read with pdftotext: " + re.sub(r"\s+", " ", t)[:160]
            if "paladincub21" in t.lower():
                info["journal"], info["author_is_carlos"] = "paladincub21", "likely (a printed book of the paladincub21 journal; not parsed into units)"
        elif f.suffix == ".txt":
            info["evidence"] = "text journal: " + re.sub(r"\s+", " ", f.read_text(encoding="utf-8", errors="ignore")[:160])
        else:
            info["evidence"] = "LJ Archive tool file or folder; named for the journal paladincub21"
            info["journal"] = "paladincub21" if "paladincub21" in rel.lower() else "unknown"
        info["confidence"] = "low"
        raw_rows.append(info)
    SIDECAR.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in labels + raw_rows) + "\n", encoding="utf-8")

    # ---- cards
    uid_rows = [json.loads(l) for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()]
    spec = importlib.util.spec_from_file_location("sp", Path(__file__).parent / "same_post_duplicate_check.py")
    cards, all_lj_cards = [], 0
    for r in uid_rows:
        text = (paths.CATALOG / r["path"]).read_text(encoding="utf-8", errors="replace")
        parsed = cardtext.parse_card(text)
        lines = cardtext.source_lines(text)
        has_lj_line = any(re.search(r"LiveJournal|livejournal", l) for l in lines)
        body = "\n".join([parsed["summary"] or "", parsed["detail"] or ""] + [l for _n, l in parsed["open_questions"]])
        names_h = bool(hc.HANDLE_RE.search(body))
        names_cub = bool(CUBTOP_RE.search(body))
        if not (has_lj_line or names_h or names_cub):
            continue
        all_lj_cards += 1
        cit = la.card_lj_citations(lines)
        views = [la.thread_view(p, [c for pp, c in cit["comments"] if pp == p], by_jit, author_of) for p in cit["posts"] if p in posts]
        unresolved_posts = [p for p in cit["posts"] if p not in posts]
        if not has_lj_line:
            cls, why = "C", "no LiveJournal source line (provenance other than LiveJournal)"
        elif not cit["posts"]:
            cls, why = "C", "LiveJournal source line without a resolvable post id"
        elif unresolved_posts:
            cls, why = "C", f"post id(s) not in the export: {unresolved_posts}"
        else:
            cls, why = "A", "every cited post is in the paladincub21 journal export (author inferred; the export has no poster field)"
        group, greason = la.thread_group(names_h or names_cub, views, bool(cit["posts"]))
        sub, n_non_h = la.thread_subgroup(views) if group == "G1" else (group, 0)
        qc = {"verdict": "untested", "items": []}
        for p_ in [p for p in cit["posts"] if p in posts]:
            thread = [(c["id"], author_of[c["id"]], bodies[c["id"]]) for c in by_jit.get(str(la.post_id_to_jitemid(p_)), [])]
            q = la.quote_check(body, hc.HANDLE_RE if names_h else CUBTOP_RE, thread, posts[p_].get("plain_text") or "")
            qc["items"] += q["items"]
            if q["verdict"] == "misattribution_suspect" or (q["verdict"] == "consistent" and qc["verdict"] == "untested"):
                qc["verdict"] = q["verdict"] if qc["verdict"] != "misattribution_suspect" else qc["verdict"]
        other_names_in_text = sorted({n for v in views for n in v["other_commenters"] if len(n) > 3 and re.search(rf"\b{re.escape(n)}\b", body, re.I)})
        other_cited = [c for v in views for c in v["cited"] if c["found"] and c["author_is_h"] is False]
        cards.append({"path": r["path"], "title": parsed["title"], "card_uid": r["uid"], "class": cls, "class_reason": why, "names_paladincub": names_h, "names_cubtop": names_cub,
                      "posts": cit["posts"], "cited_comments": [f"{p}:{c}" for p, c in cit["comments"]],
                      "threads": [{"post": p, **{k: v[k] for k in ("h_comments", "h_replies", "other_commenters", "non_h_comments", "cited", "thread_size")}} for p, v in zip([p for p in cit["posts"] if p in posts], views)],
                      "quote_check": qc["verdict"], "quote_check_items": qc["items"][:6], "group": group, "subgroup": sub, "non_handle_comments_in_thread": n_non_h, "group_reason": greason, "narrator_mentions": len(NARRATOR_RE.findall(body)),
                      "other_commenters_named_in_text": other_names_in_text, "cites_other_peoples_comments": [c["id"] for c in other_cited]})
    handle_cards = [c for c in cards if c["names_paladincub"] or c["names_cubtop"]]
    cnt_cls = collections.Counter(c["class"] for c in cards)
    cnt_grp = collections.Counter(c["group"] for c in handle_cards)
    cnt_sub = collections.Counter(c["subgroup"] for c in handle_cards)
    cub_cards = [c for c in cards if c["names_cubtop"]]
    cnt_qc = collections.Counter(c["quote_check"] for c in handle_cards)
    suspects = [c for c in handle_cards if c["quote_check"] == "misattribution_suspect"]

    # ---- reports
    h_comments_total = sum(1 for c in comments if la.is_h(author_of[c["id"]]))
    A = ["# LiveJournal authorship audit (Resonance close-out brief, Step 1b widened)", "",
         "**Local read-only audit: no API call; nothing removed, no card or export changed.** Handle set **H = {`paladincub*`, `cubtop`}** (Carlos, 2026-10-12).", "",
         "## 1. Handle set and the journal owner", "",
         f"- **Journal owner username:** the export files record **no owner field** (checked: `posts-json` keys {sorted(next(iter(posts.values())).keys())}, the `posts-xml` entry tags, `comments-xml` attributes, `diagnose_output.txt`). "
         f"The owner is inferred from the raw LJ Archive file names: {owner_files}. That name, `paladincub21`, is in H. No owner username outside H was found, but it is an inference from file names, not a stored field.",
         f"- **`paladincub21`:** posterid **{', '.join(posterid_of_h)}** (the only posterid ever seen with that name; no conflicts: {len(conflicts)}). As a commenter: **{h_comments_total}** of {len(comments)} comments in the export. "
         "As a poster: all 6,061 posts are in his journal's export (inferred, see 2).",
         f"- **`cubtop`:** appears as a **commenter username 0 times** ({len(cub_commenters)}). It appears as text in **{len(cub_posts)}** posts (e.g. an `lj user=` link to his other journal) and {len(cub_comments)} comments; "
         f"raw text journals: {raw_txt}. Because {len(unresolved_pids)} posterids ({len(unresolved)} comments) are never seen with a username, `cubtop` **cannot be ruled in or out** as the author of some of those comments.",
         f"- **Live cards naming `cubtop`** in Summary, Detailed Description or Open Questions: **{len(cub_cards)}** (Step 1 searched only for `paladincub`; these have not been through the handle correction).", "",
         "## 2. Posts", "",
         f"- 6,061 post units, **all attributed to the journal owner `paladincub21` (inferred; confidence medium)**: the export has no poster field and is one personal-journal export, so the export cannot show a post by someone else. "
         "**Posts by anyone outside H: none can be shown from the export; none were found.** The inference rests on provenance, not on a per-post field.",
         f"- A weak text screen for reposted or forwarded material (phrases such as 'originally posted', 'x-posted', 'forwarded', 'chain letter') matches **{len(repost)}** posts; these are in the exclusion plan as items for Carlos to look at, not as exclusions.", "",
         "## 3. Comments (20,649 units)", "",
         f"- By **`paladincub21` (Carlos) on his own posts: {h_comments_total}**. Comments by Carlos on someone else's post: **0 in the export** (the export holds only comments on this journal's posts; comments Carlos left in other journals are not in it).",
         f"- By **other named people on Carlos's posts: {sum(1 for c in comments if not la.is_h(author_of[c['id']]) and not author_of[c['id']].startswith('(') and author_of[c['id']].lower() != 'anonym')}** "
         f"(from {len({a for a in author_of.values() if not la.is_h(a) and not a.startswith('(')}) } distinct usernames).",
         f"- **Anonymous:** {len(anonymous)} (no posterid, or the `anonym` placeholder). **Unresolved:** {len(unresolved)} comments from {len(unresolved_pids)} posterids never seen with a username (not `paladincub21`'s posterid; authorship otherwise unknown).",
         "- Top commenters: " + ", ".join(f"{n} ({k})" for n, k in collections.Counter(a for a in author_of.values() if not a.startswith('(')).most_common(8)) + ".", "",
         "## 4. Raw LiveJournal material outside the structured export", "", "| File | Size | What | Whose |", "|---|---|---|---|"]
    A += [f"| `{r['path']}` | {r['size']:,} | {r['evidence'][:110]} | {r['journal']} |" for r in raw_rows]
    A += ["", "None of these files carries a source-uid in `source_uid_index.jsonl` (the index covers the export only), and no card cites them; they are inventoried with `kind: other` and low confidence in the sidecar.", "",
          "## 5. Cards", "",
          f"- Live cards with a LiveJournal source line or naming a handle: **{all_lj_cards}**. Class **A** (every cited post in the export): **{cnt_cls['A']}**; **B** (a post by someone outside H): **{cnt_cls['B']}**; **C** (cannot tell): **{cnt_cls['C']}**.",
          f"- Cards that name the handle (`paladincub*` or `cubtop`): {len(handle_cards)}. Thread-aware groups: **G1 {cnt_grp['G1']}** (the handle commented in the cited post's thread, so the 'handle is Carlos' premise holds for that commenter), "
          f"of which **G1a {cnt_sub['G1a']}** (the handle wrote every comment in the thread) and **G1b {cnt_sub['G1b']}** (the thread also holds other people's comments, so the card may have attributed one of them to the handle: the correction needs the labeled thread), "
          f"**G2 {cnt_grp['G2']}** (the card names the handle but H wrote no comment in the cited thread, or a cited 'author comment' is by someone else: the source does not support the mention), **G3 {cnt_grp['G3']}** (unresolved).",
          f"- **Quote check (the decisive test):** for every sentence that names the handle, the quoted text was searched in the cited post's thread. "
          f"**misattribution_suspect {cnt_qc['misattribution_suspect']}** (a quoted span appears only in comments by other people, not in the post or any comment by the handle, yet the card ties it to the handle), "
          f"**consistent {cnt_qc['consistent']}** (the located quotes are in the post or in comments by the handle), **untested {cnt_qc['untested']}** (no quoted text in a handle sentence could be located). "
          "Every suspect card is listed in full in `handle_correction_post_author_2026-10.md`.",
          f"- Cards that cite comments by other people: {sum(1 for c in cards if c['cites_other_peoples_comments'])}; cards naming another commenter of the thread in their text: {sum(1 for c in cards if c['other_commenters_named_in_text'])}.", "",
          "## 6. Limits", "", "- Post authorship is inferred, not read from a field. - A comment's author is exact where the markdown names it (high), inferred through its posterid elsewhere (medium), unknown otherwise (low). "
          "- Nothing here proves a post was written (as opposed to posted) by Carlos; the repost screen is a text heuristic. - The raw PDFs and the `.lja` archive were inventoried, not parsed into units."]
    a_names = write_parts("lj_authorship_audit_2026-10", "md", ["\n".join(A) + "\n"])

    def cblock(c):
        th = "; ".join(f"post {t['post']}: H commented {len(t['h_comments'])}x (replying to {', '.join(sorted({str(x['reply_to']) for x in t['h_replies']})) or 'nobody'}), {t['thread_size']} comments, cited " + (", ".join(f"{x['id']} by {x['author']} (reply to {x['parent_author']})" for x in t["cited"]) or "none") for t in c["threads"])
        qi = "".join(f"\n  - quote check: \"{i['span'][:90]}\" in a handle sentence is found in: {', '.join(i['found_in'][:3])}" for i in c["quote_check_items"][:3]) if c["quote_check"] == "misattribution_suspect" else ""
        return (f"- **{c['title']}** | `{c['card_uid'][:8]}` | quote check {c['quote_check']} | class {c['class']} | group {c['subgroup']} ({c['group_reason']}; {c['non_handle_comments_in_thread']} other-people comment(s) in the thread) | narrator mentions {c['narrator_mentions']}"
                + (f" | names other commenters: {', '.join(c['other_commenters_named_in_text'])}" if c["other_commenters_named_in_text"] else "") + f"\n  - {th or 'no thread'}{qi}\n")

    order = sorted(handle_cards, key=lambda c: (c["quote_check"] != "misattribution_suspect", c["quote_check"], c["class"], c["title"] or ""))
    head = (f"# Handle-naming cards by post author and thread (Step 1b, thread-aware)\n\nHandle-naming cards {len(handle_cards)}: class A {sum(1 for c in handle_cards if c['class'] == 'A')}, B {sum(1 for c in handle_cards if c['class'] == 'B')}, "
            f"C {sum(1 for c in handle_cards if c['class'] == 'C')}; groups G1a {cnt_sub['G1a']}, G1b {cnt_sub['G1b']}, G2 {cnt_grp['G2']}, G3 {cnt_grp['G3']}. Every card is listed (all B and C in full; none exist in B).\n\n")
    p_names = write_parts("handle_correction_post_author_2026-10", "md", [cblock(c) for c in order], head)
    j_names, cur, n_ = [], {}, 1
    for c in sorted(cards, key=lambda c: c["card_uid"]):
        trial = json.dumps({**cur, c["card_uid"]: c}, ensure_ascii=False, indent=1)
        if cur and len(trial.encode()) > CHUNK:
            nm = f"handle_correction_post_author_2026-10_part{n_:02d}.json"
            (AI / nm).write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
            j_names.append(nm)
            cur, n_ = {}, n_ + 1
        cur[c["card_uid"]] = c
    nm = f"handle_correction_post_author_2026-10_part{n_:02d}.json"
    (AI / nm).write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    j_names.append(nm)
    E = ["# Non-Carlos LiveJournal exclusion plan (dry run; nothing removed)", "",
         "**Posts to exclude (by anyone outside H): 0.** The export has no per-post poster field and is one personal-journal export, so no post can be shown to be someone else's. "
         "**Cards to remove: 0. Mixed cards (drop a non-Carlos source line): 0.** Comments by other people on Carlos's posts are not excluded; they stay as context and are labeled in the sidecar.", "",
         f"## Items for Carlos to look at (not exclusions)", "",
         f"The text screen for reposted or forwarded material flagged **{len(repost)}** posts. A match shows only that the post's text uses a phrase like 'originally posted' or 'chain letter'; it does not show the post is someone else's. "
         "Cards derived from them:", ""]
    cards_by_post = collections.defaultdict(list)
    for c in cards:
        for p in c["posts"]:
            cards_by_post[p].append(c["title"])
    E += [f"- post `{p}` ({posts[p].get('date', '')[:10]}, \"{(posts[p].get('subject') or '')[:50]}\")" + (f" -> cards: {', '.join(cards_by_post[p][:3])}" if cards_by_post.get(p) else " -> no card") for p in sorted(repost)[:300]]
    if len(repost) > 300:
        E.append(f"- ... {len(repost) - 300} more in `lj_source_labels.jsonl` (`possible_repost_text: true`).")
    e_names = write_parts("lj_non_carlos_exclusion_plan_2026-10", "md", ["\n".join(E) + "\n"])
    print("\n".join(A[:36]))
    for n in a_names + p_names + j_names + e_names + [SIDECAR.name]:
        print(f"{n}: {(AI / n).stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

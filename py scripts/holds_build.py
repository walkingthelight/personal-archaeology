#!/usr/bin/env python3
"""Build the 'not ready for print' registry (Carlos, 2026-10-14) and the write-back readiness tiers. Dry run by default; `--write` appends the holds (idempotent: a hold
that already exists is not added again) and writes the readiness files. Reads only; changes no card.

Holds created (all `open`; see pa/holds.py for the schema and how a hold is released):
  HELD5               the 5 pairs Desktop held back from write-back
  REJECTS24           the 22 full-run rejects at 0.65+ plus 2 borderline ones: not final rejects until the stronger-model pass is read
  WB-BLOCKED-HANDLE   eligible confirms whose mechanism or quotes lean on handle text (wait for the corrected cards)
  WB-NEEDS-DECISION   eligible confirms on a handle card whose note does not depend on handle text (release on a decision to write back before the correction)
  HANDLE-RERUN        every card naming a LiveJournal handle (correction on hold pending the thread-labeled re-run)
  MISREADS            cards Desktop named as misreading the other party in a thread
  CUBTOP-CARDS        cards naming `cubtop`, never through the correction
  LIKELY-DUPLICATE    the Color Purple pair
  VLOG-DEDUP-18       the 18 vlog transcripts with dedup flags awaiting adjudication
  and population-level pointers: FB-REPLIES (3,891 + 139), SAME-SOURCE-203, SAME-POST-OLDER, LJ-REPOST-SCREEN, THREAD-RERUN-DECISION

Outputs (Archive Index/): not_ready_holds.jsonl; resonance_writeback_readiness_2026-10-14.json and .md (every eligible pair with its tier and reason).

Usage:
    python3 holds_build.py             # dry run: counts only
    python3 holds_build.py --write

Project: Personal Archaeology — resonance close-out
Status: active
Needs: stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import collections
import glob
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, holds, likely_duplicates, paths, writeback_readiness as wr  # noqa: E402
from pa.passes import handle_correction as hc  # noqa: E402

AI = paths.ARCHIVE_INDEX
TODAY = "2026-10-14"
CUB_RE = re.compile(r"\bcubtop\b", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(*\[])|\n+")
EXTRA_BORDERLINE = ("n75_0a455b1370fb8627fee7eaeb", "n75_81ff72d7d553a8a10fba0929")
MISREAD_TITLES = ("Failure, Redefined", "On the Untouched Inner World", "Move-In Day", "Mr. O-Line", "Holy Cow, Scooter", "The RA", "On Gunther Cubis")


def title(p):
    return p.rsplit("/", 1)[-1][:-3]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    res = json.loads((AI / "resonance_new75_full_results_v41_sonnet55_high_2026-10.json").read_text(encoding="utf-8"))["requests"]
    man = json.loads((AI / "resonance_new75_full_manifest_v41.json").read_text(encoding="utf-8"))
    review = json.loads((AI / "resonance_new75_full_desktop_review_2026-10-12.json").read_text(encoding="utf-8"))
    cards = {}
    for f in glob.glob(str(AI / "handle_correction_post_author_2026-10_part*.json")):
        cards.update(json.loads(Path(f).read_text(encoding="utf-8")))
    handle_cards = {u: c for u, c in cards.items() if c["names_paladincub"] or c["names_cubtop"]}
    handle_paths = {c["path"] for c in handle_cards.values()}
    dups = likely_duplicates.load_pairs()
    held5 = review["hold_from_write_back"]

    def pair_label(cid):
        return " / ".join(title(m) for m in man[cid]["members"])

    sent_cache = {}

    def handle_sentences_of(path):
        if path not in sent_cache:
            p = cardtext.parse_card((paths.CATALOG / path).read_text(encoding="utf-8"))
            body = "\n".join([p["summary"] or "", p["detail"] or ""])
            sent_cache[path] = [s for s in SENT_SPLIT.split(body) if hc.HANDLE_RE.search(s) or CUB_RE.search(s)]
        return sent_cache[path]

    rows = []
    R = holds.make_row
    # 1. Desktop's five
    for cid, why in held5.items():
        rows.append(R("HELD5", "pair", cid, pair_label(cid), why, "Desktop decides (released, replaced or dropped)", "Desktop", TODAY, "resonance_new75_full_desktop_review_2026-10-12.json"))
    # 2. the 24 rejects awaiting the stronger-model pass
    rej22 = sorted(c for c, r in res.items() if r["outcome"] == "reject" and r["similarity_band"] == "0.65+")
    r24 = rej22 + [c for c in EXTRA_BORDERLINE if c not in rej22]
    assert len(rej22) == 22 and len(r24) == 24, (len(rej22), len(r24))
    for cid in r24:
        rows.append(R("REJECTS24", "pair", cid, pair_label(cid), "a high-similarity reject Desktop suspects is partly wrong; not a final reject", "stronger-model (Opus 5.5) second opinion, then Desktop's read (Step 3b)",
                      "Desktop", TODAY, "Resonance Close-out — Brief for Code.md, Step 3b"))
    # 3. write-back readiness tiers over the eligible confirms
    tiers, tier_rows = collections.Counter(), {}
    for cid, r in res.items():
        if not r["write_back_eligible"]:
            continue
        held_reason = "Desktop hold list" if cid in held5 else ("likely-duplicate pair" if frozenset(man[cid]["card_uids"]) in dups else None)
        tier, why = wr.classify(r["record"], r["members"], handle_paths, handle_sentences_of, held_reason)
        tiers[tier] += 1
        tier_rows[cid] = {"tier": tier, "reason": why, "titles": pair_label(cid), "band": r["similarity_band"], "similarity": r["similarity"],
                          "mechanism": r["record"]["shared_mechanism"], "members": r["members"], "card_uids": man[cid]["card_uids"]}
        if tier == "blocked":
            rows.append(R("WB-BLOCKED-HANDLE", "pair", cid, pair_label(cid), why, "wait for the corrected cards (thread-labeled handle correction applied), then re-check", "Desktop", TODAY, "resonance_writeback_readiness_2026-10-14.json"))
        elif tier == "handle-card-clean":
            rows.append(R("WB-NEEDS-DECISION", "pair", cid, pair_label(cid), why, "Carlos/Desktop decide whether to write these back before the correction", "Carlos", TODAY, "resonance_writeback_readiness_2026-10-14.json"))
    # 4. cards: handle correction, misreads, cubtop
    for u, c in sorted(handle_cards.items(), key=lambda kv: kv[1]["path"]):
        rows.append(R("HANDLE-RERUN", "card", u, c["title"], "names a LiveJournal handle; the correction is on hold (a blanket rewrite misreads the other party in the exchange)",
                      "thread-labeled re-run of the handle correction (needs Carlos's approval for the extra Batch job), Desktop's read, then the apply", "Desktop", TODAY, "handle_correction_post_author_2026-10_part*.json"))
        if c["names_cubtop"]:
            rows.append(R("CUBTOP-CARDS", "card", u, c["title"], "names `cubtop`, which Step 1 never searched for", "a handle-correction pass over the cubtop cards", "Desktop", TODAY, "lj_authorship_audit_2026-10.md"))
    for t in MISREAD_TITLES:
        hit = [(u, c) for u, c in cards.items() if (c["title"] or "").startswith(t)]
        for u, c in hit[:1]:
            rows.append(R("MISREADS", "card", u, c["title"], "the card misreads the other party in a thread (Desktop's examples); a blanket rewrite would make Carlos address himself", "the thread-labeled correction, read by Desktop", "Desktop", TODAY, "Resonance Close-out — Brief for Code.md, Step 1 gate result"))
    # 5. the Color Purple pair is already a likely duplicate; keep it visible here too
    for cid, m in man.items():
        if frozenset(m["card_uids"]) in dups:
            rows.append(R("LIKELY-DUPLICATE", "pair", cid, pair_label(cid), "same essay on two cards; not resonance", "a later merge brief (Addendum 6 procedure)", "Carlos", TODAY, "likely_duplicate_pairs.json"))
    # 6. vlog
    vlog = [json.loads(l) for l in (AI / "vlog_step1_dedup_flags.jsonl").open(encoding="utf-8") if l.strip()]
    for v in vlog:
        if v.get("likely_duplicate"):
            top = v["top_matches"][0] if v.get("top_matches") else {}
            rows.append(R("VLOG-DEDUP-18", "unit", v["relative_path"], f"{v['relative_path']} ~ {title(top['archive_key']) if top else '?'} ({v.get('best_match_similarity')})",
                          "dedup flag awaiting adjudication; blocks all Vlog cataloguing and journaling work on this source", "Desktop adjudicates the 18 flags", "Desktop", TODAY, "vlog_step1_dedup_flags.jsonl"))
    # 7. populations kept as pointers
    fb_n, bb_n = (sum(1 for _ in open(AI / f)) for f in ("facebook_comments_desktop_review_needed.jsonl", "facebook_comments_bucket_b_candidates.jsonl"))
    rows += [
        R("FB-REPLIES", "group", "nested-replies", "Facebook nested reply entries", "3 title patterns the classifier did not anticipate; outside every pass run so far", "Desktop decides whether and how to fold them in (`FB Reply Cataloguing.md`)", "Desktop", TODAY, "facebook_comments_desktop_review_needed.jsonl", count=fb_n),
        R("FB-REPLIES", "group", "bucket-b", "Facebook Bucket B comments (tagged standalone)", "the comment-to-post merge rule is undesigned", "design the comment-to-post merge rule", "Desktop", TODAY, "facebook_comments_bucket_b_candidates.jsonl", count=bb_n),
        R("SAME-SOURCE-203", "group", "archivewide", "Archive-wide same-source pairs (140 Essays/Fiction, 54 Fiction/Fiction, 9 Essays/Essays)", "only Essays/Essays pairs were covered by the 2026-10-09 merge decision", "Carlos decides which kinds merge", "Carlos", TODAY, "same_source_pairs_archivewide_2026-10.md", count=203),
        R("SAME-POST-OLDER", "group", "group-b", "Same-post / older-card duplicate pairs (Group B)", "found by the same-post check; awaiting a decision", "Desktop/Carlos review the Group B list", "Desktop", TODAY, "same_post_duplicates_2026-10_groupB_*.md", count=253),
        R("LJ-REPOST-SCREEN", "group", "repost-screen", "LiveJournal posts whose text matches a repost/forward phrase", "a text screen, not evidence the post is not Carlos's", "Carlos looks at the list", "Carlos", TODAY, "lj_non_carlos_exclusion_plan_2026-10.md", count=191),
        R("THREAD-RERUN-DECISION", "group", "thread-labeled-handle-rerun", "Thread-labeled re-run of the handle correction", "the first pass misreads the other party in a thread; the audit shows whom each handle comment replied to",
          "Desktop decides; Carlos approves the extra Batch job (about $2-4)", "Carlos", TODAY, "handle_correction_post_author_2026-10_part*.json"),
    ]
    by_group = collections.Counter(r["group"] for r in rows)
    print("holds to add:", dict(by_group))
    print("write-back tiers of the 196 eligible confirms:", dict(tiers))
    if not args.write:
        print("(dry run: nothing written; use --write)")
        return 0
    added = holds.append(rows)
    (AI / "resonance_writeback_readiness_2026-10-14.json").write_text(json.dumps({"tiers": dict(tiers), "pairs": tier_rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    L = ["# Resonance write-back readiness (Carlos, 2026-10-14: write back what is ready)", "",
         f"Of the {sum(tiers.values())} write-back-eligible confirms: **ready {tiers['ready']}**, **handle-card-clean {tiers['handle-card-clean']}**, **blocked {tiers['blocked']}**, **held {tiers['held']}**.", "",
         "- **ready**: neither card names a LiveJournal handle, so nothing pending can touch the pair. These can be written back once Desktop approves the final list (Step 4 gate) and a fresh snapshot is taken.",
         "- **handle-card-clean**: a card names a handle, but neither quote nor the mechanism contains handle words or sits in a handle sentence; the note (Open Question item 6+) is separate text from what the correction rewrites (Summary, Description, items 1-5). Held by default (`WB-NEEDS-DECISION`); release on a decision.",
         "- **blocked**: the mechanism or a quote leans on handle text; wait for the corrected cards (`WB-BLOCKED-HANDLE`).",
         "- **held**: Desktop's five, or the likely-duplicate pair.", "",
         "## Ready pairs, in full", ""]
    for cid, t in sorted(tier_rows.items(), key=lambda kv: -kv[1]["similarity"]):
        if t["tier"] == "ready":
            L.append(f"- `{cid}` | {t['band']} | {t['similarity']} | {t['titles']}\n  - {t['mechanism']}")
    for tier in ("handle-card-clean", "blocked", "held"):
        L += ["", f"## {tier} ({tiers[tier]})", ""]
        L += [f"- `{cid}` | {t['band']} | {t['similarity']} | {t['titles']} | {t['reason']}" for cid, t in sorted(tier_rows.items(), key=lambda kv: -kv[1]["similarity"]) if t["tier"] == tier]
    (AI / "resonance_writeback_readiness_2026-10-14.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"added {added} hold row(s) to {holds.FILE.name}; wrote the readiness files")
    return 0


if __name__ == "__main__":
    sys.exit(main())

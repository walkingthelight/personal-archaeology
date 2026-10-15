#!/usr/bin/env python3
"""Full resonance request set in the R4 configuration (Addendum 12, Part B1-B2). BUILD ONLY: no API call is made here.

Configuration (R4, asserted in code): `claude-sonnet-5-5`, `thinking: {type: adaptive}`, `output_config.effort: high`, max_tokens 8192, no cache_control,
prompt v4.1 (SHA-256 769e7731...5a76). Pairs: the 0.50-floor, top-15 pair set rebuilt on the post-merge archive
(`resonance_new75_widen_pairs.py --suffix _postcovering`), same-source flagged pairs and the two heuristic pairs left out
(`resonance_new75_same_source_flag.py --post-merge --suffix _postcovering`), then every pair of Group A of the same-post check
(`same_post_duplicates_2026-10_pairs_part_*.json`, group "A") left out programmatically. Pairs whose two cards already hold a resonance link in
`resonance_links_registry.jsonl` stay in and are marked `already_linked` (a calibration set, never write-back eligible).

Reuse: a pilot custom_id whose request body (system prompt and messages, plus model, effort, max_tokens, thinking) is byte-identical to the one R4 used keeps
its R4 result and is not resubmitted; a changed one is resubmitted.

Stops (nothing written): model id or prompt hash differs; the pre-reuse request count is outside 1,380-1,460; the estimated cost exceeds $12.00.

Outputs (Archive Index/): resonance_new75_full_requests_v41_sonnet55_high.json (to submit), resonance_new75_full_manifest_v41.json (every built request:
members, uids, similarity, band, already_linked, reused), resonance_new75_full_build_report_2026-10.md. Refuses to overwrite unless --force.

Usage:
    python3 resonance_new75_full_build.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (build only; submission is `pa_batch.py resonance_new75 submit --requests resonance_new75_full_requests_v41_sonnet55_high.json ...`)
Needs: stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import collections
import datetime as dt
import glob
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).parent))
from pa import cardtext, likely_duplicates, models, paths  # noqa: E402
from resonance_shapeb_build_requests import message_for, oq_above_5  # noqa: E402

_s = importlib.util.spec_from_file_location("v3b", Path(__file__).parent / "resonance_shapeb_v3_build.py")
v3b = importlib.util.module_from_spec(_s)
_s.loader.exec_module(v3b)

AI = paths.ARCHIVE_INDEX
PAIRS = AI / "phaseB_candidate_pairs_new75_floor050_2026-10-12_postcovering.jsonl"
FLAGS = AI / "resonance_new75_same_source_pairs_2026-10-12_postcovering.jsonl"
PROMPT = AI / "resonance_shapeb_prompt_2026-10_v4_1.txt"
PRINT_FILE = AI / "essay_print_orphans_2026-10-03.jsonl"
R4_REQUESTS = AI / "resonance_new75_pilot_requests_v41_sonnet55_high.json"
PRE_MANIFEST = AI / "resonance_new75_manifest_v3_full.json"
OUT_REQ = AI / "resonance_new75_full_requests_v41_sonnet55_high.json"
OUT_MAN = AI / "resonance_new75_full_manifest_v41.json"
OUT_REP = AI / "resonance_new75_full_build_report_2026-10.md"
MODEL_ID, PROMPT_SHA, EFFORT, MAX_TOKENS = models.SONNET_5_5, "769e773143b2dcca4700226bb334cc41c4d18c678f244809d9dc669b27145a76", "high", 8192
COUNT_RANGE, COST_LIMIT = (1380, 1460), 12.00
IN_PER_M, OUT_PER_M, BATCH_FACTOR = 2.00, 10.00, 0.5
R4_IN, R4_OUT, R4_N = 563_892, 49_138, 120  # measured on the R4 pilot, thinking included


class BuildError(Exception):
    pass


def assert_config(model, prompt_sha):
    if model != MODEL_ID:
        raise BuildError(f"model is {model}, expected {MODEL_ID}")
    if prompt_sha != PROMPT_SHA:
        raise BuildError(f"prompt SHA-256 is {prompt_sha}, expected {PROMPT_SHA}")


def count_in_range(n, lo_hi=COUNT_RANGE):
    if not lo_hi[0] <= n <= lo_hi[1]:
        raise BuildError(f"{n} requests before reuse is outside the expected {lo_hi[0]}-{lo_hi[1]}")
    return n


def estimate_cost(n_submit):
    """(estimate, worst-case ceiling) in USD at Batch rates, from R4's measured tokens per request."""
    i, o = R4_IN / R4_N * n_submit, R4_OUT / R4_N * n_submit
    est = (i / 1e6 * IN_PER_M + o / 1e6 * OUT_PER_M) * BATCH_FACTOR
    ceil = (i / 1e6 * IN_PER_M + n_submit * MAX_TOKENS / 1e6 * OUT_PER_M) * BATCH_FACTOR
    return est, ceil


def cost_guard(n_submit, limit=COST_LIMIT):
    est, ceil = estimate_cost(n_submit)
    if est > limit:
        raise BuildError(f"estimated cost ${est:.2f} exceeds the ${limit:.2f} guard")
    return est, ceil


def group_a_pairs(rows):
    """Frozensets of the two card_uids for every Group A pair in the same-post pair rows (programmatic, not a hand copy)."""
    return {frozenset((r["a"]["card_uid"], r["b"]["card_uid"])) for r in rows if r.get("group") == "A"}


def split_reuse(requests, r4_requests):
    """requests: {custom_id: {"params": ...}} just built; r4_requests: {custom_id: {"params": ...}} that R4 used.
    -> (reused ids, resubmit-changed ids). A pilot id is reused only when the whole request body is identical."""
    reused, changed = [], []
    for cid, r4 in r4_requests.items():
        if cid not in requests:
            continue
        (reused if requests[cid]["params"] == r4["params"] else changed).append(cid)
    return sorted(reused), sorted(changed)


def linked_uid_pairs(registry_rows, survivor_of=None):
    survivor_of = survivor_of or {}
    out = set()
    for r in registry_rows:
        a = r.get("card_uid")
        for c in r.get("connections", []):
            for t in c.get("targets", []):
                b = t.get("target_uid")
                if a and b:
                    out.add(frozenset((survivor_of.get(a, a), survivor_of.get(b, b))))
    return out


def read_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if any(p.exists() for p in (OUT_REQ, OUT_MAN, OUT_REP)) and not args.force:
        print("outputs exist; use --force")
        return 1
    try:
        system = PROMPT.read_text(encoding="utf-8")
        assert_config(models.SONNET, hashlib.sha256(PROMPT.read_bytes()).hexdigest())

        uid_of = {r["path"]: r["uid"] for r in read_jsonl(paths.CARD_UID_INDEX)}
        new_cards = {}
        for r in read_jsonl(PRINT_FILE):
            p = f"Essays/{r['target_subfolder']}/{r['filename']}"
            if p not in uid_of:
                raise BuildError(f"orphan-round card is not live: {p}")
            new_cards[p] = uid_of[p]
        if len(new_cards) != 75:
            raise BuildError(f"expected 75 new cards, found {len(new_cards)}")

        chosen, same, heur, all_rows = v3b.pair_set(PAIRS, FLAGS, True)
        for k in all_rows:
            a, b = tuple(k)
            if a not in uid_of or b not in uid_of:
                raise BuildError(f"a pair names a card that is not live: {a} / {b}")
        ga = group_a_pairs([row for f in sorted(glob.glob(str(AI / "same_post_duplicates_2026-10_pairs_part_*.json"))) for row in json.loads(Path(f).read_text(encoding="utf-8"))])
        excluded_a = [k for k in chosen if frozenset(uid_of[c] for c in k) in ga]
        chosen = {k: r for k, r in chosen.items() if k not in set(excluded_a)}
        ld = likely_duplicates.load_pairs()  # Carlos 2026-10-12 (close-out brief, M3): likely-duplicate pairs are skipped
        chosen = {k: r for k, r in chosen.items() if frozenset(uid_of[c] for c in k) not in ld}
        n_pre_reuse = count_in_range(len(chosen))

        pre = json.loads(PRE_MANIFEST.read_text(encoding="utf-8"))
        pre_uid_pairs = {frozenset(m["card_uids"]) for m in pre.values()}
        covering_uid = "1ddc6c79-b70d-4127-af7c-80b2573de473"
        new_uid_pairs = {frozenset(uid_of[c] for c in k) for k in chosen}
        removed_covering = [p for p in pre_uid_pairs if covering_uid in p]
        removed_group_a = [p for p in pre_uid_pairs if p in ga and covering_uid not in p]
        other_gone = [p for p in pre_uid_pairs if p not in new_uid_pairs and covering_uid not in p and p not in ga]
        new_not_in_pre = [p for p in new_uid_pairs if p not in pre_uid_pairs]
        assert len(pre_uid_pairs) - len(removed_covering) - len(removed_group_a) - len(other_gone) + len(new_not_in_pre) == len(new_uid_pairs)

        linked = linked_uid_pairs(read_jsonl(AI / "resonance_links_registry.jsonl"))
        requests, manifest, oq_bad, fallbacks = {}, {}, [], 0
        for i, k in enumerate(sorted(chosen, key=lambda k: tuple(sorted(k)))):
            r = chosen[k]
            (ua, pa_), (ub, pb_) = sorted([(uid_of[r["card_a"]], r["card_a"]), (uid_of[r["card_b"]], r["card_b"])])
            cid = v3b.custom_id_for(ua, ub)
            message, fb = message_for(pa_, pb_)
            fallbacks += fb
            oq_bad += oq_above_5(message)
            texts = [cardtext.quotable_text((paths.CATALOG / p).read_text(encoding="utf-8")) for p in (pa_, pb_)]
            requests[cid] = {"custom_id": cid, "params": {
                "model": models.SONNET, "max_tokens": MAX_TOKENS, "thinking": {"type": "adaptive"}, "output_config": {"effort": EFFORT},
                "system": system, "messages": [{"role": "user", "content": message}]}}
            manifest[cid] = {"unit_index": i, "shape": "B", "model": models.SONNET, "size": 2, "members": [pa_, pb_], "card_uids": [ua, ub],
                             "similarity": r["similarity"], "mutual_nn": r["mutual_nn"], "new_cards": [c for c in (pa_, pb_) if c in new_cards],
                             "max_tokens": MAX_TOKENS, "similarity_band": v3b.band_of(r["similarity"]),
                             "quote_text_sha256": [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts],
                             "shorter_detail_len": min(len(t) for t in texts), "already_linked": frozenset((ua, ub)) in linked}
        assert len(requests) == len(chosen) == n_pre_reuse, "custom_id collision or lost pair"
        assert all("ONE ANSWER ONLY" in r["params"]["system"] and r["params"]["output_config"] == {"effort": EFFORT} for r in requests.values())

        r4 = {r["custom_id"]: r for r in json.loads(R4_REQUESTS.read_text(encoding="utf-8"))}
        reused, changed = split_reuse(requests, r4)
        gone = sorted(set(r4) - set(requests))
        for cid in manifest:
            manifest[cid]["reused_from_r4"] = cid in set(reused)
        submit_ids = [c for c in requests if c not in set(reused)]
        est, ceil = cost_guard(len(submit_ids))
    except BuildError as e:
        print(f"STOP: {e}")
        return 1

    OUT_REQ.write_text(json.dumps([requests[c] for c in submit_ids], ensure_ascii=False), encoding="utf-8")
    OUT_MAN.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    bands = collections.Counter(m["similarity_band"] for m in manifest.values())
    sub_bands = collections.Counter(manifest[c]["similarity_band"] for c in submit_ids)
    al = [c for c, m in manifest.items() if m["already_linked"]]
    L = ["# Full resonance request set (R4 configuration), build report (Addendum 12, Part B1-B2)", "",
         f"**{dt.date.today().isoformat()}. Build only: no API call was made.** Pairs rebuilt on the post-merge archive (the *Covering* merge applied).", "",
         "## Configuration (asserted in code)", "",
         f"- Model `{models.SONNET}` (asserted equal to `{MODEL_ID}` = `models.SONNET_5_5`); `thinking: {{type: adaptive}}`; `output_config.effort: {EFFORT}`; max_tokens {MAX_TOKENS}; no cache_control.",
         f"- Prompt `{PROMPT.name}`, SHA-256 `{PROMPT_SHA}` (asserted), {len(system):,} characters.",
         f"- Open Question numbered above 5 in any request: **{len(oq_bad)}**; cards falling back to whole-body text: {fallbacks}.", "",
         "## Request counts and delta against 1,442", "", "| Cause | Pairs |", "|---|---|",
         f"| The 1,442 requests of the Part 9 / pilot set | {len(pre_uid_pairs)} |",
         f"| minus: requests naming the removed *Covering* card | −{len(removed_covering)} |",
         f"| minus: Group A same-post pairs excluded (other than *Covering*) | −{len(removed_group_a)} |",
         f"| minus: other earlier pairs no longer in the recomputed set | −{len(other_gone)} |",
         f"| plus: pairs not in the earlier set (top-15 slots freed by the merge, neighbours recomputed) | +{len(new_not_in_pre)} |",
         f"| **Requests built (before reuse)** | **{n_pre_reuse}** (expected range {COUNT_RANGE[0]}-{COUNT_RANGE[1]}) |",
         f"| minus: reused from R4 (byte-identical request body) | −{len(reused)} |",
         f"| **Requests to submit** | **{len(submit_ids)}** |", "",
         f"Group A pairs found in the built set and excluded: {len(excluded_a)} (of {len(ga)} Group A pairs in the same-post check; the rest were never in the candidate set). "
         f"Same-source flagged pairs left out: {len(same)}; heuristic pairs left out: {len(heur)}.",
         f"R4 pilot ids: {len(r4)}; reused {len(reused)}; resubmitted because the request body changed: {len(changed)}" + (f" ({', '.join(changed)})" if changed else "")
         + f"; no longer in the set: {len(gone)}" + (f" ({', '.join(gone)})" if gone else "") + ".", "",
         "## Bands", "", "| Band | Built | To submit |", "|---|---|---|"] + [f"| {b} | {bands.get(b, 0)} | {sub_bands.get(b, 0)} |" for b in v3b.BANDS] + [
         "", f"## Already-linked calibration set", "", f"{len(al)} built requests already have a resonance link in the registry (links carried onto survivors included); "
         f"{sum(1 for c in al if c in set(reused))} of them are reused pilot results. They stay in the run and are never write-back eligible.", "",
         "## Cost", "",
         f"From R4's measured tokens ({R4_IN:,} input and {R4_OUT:,} output including thinking, for {R4_N} requests) times {len(submit_ids)} requests, claude-sonnet-5-5 "
         f"${IN_PER_M:.2f} / ${OUT_PER_M:.2f} per million, Batch {BATCH_FACTOR:.0%}: **estimate ${est:.2f}** (guard ${COST_LIMIT:.2f}). Worst-case ceiling if every request spent all "
         f"{MAX_TOKENS:,} output tokens: ${ceil:.2f} (reported only). The pilot was band-balanced; the full set weights the lower bands, so the true cost can differ.", "",
         "## Files", "", f"- `{OUT_REQ.name}`: {OUT_REQ.stat().st_size:,} bytes ({len(submit_ids)} requests)", f"- `{OUT_MAN.name}`: {OUT_MAN.stat().st_size:,} bytes ({len(manifest)} entries)"]
    OUT_REP.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())

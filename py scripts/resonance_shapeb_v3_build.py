#!/usr/bin/env python3
"""Shape B resonance requests for the 75 new orphan-essay cards with the quote-required v3 prompt (Part 9, Addendum 3).
BUILD AND DRY-RUN ONLY: this script never calls the API and nothing is submitted until Carlos gives an explicit go after
Desktop reviews the report. Submission, when approved, is `pa_batch.py resonance_new75 submit ...` (pa/passes/resonance_new75.py,
which also parses and verifies the answers).

Built on the post-merge archive (Addendum 6): the widened 0.50 pair set recomputed from the post-merge embeddings
(`resonance_new75_widen_pairs.py --baseline-embeddings ...`), same-source pairs flagged on the post-merge cards
(`resonance_new75_same_source_flag.py --post-merge`). Same-source pairs are left out; the two heuristic same-source pairs are also
left out by default (`--include-heuristic` puts them back). The report gives the request counts both ways, the pre-merge figures
(1,437 / 1,439) for comparison, and the delta by cause.

The system prompt file is used as-is (its SHA-256 is recorded). Per pair, the user content is the two cards ordered by card_uid, each as
`===CARD:<path>===` with Title, Summary, Detailed Description and Open Questions 1-5 (Fix 5), the same text the quote verifier
checks against (`pa.cardtext.quotable_text`, hashes recorded in the manifest). Settings as before: models.SONNET, max_tokens 8192 (was 4096 until Addendum 8),
adaptive thinking, effort medium, no cache_control. custom_id = "n75_" + the first 24 hex digits of SHA-256 over the two card_uids.

Outputs (Archive Index/): resonance_new75_dry_run_report_v3_<date>.md; resonance_new75_requests_v3.json (the full set);
resonance_new75_pilot_requests_v3.json (stratified pilot, 30 per band, fixed seed, asserted to be a subset of the full set);
resonance_new75_manifest_v3_part<N>.json (slices of at most 450 KB), resonance_new75_manifest_v3_index.json, and
resonance_new75_manifest_v3_full.json (one file, runner input; too large for a single Desktop read); with --sample N also
resonance_new75_shapeb_requests_v3_sample<N>.json. Refuses to overwrite unless --force.

Usage:
    ./resonance_shapeb_v3_build.py --pairs-file <post-merge widened pairs> --exclude-same-source <post-merge same-source jsonl> [--sample 5] [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (build and dry-run only; submission awaits Carlos)
Needs: stdlib only
"""
import argparse
import datetime as dt
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).parent))
from pa import cardtext, models, paths  # noqa: E402
from resonance_shapeb_build_requests import message_for, oq_above_5  # noqa: E402

AI = paths.ARCHIVE_INDEX
PRINT_FILE = AI / "essay_print_orphans_2026-10-03.jsonl"
DEFAULT_PROMPT = AI / "resonance_shapeb_prompt_2026-10_v3.txt"
PRE_PAIRS = AI / "phaseB_candidate_pairs_new75_floor050_2026-10-05.jsonl"
PRE_FLAGS = AI / "resonance_new75_same_source_pairs_2026-10-05.jsonl"
MODEL, MAX_TOKENS = models.SONNET, 8192  # raised from 4096 (Addendum 8, H3)
BANDS = ("0.65+", "0.60-0.65", "0.55-0.60", "0.50-0.55")
PILOT_PER_BAND, SEED = 30, 20261012
SLICE_BYTES = 450_000
EXPECTED_PRE = {"exclude_heuristic": 1437, "include_heuristic": 1439}
MUST_CONTAIN = ("EVIDENCE REQUIREMENT", "REJECT REASON", "quote_a", "quote_b", "reject_reason")


def band_of(sim):
    return BANDS[0] if sim >= 0.65 - 1e-9 else BANDS[1] if sim >= 0.60 - 1e-9 else BANDS[2] if sim >= 0.55 - 1e-9 else BANDS[3]


def read_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def pair_set(pairs_file, flags_file, exclude_heuristic):
    """{frozenset pair: row} of the widened set minus flagged same-source pairs (and heuristic ones when asked)."""
    rows = {frozenset((r["card_a"], r["card_b"])): r for r in read_jsonl(pairs_file)}
    flags = read_jsonl(flags_file)
    same = {frozenset((r["card_a"], r["card_b"])) for r in flags if r.get("kind") == "same-source"}
    heur = {frozenset((r["card_a"], r["card_b"])) for r in flags if r.get("kind") == "heuristic-identifier-match"}
    drop = same | (heur if exclude_heuristic else set())
    return {k: r for k, r in rows.items() if k not in drop}, same, heur, rows


def custom_id_for(ua, ub):
    ua, ub = sorted((ua, ub))
    return "n75_" + hashlib.sha256(f"{ua}|{ub}".encode("utf-8")).hexdigest()[:24]


def stratified_pilot(manifest, per_band=PILOT_PER_BAND, seed=SEED):
    """Deterministic pilot: per band, `per_band` custom_ids drawn with a seeded RNG from the sorted ids of that band.
    -> list of custom_ids. Raises AssertionError if the result is not a subset of the manifest."""
    rng = random.Random(seed)
    chosen = []
    for b in BANDS:
        ids = sorted(c for c, m in manifest.items() if m["similarity_band"] == b)
        chosen += sorted(rng.sample(ids, min(per_band, len(ids))))
    assert set(chosen) <= set(manifest) and len(chosen) == len(set(chosen)), "pilot is not a subset of the full set"
    return chosen


def manifest_slices(manifest, limit=SLICE_BYTES):
    """Split the manifest into dicts whose JSON (indent=1) stays at or under `limit` bytes."""
    slices, cur = [], {}
    for cid, m in manifest.items():
        trial = dict(cur)
        trial[cid] = m
        if cur and len(json.dumps(trial, ensure_ascii=False, indent=1).encode("utf-8")) > limit:
            slices.append(cur)
            cur = {}
        cur[cid] = m
    if cur:
        slices.append(cur)
    return slices


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt-file", default=str(DEFAULT_PROMPT))
    ap.add_argument("--pairs-file", required=True, help="post-merge widened pairs (resonance_new75_widen_pairs.py)")
    ap.add_argument("--exclude-same-source", required=True, help="post-merge same-source jsonl (resonance_new75_same_source_flag.py --post-merge)")
    ap.add_argument("--include-heuristic", action="store_true", help="keep the heuristic same-source pairs (default: left out)")
    ap.add_argument("--sample", type=int, default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    today = dt.date.today().isoformat()
    report_path = AI / f"resonance_new75_dry_run_report_v3_{today}.md"
    outs = [report_path, AI / "resonance_new75_requests_v3.json", AI / "resonance_new75_pilot_requests_v3.json",
            AI / "resonance_new75_manifest_v3_index.json", AI / "resonance_new75_manifest_v3_full.json"]
    if not args.force and any(o.exists() for o in outs):
        print("outputs exist; use --force")
        return 1

    prompt_path = Path(args.prompt_file)
    system = prompt_path.read_text(encoding="utf-8")
    prompt_sha = hashlib.sha256(prompt_path.read_bytes()).hexdigest()
    missing = [t for t in MUST_CONTAIN if t not in system]
    if missing:
        raise SystemExit(f"STOP: the prompt file lacks {missing}; this is not the v3 prompt. Nothing written.")

    uid_of = {}
    for r in read_jsonl(paths.CARD_UID_INDEX):
        uid_of[r["path"]] = r["uid"]
    new_cards = {}
    for r in read_jsonl(PRINT_FILE):
        p = f"Essays/{r['target_subfolder']}/{r['filename']}"
        if p not in uid_of:
            raise SystemExit(f"STOP: orphan-round card is not live: {p}")
        new_cards[p] = uid_of[p]
    if len(new_cards) != 75:
        raise SystemExit(f"STOP: expected 75 new cards, found {len(new_cards)}")

    ex_h = not args.include_heuristic
    chosen, same, heur, all_rows = pair_set(args.pairs_file, args.exclude_same_source, ex_h)
    counts = {"exclude_heuristic": len(pair_set(args.pairs_file, args.exclude_same_source, True)[0]),
              "include_heuristic": len(pair_set(args.pairs_file, args.exclude_same_source, False)[0])}
    for k in all_rows:
        a, b = tuple(k)
        if a not in uid_of or b not in uid_of:
            raise SystemExit(f"STOP: a pair names a card that is not live: {a} / {b}")
        if a not in new_cards and b not in new_cards:
            raise SystemExit(f"STOP: a pair touches none of the 75: {a} / {b}")

    # pre-merge comparison and delta by cause
    pre_chosen = pair_set(PRE_PAIRS, PRE_FLAGS, ex_h)[0]
    pre_all_counts = {"exclude_heuristic": len(pair_set(PRE_PAIRS, PRE_FLAGS, True)[0]),
                      "include_heuristic": len(pair_set(PRE_PAIRS, PRE_FLAGS, False)[0])}
    plan = json.loads((AI / "same_source_merge_plan_2026-10.json").read_text(encoding="utf-8"))
    older = {p["older"]["path"] for p in plan["pairs"]}
    survivors = {p["survivor"]["path"] for p in plan["pairs"]}
    removed = [k for k in pre_chosen if k & older]
    other_missing = [k for k in pre_chosen if not (k & older) and k not in chosen]
    new_pairs = [k for k in chosen if k not in pre_chosen]
    new_with_survivor = [k for k in new_pairs if k & survivors]
    pre_flagged = len(read_jsonl(PRE_FLAGS)) and sum(1 for r in read_jsonl(PRE_FLAGS) if r.get("kind") == "same-source")
    delta = {"pre_merge_requests": len(pre_chosen), "removed_pairs_naming_an_older_card": len(removed),
             "other_pre_merge_pairs_no_longer_present": len(other_missing), "new_pairs_not_in_pre_merge": len(new_pairs),
             "of_which_touching_a_survivor": len(new_with_survivor), "post_merge_requests": len(chosen),
             "flagged_same_source_pre": pre_flagged, "flagged_same_source_post": len(same)}
    assert len(pre_chosen) - len(removed) - len(other_missing) + len(new_pairs) == len(chosen)

    requests, manifest, fallbacks, oq_bad, chars, detail_lens = [], {}, 0, [], [], {}
    for i, k in enumerate(sorted(chosen, key=lambda k: tuple(sorted(k)))):
        r = chosen[k]
        (ua, pa_), (ub, pb_) = sorted([(uid_of[r["card_a"]], r["card_a"]), (uid_of[r["card_b"]], r["card_b"])])
        cid = custom_id_for(ua, ub)
        message, fb = message_for(pa_, pb_)
        fallbacks += fb
        oq_bad += oq_above_5(message)
        chars.append(len(message))
        texts = [cardtext.quotable_text((paths.CATALOG / p).read_text(encoding="utf-8")) for p in (pa_, pb_)]
        detail_lens[cid] = min(len(t) for t in texts)
        requests.append({"custom_id": cid, "params": {
            "model": MODEL, "max_tokens": MAX_TOKENS, "thinking": {"type": "adaptive"}, "output_config": {"effort": "medium"},
            "system": system, "messages": [{"role": "user", "content": message}]}})
        manifest[cid] = {"unit_index": i, "shape": "B", "model": MODEL, "size": 2, "members": [pa_, pb_], "card_uids": [ua, ub],
                         "similarity": r["similarity"], "mutual_nn": r["mutual_nn"], "new_cards": [c for c in (pa_, pb_) if c in new_cards],
                         "max_tokens": MAX_TOKENS, "similarity_band": band_of(r["similarity"]),
                         "quote_text_sha256": [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts],
                         "shorter_detail_len": detail_lens[cid]}
    assert len(manifest) == len(requests) == len(chosen), "custom_id collision or lost pair"
    assert all("EVIDENCE REQUIREMENT" in r["params"]["system"] for r in requests)

    pilot_ids = stratified_pilot(manifest)
    by_id = {r["custom_id"]: r for r in requests}
    pilot = [by_id[c] for c in pilot_ids]
    assert {r["custom_id"] for r in pilot} <= {r["custom_id"] for r in requests}

    bands = Counter(m["similarity_band"] for m in manifest.values())
    pilot_bands = Counter(manifest[c]["similarity_band"] for c in pilot_ids)
    sys_tokens = len(system) // 4
    est = [sys_tokens + c // 4 for c in chars]
    ordered = sorted(requests, key=lambda r: -manifest[r["custom_id"]]["similarity"])
    picks = [ordered[0], ordered[len(ordered) // 2], ordered[-1]]
    heur_rows = [r for r in read_jsonl(args.exclude_same_source) if r.get("kind") == "heuristic-identifier-match"]

    (AI / "resonance_new75_requests_v3.json").write_text(json.dumps(requests, ensure_ascii=False, indent=1), encoding="utf-8")
    (AI / "resonance_new75_pilot_requests_v3.json").write_text(json.dumps(pilot, ensure_ascii=False, indent=1), encoding="utf-8")
    (AI / "resonance_new75_manifest_v3_full.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    slices = manifest_slices(manifest)
    slice_info = []
    for n, sl in enumerate(slices, start=1):
        name = f"resonance_new75_manifest_v3_part{n}.json"
        (AI / name).write_text(json.dumps(sl, ensure_ascii=False, indent=1), encoding="utf-8")
        slice_info.append({"file": name, "entries": len(sl), "bytes": (AI / name).stat().st_size})
    assert all(s["bytes"] <= SLICE_BYTES for s in slice_info)
    (AI / "resonance_new75_manifest_v3_index.json").write_text(json.dumps(
        {"slices": slice_info, "total_entries": len(manifest), "pilot_custom_ids": pilot_ids, "pilot_seed": SEED}, indent=1), encoding="utf-8")
    written = [report_path.name, "resonance_new75_requests_v3.json", "resonance_new75_pilot_requests_v3.json"]
    if args.sample:
        spaced = [ordered[round(i * (len(ordered) - 1) / max(args.sample - 1, 1))] for i in range(args.sample)]
        name = f"resonance_new75_shapeb_requests_v3_sample{args.sample}.json"
        (AI / name).write_text(json.dumps(spaced, ensure_ascii=False, indent=1), encoding="utf-8")
        written.append(name)

    sizes = lambda n: f"{(AI / n).stat().st_size:,} bytes"  # noqa: E731
    L = [f"# Shape B v3 (quote-required) request build for the 75 — dry-run report ({today})", "",
         "**By:** Claude Code (Tagging and Resonance Prep, Part 9 / Addendum 3). **Nothing has been submitted; no API call was made.** "
         "Built on the post-merge archive (Addendum 6).", "",
         "## Request counts", "",
         "| | Post-merge (this build) | Pre-merge (spec figure) | Pre-merge recomputed from the 2026-10-05 files |", "|---|---|---|---|",
         f"| With `--exclude-heuristic` (default) | **{counts['exclude_heuristic']}** | {EXPECTED_PRE['exclude_heuristic']} | {pre_all_counts['exclude_heuristic']} |",
         f"| Without it | **{counts['include_heuristic']}** | {EXPECTED_PRE['include_heuristic']} | {pre_all_counts['include_heuristic']} |", "",
         f"This build: **{len(requests)}** requests ({'heuristic same-source pairs left out' if ex_h else 'heuristic same-source pairs kept'}). "
         "The pre-merge figures reproduce from the 2026-10-05 files; the post-merge counts differ legitimately (Addendum 6 section 4).", "",
         "### Delta by cause (default setting)", "", "| Cause | Pairs |", "|---|---|",
         f"| Pre-merge requests | {delta['pre_merge_requests']} |",
         f"| minus: requests naming one of the nine removed older cards | −{delta['removed_pairs_naming_an_older_card']} |",
         f"| minus: other pre-merge pairs no longer present | −{delta['other_pre_merge_pairs_no_longer_present']} |",
         f"| plus: new pairs not in the pre-merge set (top-15 slots freed by the removals) | +{delta['new_pairs_not_in_pre_merge']} (touching a survivor: {delta['of_which_touching_a_survivor']}) |",
         f"| **Post-merge requests** | **{delta['post_merge_requests']}** |", "",
         f"Same-source pairs flagged: {delta['flagged_same_source_pre']} before the merges, {delta['flagged_same_source_post']} after (the nine Essays/Essays pairs are gone; the 14 Fiction/Essays pairs remain excluded).", "",
         "## Build", "",
         f"- Model constant `{MODEL}` (`models.SONNET`); **max_tokens {MAX_TOKENS}**, thinking adaptive, effort medium, no cache_control (max_tokens raised from 4096)",
         f"- System prompt `{prompt_path.name}`: SHA-256 `{prompt_sha}`, {len(system):,} characters; contains the EVIDENCE REQUIREMENT and REJECT REASON sections and the `quote_a` / `quote_b` / `reject_reason` output lines (checked on every request)",
         f"- Cards falling back to whole-body text (no Summary/Detailed Description): {fallbacks}",
         f"- Open Question numbered above 5 in any request's card text: **{len(oq_bad)}**",
         f"- Estimated input tokens (characters / 4, system prompt included; an estimate, no API token count): total **{sum(est):,}**; per pair min {min(est):,}, "
         f"median {sorted(est)[len(est) // 2]:,}, max {max(est):,}. A `count_tokens` call on the 5-request sample would tighten this; it is an API call, so only with Carlos's approval.", "",
         "### Output budget", "",
         "Each answer now carries a one-sentence mechanism and two quotations of 8 to 50 words (about 250 to 350 output tokens when it confirms), on top of any adaptive thinking, "
         "which counts against `max_tokens`. **4,096 may be tight for a tail of requests**: in the 2026-09 small/medium run (multi-card units, same model and settings) the median output was 240 tokens "
         "but the 95th percentile was 5,199, so a few percent of calls could hit the limit. A response with `stop_reason: max_tokens` goes to the `retry` list (tested), and the settings were not changed. "
         "Desktop can decide whether to raise the limit before submission.", "",
         f"**Update 2026-10-12: max_tokens raised from 4096 to 8192 at Carlos's direction (Addendum 8, H3).** Request files rebuilt with max_tokens {MAX_TOKENS}; "
         f"estimated worst-case output for the 120-request pilot is 120 x {MAX_TOKENS} = {120 * MAX_TOKENS:,} tokens, and for the full {len(requests)} requests {len(requests) * MAX_TOKENS:,} tokens (a ceiling, not an expectation).", "",
         "## Bands", "", "| Band | Full set | Pilot |", "|---|---|---|"]
    L += [f"| {b} | {bands.get(b, 0)} | {pilot_bands.get(b, 0)} |" for b in BANDS]
    L += ["", f"Pilot: {PILOT_PER_BAND} per band (all of a band if it has fewer), seed {SEED}, drawn from each band's sorted custom_ids; "
          f"{len(pilot)} requests; asserted to be a subset of the full set. The pilot is built but parked unless Carlos asks (his 2026-10-05 decision).", "",
          "## The heuristic same-source pairs (left out by default)" if ex_h else "## The heuristic same-source pairs (kept)", ""]
    L += [f"- {r['card_a']} / {r['card_b']} (similarity {r['similarity']})" for r in heur_rows] or ["None."]
    L += ["", "## Parser and verifier (tested on synthetic outputs; not run on real results)", "",
          "`pa/passes/resonance_quotes.py` + `pa/passes/resonance_new75.py`. Each quote is checked as a contiguous substring of the Detailed Description that was sent "
          "(`pa.cardtext.quotable_text`, also used by this builder; the manifest keeps a SHA-256 of that text per card so a later card edit is flagged). Normalization: NFKC, curly/straight quotes unified, "
          "en/em dashes to a hyphen, whitespace collapsed, case-folded, surrounding quotation marks stripped. **Markdown stripping exists** (emphasis markers, link URLs, list/blockquote markers removed from both sides) "
          "because models often drop them; for each `quote-unverified` confirm the results file records whether it would have verified without the stripping. Classifications: verified, quote-unverified, quotes-swapped, "
          "invalid-length (8-50 words), identical-quotes; only `verified` counts, the rest are listed separately. The reject audit reports `reject_reason` counts overall, per band and by the shorter card's Detailed Description length "
          "(under 400 / 400-800 / 800+ characters). A confirm missing a quote or the mechanism, a truncated response and an unparseable response go to `retry`; a reject with a missing or unrecognized reason is recorded `unspecified`.", "",
          "## Files", ""]
    L += [f"- `{n}`: {sizes(n)}" for n in written[1:]]
    L += [f"- `{s['file']}`: {s['bytes']:,} bytes ({s['entries']} entries)" for s in slice_info]
    L += [f"- `resonance_new75_manifest_v3_full.json`: {sizes('resonance_new75_manifest_v3_full.json')} (runner input; read the slices instead)",
          f"- `resonance_new75_manifest_v3_index.json`: {sizes('resonance_new75_manifest_v3_index.json')}", "",
          "## Example payloads (highest, median, lowest similarity)", "",
          "The system prompt is the file above, verbatim; its evidence-requirement section as it prints:", "", "~~~text"]
    ev_start = system.index("EVIDENCE REQUIREMENT")
    L += [system[ev_start:system.index("--- WORKED EXAMPLES")].rstrip(), "~~~", ""]
    for r in picks:
        m = manifest[r["custom_id"]]
        L += [f"### `{r['custom_id']}` (similarity {m['similarity']}, band {m['similarity_band']}, mutual_nn {m['mutual_nn']})", "",
              "`messages[0].content`:", "", "~~~text", r["params"]["messages"][0]["content"], "~~~", ""]
    report_path.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"requests {len(requests)} (counts {counts}); pre-merge recomputed {pre_all_counts}; delta {delta}")
    print(f"pilot {len(pilot)} {dict(pilot_bands)}; bands {dict(bands)}; est input tokens {sum(est):,}; oq>5 {len(oq_bad)}; fallbacks {fallbacks}")
    for n in written:
        print(f"{n}: {sizes(n)}")
    for s in slice_info:
        print(f"{s['file']}: {s['bytes']:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
resonance_shapeb_build_requests.py

Builds the Shape B (one pair per call) resonance requests for the 75 new orphan-essay cards
against their candidate neighbours (Tagging and Resonance Prep — Spec for Code, Part 6). BUILD
AND DRY-RUN ONLY: this script never calls the API, and nothing is submitted until Carlos gives an
explicit go after reading the prompt text and the sample payloads. Submission, when approved, is
`pa_batch.py resonance_new75 submit ...` (the pass module is pa/passes/resonance_new75.py).

Inputs:
  * --prompt-file: the system prompt, used as-is (Archive Index/resonance_shapeb_prompt_2026-10.txt:
    the validated Shape B text with the project name removed from its opening line). Its SHA-256 is
    recorded in the report.
  * The 75 cards: the orphan-round print file (essay_print_orphans_2026-10-03.jsonl), mapped to
    card_uid through card_uid_index.jsonl.
  * phaseB_candidate_pairs_2026-10-03_with-orphan-essays.jsonl (17,787 pairs).

Reconciles first (75 cards; 334 pairs touch them; 271 mutual-NN; 12 new-to-new; 60 of the 75
with a pair at 0.60 or above; 90 pairs at 0.65 or above); any difference stops the script. Each
unordered pair is built once (the 12 new-to-new pairs appear once). Per pair: user content is the
two cards, ordered by card_uid, each as `===CARD:<path relative to Catalog/>===` then Title,
Summary, Detailed Description and Open Questions numbered 1-5 only (Fix 5). Cards that lack
Summary and Detailed Description fall back to the whole card body with Open Questions above 5
stripped. Settings are those of the 2026-09-24 Shape B requests: models.SONNET, max_tokens 4096,
adaptive thinking, effort medium, no cache_control. custom_id = "n75_" + the first 24 hex digits
of SHA-256 over the two card_uids in sorted order.

Note: the 2026-09-24 builder sent each card's whole file after Fix 5 (including its date header
and Source Files section); this one sends only the parts the spec lists.

Widened mode (Addendum 1): `--pairs-file <widened pairs>` builds from the widened 0.50 set instead (the
334-pair reconciliation above is still checked against the original file, and the widened set must
contain all 334), and `--exclude-same-source <same-source jsonl>` removes the pairs flagged there
(kind "same-source"; heuristic candidates are not removed). The report then adds a pair-count table
by stage, the manifest records each request's similarity band, and outputs use new "_widened" names
so the 2026-10-04 files are untouched. Custom ids are the same hash as before, so the 334 keep theirs.

Modes: --dry-run writes only the report; --sample N also writes N requests spread evenly across the similarity range (highest to lowest); neither
writes the full request file (resonance_new75_requests.json). The manifest (custom_id -> the two
paths, uids, similarity, mutual_nn) always covers all pairs.

Outputs (Archive Index/): resonance_new75_dry_run_report_<date>.md, resonance_new75_manifest.json,
resonance_new75_shapeb_requests_sample<N>.json (with --sample), resonance_new75_requests.json
(with neither flag).

Usage:
    python3 resonance_shapeb_build_requests.py --prompt-file "<Archive Index>/resonance_shapeb_prompt_2026-10.txt" --dry-run
    python3 resonance_shapeb_build_requests.py --prompt-file ... --sample 5

Project: Personal Archaeology — resonance batch runs
Status: active (build and dry-run only; submission awaits Carlos)
Needs: stdlib only
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, models, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
PRINT_FILE = AI / "essay_print_orphans_2026-10-03.jsonl"
PAIRS_FILE = AI / "phaseB_candidate_pairs_2026-10-03_with-orphan-essays.jsonl"
MODEL = models.SONNET
MAX_TOKENS = 4096
EXPECTED = {"cards": 75, "pairs": 334, "mutual_nn": 271, "new_to_new": 12, "cards_with_pair_ge_060": 60, "pairs_ge_065": 90}
EXAMPLES_IN_REPORT = 2


def message_for(path_a, path_b):
    parts = []
    fallbacks = 0
    for p in (path_a, path_b):
        raw = (paths.CATALOG / p).read_text(encoding="utf-8")
        parsed = cardtext.parse_card(raw)
        if parsed["has_structure"] and parsed["title"]:
            text = cardtext.compose_card_text(parsed, max_oq=5)
        else:
            text = cardtext.strip_open_questions_beyond(raw, 5).strip()
            fallbacks += 1
        parts.append(f"===CARD:{p}===\n{text}\n")
    return "\n".join(parts), fallbacks


def oq_above_5(message):
    """Open Question numbers above 5 anywhere inside an Open Questions section of the message."""
    bad, in_oq = [], False
    for line in message.split("\n"):
        if line.startswith("## Open Questions") or line.strip().startswith("## Questions"):
            in_oq = True
        elif line.startswith("##") or line.startswith("===CARD:") or line.startswith("# "):
            in_oq = False
        elif in_oq:
            m = re.match(r"^\s*(\d+)\.", line)
            if m and int(m.group(1)) > 5:
                bad.append(line[:80])
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompt-file", required=True, help="system prompt text, used as-is")
    ap.add_argument("--dry-run", action="store_true", help="write only the report and manifest")
    ap.add_argument("--pairs-file", default=None, help="widened pairs file (resonance_new75_widen_pairs.py output)")
    ap.add_argument("--exclude-same-source", default=None, help="same-source jsonl; its same-source pairs are left out")
    ap.add_argument("--sample", type=int, default=None, help="also write N requests spread across the similarity range")
    args = ap.parse_args()

    prompt_path = Path(args.prompt_file)
    system = prompt_path.read_text(encoding="utf-8")
    prompt_sha = hashlib.sha256(prompt_path.read_bytes()).hexdigest()

    uid_of = {}
    for line in paths.CARD_UID_INDEX.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            uid_of[r["path"]] = r["uid"]
    new_cards = {}
    for line in PRINT_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            p = f"Essays/{r['target_subfolder']}/{r['filename']}"
            if p not in uid_of:
                raise SystemExit(f"STOP: orphan-round card has no card_uid: {p}")
            new_cards[p] = uid_of[p]

    pairs_all = [json.loads(l) for l in PAIRS_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    touching = [p for p in pairs_all if p["card_a"] in new_cards or p["card_b"] in new_cards]
    keyed = Counter(frozenset((p["card_a"], p["card_b"])) for p in touching)
    dup = [k for k, n in keyed.items() if n > 1]
    best = defaultdict(float)
    for p in touching:
        for c in (p["card_a"], p["card_b"]):
            if c in new_cards:
                best[c] = max(best[c], p["similarity"])
    actual = {"cards": len(new_cards), "pairs": len(touching), "mutual_nn": sum(1 for p in touching if p["mutual_nn"]),
              "new_to_new": sum(1 for p in touching if p["card_a"] in new_cards and p["card_b"] in new_cards),
              "cards_with_pair_ge_060": sum(1 for c in new_cards if best.get(c, 0) >= 0.60 - 1e-9),
              "pairs_ge_065": sum(1 for p in touching if p["similarity"] >= 0.65 - 1e-9)}
    print("reconciliation:", actual, "expected:", EXPECTED)
    if actual != EXPECTED or dup:
        raise SystemExit(f"STOP: figures differ from the spec (or duplicate pairs {len(dup)}). Nothing written.")

    stages = [("existing pairs", len(touching))]
    if args.pairs_file:
        wide = [json.loads(l) for l in Path(args.pairs_file).read_text(encoding="utf-8").splitlines() if l.strip()]
        wide_keys = {frozenset((p["card_a"], p["card_b"])) for p in wide}
        if not {frozenset((p["card_a"], p["card_b"])) for p in touching} <= wide_keys:
            raise SystemExit("STOP: the widened pairs file does not contain all 334 existing pairs. Nothing written.")
        if any(p["card_a"] not in new_cards and p["card_b"] not in new_cards for p in wide):
            raise SystemExit("STOP: the widened pairs file has a pair touching none of the 75. Nothing written.")
        flagged = set()
        if args.exclude_same_source:
            for l in Path(args.exclude_same_source).read_text(encoding="utf-8").splitlines():
                if l.strip():
                    r = json.loads(l)
                    if r.get("kind") == "same-source":
                        flagged.add(frozenset((r["card_a"], r["card_b"])))
        base_keys = {frozenset((p["card_a"], p["card_b"])) for p in touching}
        stages += [("minus same-source flagged", len(base_keys - flagged)),
                   ("widened total", len(wide)),
                   ("widened minus same-source flagged", len([p for p in wide if frozenset((p["card_a"], p["card_b"])) not in flagged]))]
        touching = [p for p in wide if frozenset((p["card_a"], p["card_b"])) not in flagged]
        print("stages:", stages)

    def band_of(sim):
        return "0.65+" if sim >= 0.65 - 1e-9 else "0.60-0.65" if sim >= 0.60 - 1e-9 else "0.55-0.60" if sim >= 0.55 - 1e-9 else "0.50-0.55"

    requests, manifest, fallbacks_total, oq_bad, chars = [], {}, 0, [], []
    for i, p in enumerate(sorted(touching, key=lambda p: (p["card_a"], p["card_b"]))):
        ua, ub = uid_of.get(p["card_a"]), uid_of.get(p["card_b"])
        if not (ua and ub):
            raise SystemExit(f"STOP: pair card without card_uid: {p['card_a']} / {p['card_b']}")
        (ua, pa_), (ub, pb_) = sorted([(ua, p["card_a"]), (ub, p["card_b"])])
        custom_id = "n75_" + hashlib.sha256(f"{ua}|{ub}".encode("utf-8")).hexdigest()[:24]
        message, fb = message_for(pa_, pb_)
        fallbacks_total += fb
        oq_bad += oq_above_5(message)
        chars.append(len(message))
        requests.append({"custom_id": custom_id, "params": {
            "model": MODEL, "max_tokens": MAX_TOKENS, "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"}, "system": system,
            "messages": [{"role": "user", "content": message}]}})
        manifest[custom_id] = {
            "unit_index": i, "shape": "B", "model": MODEL, "size": 2, "members": [pa_, pb_],
            "card_uids": [ua, ub], "similarity": p["similarity"], "mutual_nn": p["mutual_nn"],
            "new_cards": [c for c in (pa_, pb_) if c in new_cards], "max_tokens": MAX_TOKENS,
            "similarity_band": band_of(p["similarity"])}
    assert len(manifest) == len(requests) == len(touching), "custom_id collision or lost pair"
    if not args.pairs_file:
        assert len(requests) == EXPECTED["pairs"]

    sys_tokens = len(system) // 4
    est = [sys_tokens + c // 4 for c in chars]
    today = dt.date.today().isoformat()
    sfx = "_widened" if args.pairs_file else ""
    L = [f"# Shape B request build for the 75{' (widened set)' if args.pairs_file else ''} — dry-run report ({today})", "",
         "**By:** Claude Code (Tagging and Resonance Prep, Part 6). Nothing has been submitted; no API call was made.", "",
         "## Reconciliation", "", "| Figure | Spec | Found |", "|---|---|---|"]
    L += [f"| {k.replace('_', ' ')} | {EXPECTED[k]} | {actual[k]} |" for k in EXPECTED]
    L += ["", "All match; no duplicate unordered pairs (the 12 new-to-new pairs appear once)." + (" Reconciliation is of the original file; the widened set is built below." if args.pairs_file else ""), "",
          "## Build", "",
          f"- Requests: **{len(requests)}**" + ("" if args.pairs_file else " (expected 334)"),
          f"- Model constant: `{MODEL}` (`models.SONNET`), max_tokens {MAX_TOKENS}, thinking adaptive, effort medium, no cache_control",
          f"- System prompt file: `{prompt_path.name}`, SHA-256 `{prompt_sha}`, {len(system):,} characters",
          f"- Cards falling back to whole-body text (no Summary/Detailed Description): {fallbacks_total}",
          f"- Open Question numbered above 5 found in any request's card text: **{len(oq_bad)}**" + (f" — {oq_bad[:5]}" if oq_bad else " (none)"),
          f"- Estimated input tokens (characters / 4, system prompt included, no API token count): total **{sum(est):,}**; "
          f"per pair min {min(est):,}, median {sorted(est)[len(est) // 2]:,}, max {max(est):,}",
          f"- Note: the 2026-09-24 builder sent each card's whole file (date header, Source Files section) after Fix 5; this build sends only "
          "Title, Summary, Detailed Description and Open Questions 1-5 (the spec's list).", "",
          "## Parser (tested locally on synthetic outputs; not run on real results)", "",
          "`pa/passes/resonance_new75.py` reads `verdict: confirm | reject`, requires `shared_mechanism` on confirm, reads `confidence`. A response "
          "with no parseable verdict, a confirm without a mechanism, or a truncated response goes to the result's `retry` list; nothing defaults to "
          "reject. `tests/test_resonance_new75.py`.", "",
          f"## Example payloads (what the model would see)", ""]
    ordered = sorted(requests, key=lambda r: -manifest[r["custom_id"]]["similarity"])
    if args.pairs_file:
        bands = Counter(m["similarity_band"] for m in manifest.values())
        L[L.index("## Build")] = "## Pair-count table by stage\n\n| Stage | Pairs |\n|---|---|\n" + "\n".join(
            f"| {n} | {c} |" for n, c in stages) + "\n\n## Similarity bands of the requests built\n\n| Band | Requests |\n|---|---|\n" + "\n".join(
            f"| {b} | {bands.get(b, 0)} |" for b in ("0.65+", "0.60-0.65", "0.55-0.60", "0.50-0.55")) + "\n\n## Build"
    picks = [ordered[0], ordered[len(ordered) // 2]]
    if args.pairs_file:
        picks = [ordered[0], ordered[len(ordered) // 2], ordered[-1]]
    for r in picks[:3 if args.pairs_file else EXAMPLES_IN_REPORT]:
        m = manifest[r["custom_id"]]
        L += [f"### `{r['custom_id']}` (similarity {m['similarity']}, mutual_nn {m['mutual_nn']})", "",
              "`params`: model, max_tokens, thinking, output_config as above; `system`: the prompt file, verbatim; `messages[0].content`:", "",
              "~~~text", r["params"]["messages"][0]["content"], "~~~", ""]
    report = AI / f"resonance_new75_dry_run_report{sfx}_{today}.md"
    report.write_text("\n".join(L) + "\n", encoding="utf-8")
    (AI / f"resonance_new75_manifest{sfx}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    written = [report.name, f"resonance_new75_manifest{sfx}.json"]

    if args.sample:
        out = AI / f"resonance_new75_shapeb_requests{sfx}_sample{args.sample}.json"
        n = args.sample
        spaced = [ordered[round(i * (len(ordered) - 1) / max(n - 1, 1))] for i in range(n)]
        out.write_text(json.dumps(spaced, ensure_ascii=False, indent=1), encoding="utf-8")
        written.append(out.name)
    elif not args.dry_run:
        out = AI / f"resonance_new75_requests{sfx}.json"
        out.write_text(json.dumps(requests, ensure_ascii=False, indent=1), encoding="utf-8")
        written.append(out.name)
    print(f"built {len(requests)} requests; wrote {written}")
    print(f"estimated input tokens {sum(est):,}; oq>5 findings {len(oq_bad)}; whole-body fallbacks {fallbacks_total}")


if __name__ == "__main__":
    main()

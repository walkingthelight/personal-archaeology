#!/usr/bin/env python3
"""
model_selection_test.py

Implements the spec in:
  _Personal Archaeology/Briefs and Documentation/Model Selection Test — Sonnet vs Opus.md

Quick-scoped Sonnet 5 vs Opus 5 resonance-judgment test using Batch 1's
36-card ground truth (essay_step2_review.jsonl). Direct API calls (not
Batch API), one call per anchor per model.

TWO ISSUES FOUND WHILE BUILDING THIS, BOTH HANDLED BELOW (see Carlos/Desktop
sign-off 2026-09-05):

1. DATA LEAKAGE: 29 of 34 confirmed cross-references have the target card's
   title already written verbatim into the anchor's own card text, because
   Desktop's manual review wrote confirmed connections back as an extra
   numbered item appended after the standard 5 Open Questions. Every card in
   this archive has exactly 5 canonical Open Questions by convention (see
   the drafting scripts) -- any item numbered beyond 5 is always a later
   write-back annotation, never organic content. `strip_extra_open_questions`
   removes these from every card (anchor AND candidate) before it reaches
   the model. Verified: removes all 34 known leaks, zero false positives.

2. RECALL CEILING: 20 of the 34 confirmed cross-references are not in the
   anchor's candidate pool at all (per phaseB_candidates_pairs_v1_deprecated
   .jsonl's 0.55/top-15 cut) -- Desktop's manual review found many
   connections by means other than the embedding-similarity candidate list.
   This means recall against the FULL 34-link ground truth is structurally
   capped at ~41% (14/34) for ANY model, regardless of judgment quality --
   not a model-selection signal. Scored two ways: recall_vs_full_ground_truth
   (the capped, less meaningful number) and recall_within_candidate_pool
   (TP / confirmed-targets-that-were-actually-offered-as-candidates -- the
   real measure of judgment quality). Report the second, not the first.

Usage:
    python3 model_selection_test.py --dry-run
    python3 model_selection_test.py --sample 3     # first 3 anchors only, both models
    python3 model_selection_test.py                # full 36-anchor run, both models

Project: Personal Archaeology — Phase A support
Status: done (one-shot, executed)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""

import argparse
import datetime as dt
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

MAX_WORKERS = 6

WORKING_FOLDER = Path("/Users/carlosdeleon/_Claude Working Folder")
ARCHIVE = WORKING_FOLDER / "_Personal Archaeology" / "Archive"
IDEAS_BASE = ARCHIVE / "Catalog"
JTI = ARCHIVE / "Archive Index"

GROUND_TRUTH_PATH = JTI / "essay_step2_review.jsonl"
PAIRS_PATH = JTI / "phaseB_candidates_pairs_v1_deprecated.jsonl"
RESULTS_OUT_PATH = JTI / "model_selection_test_results.json"

MODELS = {
    "sonnet": {"model": models.SONNET, "output_config": {"effort": "medium"}},
    "opus": {"model": models.OPUS_5, "output_config": None},
}
MAX_TOKENS = 16000
CALL_TIMEOUT_SECONDS = 300

SYSTEM_PROMPT = """You are testing for genuine resonance between two entries in Carlos's personal creative archive, "Just The Ideas" — one anchor card and a list of candidate cards flagged as similar by an embedding search.

THE STANDARD: resonance means the anchor and a candidate express the same specific claim or mechanism, not just the same general topic or vocabulary. Two pieces that both mention grief are not resonant. Two pieces that independently arrive at the same specific claim about how grief works — in different contexts, sharing no vocabulary — are.

BE SKEPTICAL BY DEFAULT. Based on prior manual review of comparable material, the large majority of embedding-flagged candidates turn out NOT to be genuine resonance — most share a topic or a mood, not a mechanism. Reject unless the shared mechanism is specific and you could state it as a single clear sentence that names what both pieces actually claim, not just what they're both "about."

--- WORKED EXAMPLES (invented for calibration only — not drawn from the real archive) ---

Example A — CONFIRM:
Anchor: an essay about learning to say no without over-explaining, prompted by watching a friend give a clean, unqualified "no" at a family gathering.
Candidate: an essay about realizing a therapist's silence was itself a kind of refusal — that filling the silence with justification would have undone it.
Both independently arrive at the same specific claim: that explaining a refusal surrenders the power of the refusal itself. Different occasions, no shared vocabulary, same mechanism.
===VERDICT:example_a===
verdict: confirm
shared_mechanism: Both argue that explaining or justifying a refusal undoes its power — the refusal only holds if it's left unexplained.
confidence: high

Example B — REJECT (topical overlap only):
Anchor: an essay about quitting a competitive rec-league softball team after realizing winning had stopped mattering.
Candidate: an essay about watching a professional baseball game and reflecting on ticket prices pricing out working-class fans.
Both are "about sports," but make no shared claim — one is about motivation and meaning, the other about economic access. Reject despite the topical overlap.
===VERDICT:example_b===
verdict: reject
shared_mechanism: n/a
confidence: high

--- END WORKED EXAMPLES ---

INPUT: you will receive one ANCHOR card (Title, Summary, Detailed Description, Open Questions) followed by a list of CANDIDATE cards in the same format, each tagged with a ===CANDIDATE:<id>=== marker.

TASK: judge each candidate independently against the anchor. Do not let one candidate's verdict influence another's. Do not assume candidates are related to each other, only to the anchor.

OUTPUT FORMAT: plain text only, no JSON, no markdown formatting, no commentary outside this structure. One block per candidate, using the exact candidate id given:

===VERDICT:<candidate_id>===
verdict: confirm | reject
shared_mechanism: <one sentence naming the specific shared claim/mechanism — required if confirm, write "n/a" if reject>
confidence: high | medium | low

After every candidate has a block, add exactly one completion block:

===COMPLETION===
candidates_judged: <count>
confirmed: <count>
rejected: <count>

Produce a verdict block for every candidate id given below — do not skip any, do not add candidates not given to you."""


# --------------------------------------------------------------------------
# Title <-> path resolution
# --------------------------------------------------------------------------
def normalize_title(s):
    s = s.lower()
    s = re.sub(r"[-_]", " ", s)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_title_index():
    idx = {}
    for sub in ("Essays", "Fiction"):
        for p in (IDEAS_BASE / sub).rglob("*.md"):
            idx.setdefault(normalize_title(p.stem), []).append(p)
    return idx


def resolve_title(title, idx):
    """Returns (path or None, ambiguous_matches or None)."""
    matches = idx.get(normalize_title(title), [])
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        return None, matches
    return None, None


def strip_post_id_suffix(title):
    return re.sub(r"\s*\(post_id\s+\d+[^)]*\)\s*$", "", title).strip()


# --------------------------------------------------------------------------
# Card text cleaning (removes write-back leak per module docstring)
# --------------------------------------------------------------------------
def strip_extra_open_questions(text):
    lines = text.split("\n")
    out = []
    in_oq = False
    for line in lines:
        if line.strip().startswith("## Open Questions"):
            in_oq = True
            out.append(line)
            continue
        if in_oq:
            m = re.match(r"^\s*(\d+)\.", line)
            if m and int(m.group(1)) > 5:
                continue
        out.append(line)
    return "\n".join(out)


def load_clean_card(path):
    return strip_extra_open_questions(path.read_text(encoding="utf-8")).strip()


# --------------------------------------------------------------------------
# Candidate pool (from the preserved pair-based file)
# --------------------------------------------------------------------------
def build_candidate_pool():
    pool = {}
    with PAIRS_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            pool.setdefault(r["card_a"], set()).add(r["card_b"])
            pool.setdefault(r["card_b"], set()).add(r["card_a"])
    return pool


# --------------------------------------------------------------------------
# Build the anchor population
# --------------------------------------------------------------------------
def build_anchors(idx, candidate_pool):
    with GROUND_TRUTH_PATH.open(encoding="utf-8") as f:
        ground_truth = [json.loads(line) for line in f if line.strip()]

    anchors = []
    unresolved_anchor_titles = []

    for record in ground_truth:
        path, ambiguous = resolve_title(record["title"], idx)
        if path is None:
            unresolved_anchor_titles.append({"title": record["title"], "ambiguous_matches": [str(p) for p in (ambiguous or [])]})
            continue

        anchor_rel = str(path.relative_to(IDEAS_BASE))
        pool = sorted(candidate_pool.get(anchor_rel, set()))

        confirmed_targets_resolved = []
        confirmed_targets_unresolved = []
        for cr in record.get("cross_references") or []:
            target_title = strip_post_id_suffix(cr["target"])
            target_path, target_ambiguous = resolve_title(target_title, idx)
            if target_path is None:
                confirmed_targets_unresolved.append({"target": cr["target"], "ambiguous_matches": [str(p) for p in (target_ambiguous or [])]})
                continue
            confirmed_targets_resolved.append(str(target_path.relative_to(IDEAS_BASE)))

        confirmed_in_pool = [t for t in confirmed_targets_resolved if t in set(pool)]
        confirmed_not_in_pool = [t for t in confirmed_targets_resolved if t not in set(pool)]

        anchors.append({
            "title": record["title"],
            "path": anchor_rel,
            "candidates": pool,
            "confirmed_targets_resolved": confirmed_targets_resolved,
            "confirmed_targets_unresolved": confirmed_targets_unresolved,
            "confirmed_in_pool": confirmed_in_pool,
            "confirmed_not_in_pool": confirmed_not_in_pool,
        })

    return anchors, unresolved_anchor_titles


# --------------------------------------------------------------------------
# Prompt construction
# --------------------------------------------------------------------------
def build_user_message(anchor_path, candidate_paths):
    anchor_text = load_clean_card(IDEAS_BASE / anchor_path)
    parts = [f"ANCHOR:\n{anchor_text}\n"]

    cand_ids = {}
    for i, cpath in enumerate(candidate_paths):
        cid = f"c{i + 1:03d}"
        cand_ids[cid] = cpath
        cand_text = load_clean_card(IDEAS_BASE / cpath)
        parts.append(f"\n===CANDIDATE:{cid}===\n{cand_text}\n")

    parts.append(
        f"\nProduce a ===VERDICT:<candidate_id>=== block for each of these {len(cand_ids)} "
        f"candidate ids: {', '.join(cand_ids.keys())}. Then the ===COMPLETION=== block."
    )
    return "\n".join(parts), cand_ids


# --------------------------------------------------------------------------
# API call
# --------------------------------------------------------------------------
def call_model(client, model_key, user_message):
    cfg = MODELS[model_key]
    kwargs = dict(
        model=cfg["model"],
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )
    if cfg["output_config"] is not None:
        kwargs["output_config"] = cfg["output_config"]

    try:
        with client.with_options(timeout=CALL_TIMEOUT_SECONDS).messages.stream(**kwargs) as stream:
            response = stream.get_final_message()
    except anthropic.APITimeoutError:
        raise RuntimeError(f"Call aborted after {CALL_TIMEOUT_SECONDS}s (likely runaway thinking)")

    if response.stop_reason == "max_tokens":
        raise RuntimeError(f"Response truncated at max_tokens (usage={response.usage})")

    text_blocks = [b.text for b in response.content if b.type == "text"]
    if not text_blocks:
        raise RuntimeError(f"No text block in response (stop_reason={response.stop_reason})")
    return "\n".join(text_blocks).strip(), response.usage


# --------------------------------------------------------------------------
# Response parsing
# --------------------------------------------------------------------------
def parse_response(text, expected_ids):
    verdict_blocks = re.split(r"===VERDICT:(.*?)===", text)[1:]  # alternating [id, body, id, body, ...]
    verdicts = {}
    for i in range(0, len(verdict_blocks) - 1, 2):
        cid = verdict_blocks[i].strip()
        body = verdict_blocks[i + 1]
        v_match = re.search(r"verdict:\s*(confirm|reject)", body, re.IGNORECASE)
        sm_match = re.search(r"shared_mechanism:\s*(.*)", body)
        conf_match = re.search(r"confidence:\s*(high|medium|low)", body, re.IGNORECASE)
        verdicts[cid] = {
            "verdict": v_match.group(1).lower() if v_match else None,
            "shared_mechanism": sm_match.group(1).strip() if sm_match else None,
            "confidence": conf_match.group(1).lower() if conf_match else None,
        }

    completion_match = re.search(
        r"===COMPLETION===\s*\ncandidates_judged:\s*(\d+)\s*\nconfirmed:\s*(\d+)\s*\nrejected:\s*(\d+)",
        text,
    )
    completion = None
    if completion_match:
        completion = {
            "candidates_judged": int(completion_match.group(1)),
            "confirmed": int(completion_match.group(2)),
            "rejected": int(completion_match.group(3)),
        }

    missing = [cid for cid in expected_ids if cid not in verdicts or verdicts[cid]["verdict"] is None]
    return verdicts, completion, missing


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="build everything, print stats, call no API, write nothing")
    parser.add_argument("--sample", type=int, default=None, help="only the first N anchors (both models)")
    args = parser.parse_args()

    for p in (GROUND_TRUTH_PATH, PAIRS_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    t0 = time.time()

    print("Building title-to-path index ...")
    idx = build_title_index()
    print(f"  {len(idx):,} normalized titles indexed")

    print("Building candidate pool from the preserved pair-based file ...")
    candidate_pool = build_candidate_pool()

    print("Resolving Batch 1 ground truth (essay_step2_review.jsonl) ...")
    anchors, unresolved_anchor_titles = build_anchors(idx, candidate_pool)
    print(f"  {len(anchors)} anchors resolved, {len(unresolved_anchor_titles)} unresolved")
    if unresolved_anchor_titles:
        for u in unresolved_anchor_titles:
            print(f"    UNRESOLVED ANCHOR: {u}")

    total_candidates = sum(len(a["candidates"]) for a in anchors)
    total_confirmed_resolved = sum(len(a["confirmed_targets_resolved"]) for a in anchors)
    total_confirmed_in_pool = sum(len(a["confirmed_in_pool"]) for a in anchors)
    total_confirmed_not_in_pool = sum(len(a["confirmed_not_in_pool"]) for a in anchors)
    total_confirmed_unresolved = sum(len(a["confirmed_targets_unresolved"]) for a in anchors)

    print(f"\n  total candidate judgments (per model): {total_candidates:,}")
    print(f"  total confirmed cross-references (resolved): {total_confirmed_resolved}")
    print(f"    in candidate pool (scorable):     {total_confirmed_in_pool}")
    print(f"    NOT in candidate pool (unscorable, recall ceiling): {total_confirmed_not_in_pool}")
    print(f"    unresolved target titles: {total_confirmed_unresolved}")

    if args.sample:
        anchors = anchors[: args.sample]
        print(f"\n--sample {args.sample}: restricting to first {len(anchors)} anchors")

    if args.dry_run:
        print("\n[dry-run] would call both models for each anchor above. No API calls made, no file written.")
        return

    client = anthropic.Anthropic()
    all_judgments = []  # per (model, anchor, candidate) record
    call_log = []

    # Pre-build every (anchor, model) job up front so calls can run concurrently.
    jobs = []
    for anchor in anchors:
        if not anchor["candidates"]:
            print(f"  {anchor['title']}: no candidates in pool -- skipping (nothing to judge)")
            continue
        user_message, cand_ids = build_user_message(anchor["path"], anchor["candidates"])
        for model_key in ("sonnet", "opus"):
            jobs.append({
                "anchor": anchor, "model_key": model_key,
                "user_message": user_message, "cand_ids": cand_ids,
            })

    print(f"\nDispatching {len(jobs)} calls across {MAX_WORKERS} workers "
          f"({len(anchors)} anchors x 2 models) ...")

    def run_job(job):
        response_text, usage = call_model(client, job["model_key"], job["user_message"])
        return job, response_text, usage

    completed = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(run_job, job): job for job in jobs}
        for future in as_completed(futures):
            job = futures[future]
            anchor, model_key, cand_ids = job["anchor"], job["model_key"], job["cand_ids"]
            confirmed_set = set(anchor["confirmed_in_pool"])
            completed += 1
            prefix = f"[{completed}/{len(jobs)}] {anchor['title']!r} / {model_key}"

            try:
                _, response_text, usage = future.result()
            except RuntimeError as e:
                print(f"{prefix}: ERROR -- {e}")
                call_log.append({"anchor": anchor["title"], "model": model_key, "error": str(e)})
                continue

            verdicts, completion, missing = parse_response(response_text, cand_ids.keys())
            print(f"{prefix}: judged {len(verdicts)}/{len(cand_ids)}, "
                  f"missing={len(missing)}, tokens in={usage.input_tokens} out={usage.output_tokens}")
            if missing:
                print(f"    WARNING: missing verdicts for {missing}")
            if completion and completion["candidates_judged"] != len(cand_ids):
                print(f"    WARNING: completion block says {completion['candidates_judged']} judged, "
                      f"expected {len(cand_ids)}")

            call_log.append({
                "anchor": anchor["title"], "model": model_key,
                "candidates_sent": len(cand_ids), "candidates_judged": len(verdicts),
                "missing": missing, "completion": completion,
                "usage": {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
            })

            for cid, cpath in cand_ids.items():
                v = verdicts.get(cid, {"verdict": None, "shared_mechanism": None, "confidence": None})
                all_judgments.append({
                    "anchor": anchor["title"],
                    "anchor_path": anchor["path"],
                    "model": model_key,
                    "candidate_path": cpath,
                    "ground_truth": "confirm" if cpath in confirmed_set else "reject",
                    "model_verdict": v["verdict"],
                    "shared_mechanism": v["shared_mechanism"],
                    "confidence": v["confidence"],
                })

    runtime = time.time() - t0

    # ---- scoring -------------------------------------------------------
    per_model = {}
    for model_key in ("sonnet", "opus"):
        rows = [j for j in all_judgments if j["model"] == model_key and j["model_verdict"] is not None]
        tp = sum(1 for j in rows if j["ground_truth"] == "confirm" and j["model_verdict"] == "confirm")
        fp = sum(1 for j in rows if j["ground_truth"] == "reject" and j["model_verdict"] == "confirm")
        fn = sum(1 for j in rows if j["ground_truth"] == "confirm" and j["model_verdict"] == "reject")
        tn = sum(1 for j in rows if j["ground_truth"] == "reject" and j["model_verdict"] == "reject")
        precision = tp / (tp + fp) if (tp + fp) else None
        recall_within_pool = tp / (tp + fn) if (tp + fn) else None
        recall_vs_full_ground_truth = tp / total_confirmed_resolved if total_confirmed_resolved else None

        per_model[model_key] = {
            "candidates_judged": len(rows),
            "true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn,
            "precision": precision,
            "recall_within_candidate_pool": recall_within_pool,
            "recall_vs_full_ground_truth_CEILING_CAPPED": recall_vs_full_ground_truth,
        }
        print(f"\n=== {model_key} ===")
        print(f"  precision: {precision}")
        print(f"  recall (within candidate pool, the real signal): {recall_within_pool}")
        print(f"  recall (vs full 34-link ground truth, ceiling-capped at "
              f"{total_confirmed_in_pool}/{total_confirmed_resolved}): {recall_vs_full_ground_truth}")

    # ---- disagreements ---------------------------------------------------
    by_key = {}
    for j in all_judgments:
        key = (j["anchor_path"], j["candidate_path"])
        by_key.setdefault(key, {})[j["model"]] = j

    disagreements = []
    for key, models in by_key.items():
        if "sonnet" in models and "opus" in models:
            if models["sonnet"]["model_verdict"] != models["opus"]["model_verdict"]:
                disagreements.append({
                    "anchor": models["sonnet"]["anchor"],
                    "candidate_path": key[1],
                    "ground_truth": models["sonnet"]["ground_truth"],
                    "sonnet_verdict": models["sonnet"]["model_verdict"],
                    "opus_verdict": models["opus"]["model_verdict"],
                })

    print(f"\nDisagreements: {len(disagreements)}")

    results = {
        "meta": {
            "script": "model_selection_test.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Model Selection Test — Sonnet vs Opus.md",
            "anchors_resolved": len(anchors),
            "unresolved_anchor_titles": unresolved_anchor_titles,
            "total_candidate_judgments_per_model": total_candidates,
            "total_confirmed_cross_references_resolved": total_confirmed_resolved,
            "total_confirmed_in_candidate_pool": total_confirmed_in_pool,
            "total_confirmed_not_in_candidate_pool": total_confirmed_not_in_pool,
            "leak_fix_note": "Open Questions numbered beyond 5 stripped from every card shown to the model "
                              "(write-back annotations from prior manual review); verified to remove all known leaks.",
            "recall_ceiling_note": f"{total_confirmed_not_in_pool} of {total_confirmed_resolved} confirmed "
                                    f"cross-references are not in the 0.55/top-15 candidate pool at all -- "
                                    f"recall_vs_full_ground_truth is capped at "
                                    f"{total_confirmed_in_pool}/{total_confirmed_resolved} for any model. "
                                    f"recall_within_candidate_pool is the real judgment-quality signal.",
            "runtime_seconds": round(runtime, 1),
        },
        "per_model": per_model,
        "call_log": call_log,
        "judgments": all_judgments,
        "disagreements": disagreements,
    }

    with RESULTS_OUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nWrote {RESULTS_OUT_PATH}")
    print(f"Total runtime: {runtime:.1f}s")


if __name__ == "__main__":
    main()

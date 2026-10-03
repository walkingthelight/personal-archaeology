"""Resonance review parsers: how the model's `===LINK===` / `===VERDICT:n===` answers are read.

The three resonance batch passes (production, small/medium rerun, large-unit rerun) were written
at different times and reached *different rules* for the same blocks. They are kept as named
variants, not merged, because merging would silently change what counts as a problem:

  parse_shape_a            original production pass — cluster review. A wrong `cards_considered`
                           is only a NOTE (proven unreliable: the model miscounts how many cards
                           it read, worse on bigger clusters, even with 64,000 max_tokens); a
                           `links_confirmed` that disagrees with the actual ===LINK=== count IS a
                           problem (truncation signal).
  parse_shape_b            original production pass — one pre-identified pair, confirm/reject.
  parse_shape_a_members    small/medium rerun (2026-09-24) — cluster review. STRICTER: a wrong
                           `cards_considered` IS a problem (contradicts the note above), links
                           lacking card_a/card_b are dropped, and every link's cards must be
                           members of the unit.
  parse_shape_b_links      small/medium rerun — pair review returned in the same links shape.
  parse_shape_c            large-unit rerun — many pair verdicts per call (===VERDICT:n===).
  parse_shape_c_counted    the large-unit scaffold TEST (an experiment) — same, plus cross-checks of the
                           model's pairs_confirmed / pairs_reviewed against the verdict blocks it wrote.

If these are ever reconciled, that is a decision about the review rules, not a cleanup.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import re

from pa.batch.blocks import (
    COMPLETION_CARDS_RE, COMPLETION_PAIRS_RE, CONFIDENCE_RE, LINK_BLOCK_RE, MECHANISM_RE,
    VERDICT_BLOCK_RE, VERDICT_RE, find_choice, find_value, parse_completion,
)

SHAPE_A_TYPES = {
    "main_partition_cluster", "giant_subcluster_small_medium",
    "giant_residual_theme_batch", "tier2_secondary_cluster", "tag_motif_cluster",
}
SHAPE_B_TYPES = {"tier3_micro_cluster"}


# ---------------------------------------------------------------- original production pass

def parse_shape_a(text, unit_size):
    link_blocks = LINK_BLOCK_RE.findall(text)
    links = []
    for block in link_blocks:
        a = re.search(r"card_a:\s*(.+)", block)
        b = re.search(r"card_b:\s*(.+)", block)
        sm = re.search(r"shared_mechanism:\s*(.+)", block)
        conf = re.search(r"confidence:\s*(high|medium|low)", block, re.IGNORECASE)
        links.append({
            "card_a": a.group(1).strip() if a else None,
            "card_b": b.group(1).strip() if b else None,
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        })

    completion = parse_completion(COMPLETION_CARDS_RE, "cards_considered", "links_confirmed", text)

    problems = []
    notes = []
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    else:
        # cards_considered is NEVER a reliable truncation signal, at any magnitude (see module
        # docstring); recorded as an informational note, never gates anything.
        diff = abs(completion["cards_considered"] - unit_size)
        if diff > 0:
            notes.append(f"cards_considered={completion['cards_considered']} vs unit size {unit_size} "
                         f"(off by {diff} -- known unreliable self-report, not treated as truncation)")
        if completion["links_confirmed"] != len(links):
            problems.append(f"links_confirmed={completion['links_confirmed']} != actual LINK blocks parsed ({len(links)}) -- Fix 4 check")
    for i, link in enumerate(links):
        if not link["card_a"] or not link["card_b"] or not link["shared_mechanism"]:
            problems.append(f"link #{i} missing a required field: {link}")

    return links, completion, problems, notes


def parse_shape_b(text):
    v = re.search(r"verdict:\s*(confirm|reject)", text, re.IGNORECASE)
    sm = re.search(r"shared_mechanism:\s*(.+)", text)
    conf = re.search(r"confidence:\s*(high|medium|low)", text, re.IGNORECASE)

    verdict = v.group(1).lower() if v else None
    record = {
        "verdict": verdict,
        "shared_mechanism": sm.group(1).strip() if sm else None,
        "confidence": conf.group(1).lower() if conf else None,
    }

    problems = []
    if verdict is None:
        problems.append("no verdict found -- likely truncated or malformed")
    elif verdict == "confirm" and not record["shared_mechanism"]:
        problems.append("verdict=confirm but shared_mechanism missing (required when confirming)")

    return record, problems


# ---------------------------------------------------------------- small/medium rerun

def parse_shape_a_members(text, unit_info):
    links = []
    for block in LINK_BLOCK_RE.findall(text):
        a = re.search(r"card_a:\s*(.+)", block)
        b = re.search(r"card_b:\s*(.+)", block)
        sm = re.search(r"shared_mechanism:\s*(.+)", block)
        conf = re.search(r"confidence:\s*(high|medium|low)", block, re.IGNORECASE)
        if not (a and b):
            continue
        links.append({
            "card_a": a.group(1).strip(), "card_b": b.group(1).strip(),
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        })

    completion = parse_completion(COMPLETION_CARDS_RE, "cards_considered", "links_confirmed", text)

    problems = []
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    elif completion["cards_considered"] != unit_info["size"]:
        problems.append(f"cards_considered={completion['cards_considered']} != unit size {unit_info['size']}")
    if completion is not None and completion["links_confirmed"] != len(links):
        problems.append(f"links_confirmed={completion['links_confirmed']} != {len(links)} parsed LINK blocks")
    for link in links:
        if link["card_a"] not in unit_info["members"] or link["card_b"] not in unit_info["members"]:
            problems.append(f"LINK references a card not in this unit's members: {link['card_a']} / {link['card_b']}")

    return links, completion, problems


def parse_shape_b_links(text, unit_info):
    v = VERDICT_RE.search(text)
    sm = MECHANISM_RE.search(text)
    conf = CONFIDENCE_RE.search(text)

    problems = []
    links = []
    if not v:
        problems.append("no parseable verdict found -- likely truncated or malformed")
        return links, None, problems

    verdict = v.group(1).lower()
    if verdict == "confirm":
        if not sm:
            problems.append("verdict=confirm but shared_mechanism missing")
        a, b = unit_info["members"]
        links.append({
            "card_a": a, "card_b": b,
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        })
    completion = {"cards_considered": 2, "links_confirmed": len(links)}
    return links, completion, problems


# ---------------------------------------------------------------- large-unit rerun

def parse_shape_c(text, expected_edge_count):
    blocks = VERDICT_BLOCK_RE.findall(text)
    verdicts = {}
    for n_str, block in blocks:
        n = int(n_str)
        verdicts[n] = {
            "verdict": find_choice(VERDICT_RE, block),
            "shared_mechanism": find_value(MECHANISM_RE, block),
            "confidence": find_choice(CONFIDENCE_RE, block),
        }

    completion = parse_completion(COMPLETION_PAIRS_RE, "pairs_reviewed", "pairs_confirmed", text)

    problems = []
    expected_indices = set(range(1, expected_edge_count + 1))
    got_indices = set(verdicts.keys())
    missing_indices = sorted(expected_indices - got_indices)
    extra_indices = sorted(got_indices - expected_indices)
    if missing_indices:
        problems.append(f"{len(missing_indices)} pair(s) never got a verdict block "
                        f"(missing indices, first 20): {missing_indices[:20]}")
    if extra_indices:
        problems.append(f"verdict blocks for out-of-range indices: {extra_indices[:20]}")
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    for n, v in verdicts.items():
        if v["verdict"] is None:
            problems.append(f"pair #{n} block present but no parseable verdict")
        elif v["verdict"] == "confirm" and not v["shared_mechanism"]:
            problems.append(f"pair #{n} verdict=confirm but shared_mechanism missing")

    return verdicts, completion, problems


# ---------------------------------------------------------------- large-unit scaffold test

def parse_shape_c_counted(text, expected_edge_count):
    blocks = VERDICT_BLOCK_RE.findall(text)
    verdicts = {}
    for n_str, block in blocks:
        n = int(n_str)
        v = re.search(r"verdict:\s*(confirm|reject)", block, re.IGNORECASE)
        sm = re.search(r"shared_mechanism:\s*(.+)", block)
        conf = re.search(r"confidence:\s*(high|medium|low)", block, re.IGNORECASE)
        verdicts[n] = {
            "verdict": v.group(1).lower() if v else None,
            "shared_mechanism": sm.group(1).strip() if sm else None,
            "confidence": conf.group(1).lower() if conf else None,
        }

    completion_match = COMPLETION_PAIRS_RE.search(text)
    completion = None
    if completion_match:
        completion = {
            "pairs_reviewed": int(completion_match.group(1)),
            "pairs_confirmed": int(completion_match.group(2)),
        }

    problems = []
    expected_indices = set(range(1, expected_edge_count + 1))
    got_indices = set(verdicts.keys())
    missing_indices = sorted(expected_indices - got_indices)
    extra_indices = sorted(got_indices - expected_indices)
    if missing_indices:
        problems.append(f"{len(missing_indices)} pair(s) never got a verdict block "
                         f"(missing indices, first 20): {missing_indices[:20]}")
    if extra_indices:
        problems.append(f"verdict blocks for out-of-range indices: {extra_indices[:20]}")
    if completion is None:
        problems.append("no completion block found -- likely truncated")
    else:
        actual_confirmed = sum(1 for v in verdicts.values() if v["verdict"] == "confirm")
        if completion["pairs_confirmed"] != actual_confirmed:
            problems.append(f"pairs_confirmed={completion['pairs_confirmed']} != actual confirm-verdict "
                             f"blocks parsed ({actual_confirmed})")
        if completion["pairs_reviewed"] != len(verdicts):
            problems.append(f"pairs_reviewed={completion['pairs_reviewed']} != actual VERDICT blocks parsed "
                             f"({len(verdicts)}) -- self-report mismatch, informational")
    for n, v in verdicts.items():
        if v["verdict"] is None:
            problems.append(f"pair #{n} block present but no parseable verdict")
        elif v["verdict"] == "confirm" and not v["shared_mechanism"]:
            problems.append(f"pair #{n} verdict=confirm but shared_mechanism missing")

    return verdicts, completion, problems

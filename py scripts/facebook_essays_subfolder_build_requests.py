#!/usr/bin/env python3
"""Builds Batch API requests for the Facebook Cataloguing Essay Subfolder
Classification pass, per §§2-5 of `Facebook Cataloguing — Essay Subfolder
Classification — Spec for Code.md`. System prompts (Call A and Call B,
distinct per §3) confirmed verbatim with Carlos before this file was
written (2026-09-20) -- do not edit the prompt text without a fresh
sign-off.

Two calls, one combined batch (§3): Call A (new Facebook essay drafts) asks
the full 11-way subfolder classification, with a conditional Self &
Psychology sub-label. Call B (existing Self & Psychology cards) skips the
subfolder question entirely -- that placement is a given -- and asks only
for a sub-label plus a rare, advisory misfile_flag. Both share the same
ten-term starting sub-label vocabulary (§4.1), seeded once, not grown live
mid-batch (§4.2's architectural fix -- a Batch API call has no visibility
into sibling calls in the same batch).

custom_id is call-prefixed ("callA_<uid>" / "callB_<uid>") so a single
combined batch can be submitted and later fetch/parse routes each result to
the right validation logic via the manifest's "call" field.

Usage:
    ./facebook_essays_subfolder_build_requests.py                    # test wave (default)
    ./facebook_essays_subfolder_build_requests.py --dry-run           # report counts, write nothing
    ./facebook_essays_subfolder_build_requests.py --call-a-population X --call-b-population Y  # full run

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: stdlib only
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

ARCHAEOLOGY = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology")
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_essays_subfolder"

DEFAULT_CALL_A_POPULATION = OUT_DIR / "test_wave_callA.jsonl"
DEFAULT_CALL_B_POPULATION = OUT_DIR / "test_wave_callB.jsonl"
DEFAULT_REQUESTS_PATH = OUT_DIR / "test_wave_requests.json"
DEFAULT_MANIFEST_PATH = OUT_DIR / "test_wave_manifest.json"

MODEL = models.SONNET
MAX_TOKENS = 2000  # generous for thinking + a one-sentence rationale; no draft body in this pass

SUBFOLDER_LIST_BLOCK = """- Family, Grief & Memory: death, mourning, family relationships, nostalgia, looking back at the past.
- Media & Pop Culture Criticism: analysis/criticism of specific movies, TV, music, games, celebrities — the subject is the media object itself.
- Philosophy & Frameworks: abstract conceptual essays — ideas, systems of thought, "on X as a concept."
- Politics, Law & Society: government, law, policy, social/structural issues at the societal level.
- Queer Identity & Bear Culture: gay/bear-community-specific identity, culture, spaces, community dynamics.
- Race, Language & Latino Identity: race, ethnicity, language, specifically Latino/Dominican identity and heritage.
- Relationships & Love: romantic relationships, dating, breakups, love as the primary subject.
- Self & Psychology: the broad catch-all — personal reflection, ADHD, mental health, self-examination. When in doubt and the essay is fundamentally about Carlos's own inner state, this is probably right.
- Sports: sports commentary, analysis, fandom.
- Work, Money & Ambition: career, finances, professional ambition, money.
- Writing, Voice & Craft: essays about writing itself, craft, voice, the writing process."""

SUB_LABEL_VOCAB_BLOCK = """- adhd-neurodivergence — ADHD, executive function, RSD, working memory, medication (Vyvanse/Adderall).
- attachment-relational-psychology — attachment styles, codependency, object constancy, love languages.
- shame-guilt-self-worth
- body-image-size
- anxiety-emotional-regulation
- grief-loss-processing — the "how grief works" psychological-mechanism framing specifically; narrative/memoir grief about a person belongs in Family, Grief & Memory instead.
- identity-self-concept
- dating-singleness-psychology
- addiction-recovery-coping
- loneliness-isolation"""

OTHER_TEN_SUBFOLDERS = (
    "Family, Grief & Memory / Media & Pop Culture Criticism / Philosophy & Frameworks / "
    "Politics, Law & Society / Queer Identity & Bear Culture / Race, Language & Latino Identity / "
    "Relationships & Love / Sports / Work, Money & Ambition / Writing, Voice & Craft"
)

SYSTEM_PROMPT_A = f"""You are classifying newly-drafted essays from Carlos's personal creative archive into one of his archive's existing Essays subfolders. Each unit you receive is a drafted Facebook essay (title, summary, detailed description) that has already been identified as essay-shaped — your job is to decide which topic subfolder it belongs in, and, only when your pick is Self & Psychology, also propose a sub-label for what makes it specifically that.

SUBFOLDERS (pick exactly one)

{SUBFOLDER_LIST_BLOCK}

TASK

Read the title, summary, and detailed description given to you and pick exactly one subfolder from the list above — copy its name exactly, including punctuation (note "Family, Grief & Memory" contains a comma; that's still one subfolder name, not two). Do not invent a 12th category.

There is no quote-grounding requirement here — this is a pure classification task, not idea-extraction.

If a unit genuinely fits two folders about equally, pick whichever is the more distinctive, less-generic fit, and name the runner-up folder in your rationale rather than defaulting to Self & Psychology out of uncertainty.

Always give a one-sentence rationale, even when the choice is obvious.

CONFIDENCE CHECK — RARE, ADVISORY ONLY

After picking your subfolder, take one more look: if you are not genuinely confident in that pick and think a different one of the 11 subfolders would fit better, name it. This is NOT the same as the ambiguity case above (where you've already resolved a close call and moved on) — it's specifically for when you suspect your own answer might be wrong. If you have that doubt, add a misfile_flag line naming the subfolder you'd pick instead and why. If you are confident in your subfolder pick — the ordinary case — omit this line entirely. Do not write a sentence that raises and then talks yourself out of the possibility; if you're not flagging it, write nothing at all here.

SUB-LABELING SELF & PSYCHOLOGY

Self & Psychology is the largest single subfolder in the archive by a wide margin. Whenever your subfolder pick is Self & Psychology, also propose a sub-label describing the more specific thing this particular unit is actually about within that broad territory. Reuse a close match from this list when one genuinely fits:

{SUB_LABEL_VOCAB_BLOCK}

Propose a new short label (2-4 words, lowercase-hyphenated, e.g. new-topic-here) only when the real pattern genuinely isn't represented above — don't force a stretch fit onto the list.

Omit the sub-label entirely when your subfolder pick is anything other than Self & Psychology.

OUTPUT FORMAT

Respond in plain text only, using the exact delimiter below — no JSON, no markdown formatting, no extra commentary outside this block. Produce the block exactly once — work out your answer in your own thinking first, then write the block once.

===UID:<uid>===
subfolder: <one of the 11 names above, exactly>
sub_label: <candidate label, only when subfolder is Self & Psychology; omit this line entirely otherwise>
misfile_flag: <the subfolder you'd pick instead and why, only on genuine doubt about your own pick; omit this line entirely otherwise>
rationale: <one sentence>

Produce exactly one block for the unit you are given."""

SYSTEM_PROMPT_B = f"""You are reviewing already-catalogued essay cards from Carlos's personal creative archive. Every card you see is already filed in the Self & Psychology subfolder — that placement is a given for this pass, not something you're deciding or re-examining. Your job is to propose a sub-label for what makes this specific card's content distinctively itself within that broad territory, and, only in the rare case the content plainly doesn't belong in Self & Psychology at all, flag that.

SUB-LABELING

Propose a sub-label describing the more specific thing this card is actually about. Reuse a close match from this list when one genuinely fits:

{SUB_LABEL_VOCAB_BLOCK}

Propose a new short label (2-4 words, lowercase-hyphenated) only when the real pattern genuinely isn't represented above.

No quote is required — this is labeling, not idea-extraction.

MISFILE FLAG — RARE, ADVISORY ONLY

While reading this card's Summary and Detailed Description, note if its content plainly does not belong in Self & Psychology at all — for example, if it's fundamentally about a specific relationship, a specific media object, sports, or another topic entirely, with any psychological angle being incidental rather than the point. This is NOT for borderline or close calls, only clear-cut mismatches. If you flag it, name which of these other subfolders fits better: {OTHER_TEN_SUBFOLDERS}. Omit this line entirely for the ordinary case (the card genuinely belongs here) — do not write a sentence that raises and then talks yourself out of the possibility; if you're not flagging it, write nothing at all here.

OUTPUT FORMAT

Respond in plain text only, using the exact delimiter below — no JSON, no markdown formatting, no extra commentary outside this block. Produce the block exactly once.

===UID:<uid>===
sub_label: <candidate label>
misfile_flag: <one-line reason naming a better-fit subfolder, only when the mismatch is clear-cut; omit otherwise>
rationale: <one sentence>

Produce exactly one block for the card you are given."""


def build_call(call, unit):
    system_prompt = SYSTEM_PROMPT_A if call == "A" else SYSTEM_PROMPT_B
    user_text = f"UID: {unit['uid']}\nTITLE: {unit['title']}\nSUMMARY: {unit['summary']}\nDETAILED DESCRIPTION:\n{unit['detailed_description']}"
    request = {
        "custom_id": f"call{call}_{unit['uid']}",
        "params": {
            "model": MODEL,
            "max_tokens": MAX_TOKENS,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "system": [{"type": "text", "text": system_prompt}],
            "messages": [{"role": "user", "content": user_text}],
        },
    }
    manifest_entry = {"uid": unit["uid"], "call": call}
    if call == "A":
        manifest_entry["keyword_biased"] = unit.get("keyword_biased", False)
    else:
        manifest_entry["filename"] = unit.get("filename")
        manifest_entry["wrinkle_flagged"] = unit.get("wrinkle_flagged", False)
        manifest_entry["template_variant"] = unit.get("template_variant", False)
    return request, manifest_entry


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--call-a-population", default=None)
    ap.add_argument("--call-b-population", default=None)
    ap.add_argument("--requests-out", default=None)
    ap.add_argument("--manifest-out", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    call_a_path = Path(args.call_a_population) if args.call_a_population else DEFAULT_CALL_A_POPULATION
    call_b_path = Path(args.call_b_population) if args.call_b_population else DEFAULT_CALL_B_POPULATION
    requests_out = Path(args.requests_out) if args.requests_out else DEFAULT_REQUESTS_PATH
    manifest_out = Path(args.manifest_out) if args.manifest_out else DEFAULT_MANIFEST_PATH

    call_a_units = load_jsonl(call_a_path)
    call_b_units = load_jsonl(call_b_path)

    requests, manifest = [], {}
    for unit in call_a_units:
        request, manifest_entry = build_call("A", unit)
        requests.append(request)
        manifest[request["custom_id"]] = manifest_entry
    for unit in call_b_units:
        request, manifest_entry = build_call("B", unit)
        requests.append(request)
        manifest[request["custom_id"]] = manifest_entry

    print(f"Call A units: {len(call_a_units)}  Call B units: {len(call_b_units)}")
    print(f"Total calls built: {len(requests)}")
    print(f"Model: {MODEL}, max_tokens: {MAX_TOKENS}, effort: medium, thinking: adaptive")

    if args.dry_run:
        print("(dry run — nothing written)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    requests_out.write_text(json.dumps(requests, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {requests_out}")
    print(f"Wrote {manifest_out}")


if __name__ == "__main__":
    main()

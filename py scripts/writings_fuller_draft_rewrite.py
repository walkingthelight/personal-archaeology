#!/usr/bin/env python3
"""
writings_fuller_draft_rewrite.py

Mechanical scaffold for `Writings Fuller-Draft Rewrite — Spec for Code.md`
(Desktop, 2026-09-08). 5 Writings merge-target cards describe only a partial
version of their source; the Writings-archive version is fuller. This script
runs one quote-grounded rewrite call per card (system prompt is Desktop's,
reproduced verbatim below), verifies the output against the resonance
registry, and STAGES the result for human review — it never writes a live
card except through the explicit `--apply` path after approval.

Modes:
  --dry-run   assemble + print each call (system prompt, user message); no API
  --run       make the calls, write the report; no live card touched
  --apply CARD   after review: write the approved rewrite for one card from
                 the report (Detailed Description + Open Questions + the
                 `## Source Files` note + Card Modified Date)

Verification gate (spec §3): for any card with item-6+ connection notes
(cross-checked against resonance_links_registry.jsonl), every registered
connection's note text must appear verbatim in the model's
revised_open_questions. If not → the card is REJECTED, reported, not written.

Usage:
    python3 writings_fuller_draft_rewrite.py --dry-run
    python3 writings_fuller_draft_rewrite.py --run
    python3 writings_fuller_draft_rewrite.py --apply "BigFrat"

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: pip: anthropic; ANTHROPIC_API_KEY
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import models  # noqa: E402

BASE = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology"
            "/Archive")
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
SRC_JSONL = JTI / "writings_step0_5_candidates.jsonl"
REGISTRY = JTI / "resonance_links_registry.jsonl"
REPORT = JTI / "writings_fuller_draft_rewrite_report.json"

MODEL = models.SONNET
MAX_TOKENS = 16000
CALL_TIMEOUT_SECONDS = 240
TODAY = "2026-09-08"

# ---- Desktop's system prompt, VERBATIM from the spec -----------------------
SYSTEM_PROMPT = """\
You are revising one catalog card in a personal creative/nonfiction archive. The card was drafted from an incomplete version of its source material — a fuller version of the same document has since been found. You will be given the fuller source text in full, the current card in full (Summary, Detailed Description, Open Questions), and a note on what's known to be missing.

Rules, in order of importance:

1. Every new sentence or claim you add must trace to specific, quotable language in the provided source text. Do not invent, infer, or embellish beyond what the source actually says. If you are not sure a detail is in the source, leave it out.

2. Preserve what's already correct. Your job is to extend the Detailed Description with the missing material, not rewrite it wholesale. Keep the existing prose's voice and structure; add the new material where it belongs chronologically/thematically, in the same register as what's already there.

3. Quote precisely and often. This archive's convention is dense, accurate quotation woven into third-person narrative summary — match that density in whatever you add, the same way the existing text does.

4. Do not change the Title or Summary unless the fuller source directly contradicts a factual claim in either — if that happens, flag it explicitly in your response rather than silently changing it.

5. Open Questions: items 1 through 5 are genuine open questions. If the fuller source now directly answers one, note briefly that it's resolved and how, or remove it if it's fully mooted. Do NOT add new open questions unless something genuinely new and unresolved is introduced by the added material.

6. Open Questions items 6 and higher are NOT open questions — they are cross-reference notes to other cards in the archive (format: "**Connection to <Title>:** ..."). You must reproduce every item numbered 6+ exactly as given, verbatim, unchanged, in the same position at the end of the list. Do not edit, shorten, remove, or renumber them under any circumstance, even if they seem redundant with new material you're adding.

7. If, having read the fuller source against the current card, you find it does not actually contain anything beyond what's already there, say so plainly and make no changes. Do not manufacture a change to justify the task running.

Output as JSON:
{
  "has_new_material": true/false,
  "revised_detailed_description": "...",
  "revised_open_questions": ["1. ...", "2. ...", ..., "6. **Connection to X:** ... (verbatim, unchanged)"],
  "title_or_summary_flag": null or "explanation of contradiction found",
  "notes_for_human_review": "brief note on what was added and why"
}"""

# ---- the 5 cards --------------------------------------------------------------
CARDS = [
    {"name": "The Video Store Boy and the Football Player",
     "path": "Fiction/Relationship & Breakup Fiction/The Video Store Boy and the Football Player.md",
     "source": "ftballpaladin[1].doc",
     "gap": 'card stops at "charged small talk about living in the same '
            'neighborhood." Source continues into a diner scene (Celia, '
            'Martha) and ends on Matt asking "Ever change the weather?" with '
            'something "akin to hunger" in his eyes.'},
    {"name": "Bryn Woke to Darkness",
     "path": "Fiction/Dream Transcriptions/Bryn Woke to Darkness.md",
     "source": "_Stories/Bryn woke to darkness.doc",
     "gap": "card describes it as an unfinished fragment ending after Bryn "
            "first conjures fire. Source continues ~3,000 words: two Bards "
            "(Nathan, Melan) arrive and explain the magic system, Bryn "
            "attempts an escape, is recaptured, and the piece ends on him "
            'vowing to "raze Bardshold to the ground."'},
    {"name": "BigFrat",
     "path": "Fiction/Character Studies & Vignettes/BigFrat.md",
     "source": "_Porn/cubtop/competition.doc",
     "gap": 'card notes the source "ends mid-narrative with \'continued in '
            'comments.\'" Source has the actual continuation: a scene at a '
            '7-Eleven, both men undressing, and a closing beat about who '
            '"fucks who."'},
    {"name": "Curtain",
     "path": "Fiction/Character Studies & Vignettes/Curtain.md",   # spec said
     "spec_path": "Fiction/Theater & Scripted Scenes/Curtain.md",  # Theater/...
     "source": "_OutSpoken/Outspoken_Two Chorus Nights v2.docx",
     "gap": "card is a faithful, complete account of its actual Day One "
            "source. The fuller source adds an entire passage the card "
            'doesn\'t have at all: an internal visualization of a caged '
            '"Monster" (a wounded, red-eyed version of himself) that Carlos '
            'consciously invites out before the show, ending "I can remember '
            'this. I can feel but still sing."'},
    {"name": "The Twenty-Year-Old Still Lives",
     "path": "Essays/Self & Psychology/The Twenty-Year-Old Still Lives.md",
     "source": "paladincub/2008-03-23 tbru 04 Epiphany Mario.abw",
     "gap": "card covers roughly the first third of the source (the shock of "
            "recognizing Mario). Source continues into a dinner invitation, "
            "an extended reconciliation conversation, and the reveal that "
            "Mario kept Carlos's old phone in a box for eight years across "
            "five countries."},
]

DD_RE = re.compile(r"(^## (?:Detailed Description|Description)\s*\n)(.*?)(?=\n## )",
                   re.S | re.M)
OQ_RE = re.compile(r"(^## (?:Open Questions|Questions)\s*\n)(.*?)(?=\n## |\Z)",
                   re.S | re.M)
WRITINGS_LINE_RE = None  # per-card, built from `source`


def _iter_jsonl(path):
    # plain \n-splitting only — the `text` fields contain \f etc. which
    # str.splitlines() would wrongly break on
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def load_sources():
    return {d["relative_path"]: d for d in _iter_jsonl(SRC_JSONL)}


def load_registry():
    return {d["card_path"]: d for d in _iter_jsonl(REGISTRY)}


def registry_notes(reg, card_path):
    """verbatim item-6+ connection note strings expected on this card."""
    d = reg.get(card_path)
    if not d:
        return []
    return [c["note"] for c in d["connections"] if c.get("note")]


def split_card(text):
    dd = DD_RE.search(text)
    oq = OQ_RE.search(text)
    return (dd.group(2).strip() if dd else None,
            oq.group(2).strip() if oq else None)


def build_user_message(card_text, src_text, gap):
    return (
        "=== CURRENT CARD (full file) ===\n"
        f"{card_text.strip()}\n\n"
        "=== FULLER SOURCE TEXT (full) ===\n"
        f"{src_text.strip()}\n\n"
        "=== KNOWN GAP (a hint, not the only thing to look for) ===\n"
        f"{gap}\n"
    )


def call_model(client, user_msg):
    import anthropic  # noqa
    resp = client.messages.create(
        model=MODEL, max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
        timeout=CALL_TIMEOUT_SECONDS,
    )
    if resp.stop_reason == "max_tokens":
        raise RuntimeError(f"truncated at max_tokens (usage={resp.usage})")
    parts = [b.text for b in resp.content if getattr(b, "type", "") == "text"]
    raw = "\n".join(parts).strip()
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise RuntimeError(f"no JSON object in response:\n{raw[:500]}")
    return json.loads(m.group(0)), raw


def verify_connections(expected_notes, revised_oq):
    joined = "\n".join(revised_oq) if isinstance(revised_oq, list) else str(revised_oq)
    missing = [n for n in expected_notes if n.strip() not in joined]
    return missing


# --------------------------------------------------------------------- run
def do_run(dry):
    sources = load_sources()
    reg = load_registry()
    client = None
    if not dry:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise SystemExit("ANTHROPIC_API_KEY not set")
        import anthropic
        client = anthropic.Anthropic()

    report = {"model": MODEL, "generated": TODAY, "cards": {}}
    for c in CARDS:
        name = c["name"]
        p = IDEAS / c["path"]
        entry = {"path": c["path"], "source": c["source"]}

        # --- Curtain spec-mismatch gate ---
        if name == "Curtain":
            live_has_src = p.exists() and c["source"] in p.read_text(encoding="utf-8")
            entry["status"] = "NEEDS_DESKTOP"
            entry["reason"] = (
                "Spec path is `%s` but the card is at `%s`. The `%s` source "
                "line is on `Dueling Moments (4A966B99…)`, NOT on Curtain "
                "(live card has the writings line: %s). Curtain (Day One "
                "12.02.2022) and Dueling Moments (Day One 05.19.2023) are two "
                "different entries about the same backstage ritual; Dueling "
                "Moments ALREADY contains the caged-Monster / pantheon "
                "material this rewrite would add. Desktop to decide: rewrite "
                "Curtain (→ near-duplicate of Dueling Moments), add a "
                "resonance note instead, or merge."
            ) % (c["spec_path"], c["path"], c["source"], live_has_src)
            report["cards"][name] = entry
            print(f"\n### {name}: NEEDS_DESKTOP — {entry['reason'][:120]}…")
            continue

        card_text = p.read_text(encoding="utf-8")
        src = sources.get(c["source"])
        if not src:
            entry["status"] = "ERROR"
            entry["reason"] = f"source `{c['source']}` not in {SRC_JSONL.name}"
            report["cards"][name] = entry
            continue
        old_dd, old_oq = split_card(card_text)
        expected = registry_notes(reg, c["path"])
        user_msg = build_user_message(card_text, src["text"], c["gap"])

        if dry:
            print("\n" + "=" * 78)
            print(f"CARD: {name}   ({src['word_count']}w source)")
            print(f"registry connection notes to preserve: {len(expected)}")
            for e in expected:
                print(f"   • {e[:100]}")
            print("-" * 78 + "\n--- SYSTEM PROMPT ---\n" + SYSTEM_PROMPT)
            print("-" * 78 + "\n--- USER MESSAGE ---\n" + user_msg[:4000]
                  + ("\n…[truncated]" if len(user_msg) > 4000 else ""))
            continue

        print(f"\n### {name}: calling {MODEL} …")
        try:
            out, raw = call_model(client, user_msg)
        except Exception as ex:
            entry["status"] = "ERROR"
            entry["reason"] = str(ex)
            report["cards"][name] = entry
            print(f"  ERROR: {ex}")
            continue

        missing = verify_connections(expected, out.get("revised_open_questions", []))
        entry.update({
            "has_new_material": out.get("has_new_material"),
            "title_or_summary_flag": out.get("title_or_summary_flag"),
            "notes_for_human_review": out.get("notes_for_human_review"),
            "verification": ("PASS" if not missing else "FAIL"),
            "verification_missing_notes": missing,
            "old_detailed_description": old_dd,
            "new_detailed_description": out.get("revised_detailed_description"),
            "old_open_questions": old_oq,
            "new_open_questions": out.get("revised_open_questions"),
        })
        if missing:
            entry["status"] = "REJECTED_VERIFICATION"
        elif not out.get("has_new_material"):
            entry["status"] = "NO_CHANGE"
        else:
            entry["status"] = "STAGED_FOR_REVIEW"
        report["cards"][name] = entry
        print(f"  {entry['status']}  | new_material={out.get('has_new_material')}"
              f"  | verify={entry['verification']}")

    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"\nreport -> {REPORT}")
    print("\nSTATUS SUMMARY:")
    for n, e in report["cards"].items():
        print(f"  {e.get('status'):24} {n}")


# ------------------------------------------------------------------- apply
def do_apply(card_name):
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    e = report["cards"].get(card_name)
    if not e:
        raise SystemExit(f"no report entry for {card_name!r}")
    if e.get("status") != "STAGED_FOR_REVIEW":
        raise SystemExit(f"{card_name}: status is {e.get('status')}, not "
                         f"STAGED_FOR_REVIEW — refusing to apply")
    p = IDEAS / e["path"]
    text = p.read_text(encoding="utf-8")

    new_dd = e["new_detailed_description"].strip()
    new_oq = "\n".join(e["new_open_questions"]).strip() \
        if isinstance(e["new_open_questions"], list) else e["new_open_questions"].strip()

    text2 = DD_RE.sub(lambda m: m.group(1) + new_dd.rstrip() + "\n", text, count=1)
    text2 = OQ_RE.sub(lambda m: m.group(1) + new_oq.rstrip() + "\n", text2, count=1)
    text2 = re.sub(r"\n{3,}", "\n\n", text2)

    # source-files note for the fuller source
    src = re.escape(e["source"])
    text2 = re.sub(
        rf"(^- `{src}` \| writings \| \w+ \| )[^\n]*",
        r"\1fuller draft — Detailed Description now reflects this version "
        r"(rewrite 2026-09-08, human-reviewed)",
        text2, count=1, flags=re.M)

    lines = text2.split("\n")
    for i, ln in enumerate(lines[:6]):
        if ln.startswith("Card Modified Date:"):
            lines[i] = f"Card Modified Date: {TODAY}"
            break
    text2 = "\n".join(lines)

    if text2 == text:
        raise SystemExit("no change produced — check the regexes / report")
    p.write_text(text2, encoding="utf-8")
    print(f"WROTE {e['path']}  (Card Modified Date -> {TODAY})")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--run", action="store_true")
    g.add_argument("--apply", metavar="CARD_NAME")
    a = ap.parse_args()
    if a.apply:
        do_apply(a.apply)
    else:
        do_run(a.dry_run)


if __name__ == "__main__":
    sys.exit(main())

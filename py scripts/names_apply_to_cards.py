#!/usr/bin/env python3
"""
names_apply_to_cards.py

Apply the curated name corrections (`Archive Index/name_corrections.json`: high confidence only; not confirmed, rejected,
medium or context rows) to the Journaling Summary cards in `Catalog/Journaling`, in the "## Names" lines and in the body
text, and add a Cataloguing Note to every card it changes saying which names were corrected from the transcript's own
spelling, so that someone reading the source item does not let a misspelling suggest a wrong association.

What is changed, and what never is:
  changed   "## Names" items that equal a variant exactly; whole-phrase matches (word boundaries, case-sensitive) in the
            summary text, specifics, idea notes, "Shared claim" lines and notes;
  never     quotes (`> ...` lines, `: > ` idea quotes, the "Here:" / "There:" lines of the Resonance section: all verbatim
            transcript text), the header, the title line and file name, "Source Files", and the "Source:" note;
  Names-line only (not body text): formatting normalizations (case, an added article, plural or possessive, punctuation:
            "replay" -> "Replay", "Strange Loop" -> "A Strange Loop"), lowercase variants and ordinary words
            (`body_safe`, NAMES_LINE_ONLY); Persons -> Organizations moves ("Move To Category" in name_context.json) happen on the
            Names lines only.
The same replacements are made in the stored summary data (`vlog_summary_parsed.json`, backed up first) so a re-render of the
cards keeps them. Dry run (counts and samples) unless --apply.

Usage:
    python3 "py scripts/names_apply_to_cards.py"
    python3 "py scripts/names_apply_to_cards.py" --apply

Project: Personal Archaeology — Names (Journaling)
Status: active (new 2026-11-30; dry-run default)
Needs: stdlib only
"""
import argparse
import datetime as dt
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import paths  # noqa: E402
import names_variants_csv as nv  # noqa: E402

JOURNALING = paths.CATALOG / "Journaling"
PARSED = paths.ARCHIVE_INDEX / "vlog_summary_full" / "vlog_summary_parsed.json"
RUN_DATE = "2026-11-30"
NOTE_MARK = "- Names corrected from the source item's spelling"
NAMES_LINE_ONLY = {"Marie", "Gala", "Gaia", "Seasons", "Bride", "Brian", "Byron", "Bigger City", "Bryans"}
SKIP_LINE = re.compile(r"^(>|\s+- (Here|There):|- Source:|# )")
NAMES_RE = re.compile(r"^## Names\n(.*?)(?=^## )", re.S | re.M)
LABELS = {"Persons", "Places", "Organizations", "Works"}


def load_rules():
    """-> ([(category, variant, correct)], {(category, name): move_to}). High-confidence curated entries only."""
    moves = {(e["category"], e["name"]): e["move_to"] for e in nv.context().values() if e.get("move_to")}
    rules = [(e["category"], e["variant"], e["correct"]) for e in nv.curated().values()
             if e["confidence"] == "high" and e["correct"] and e["variant"] != e["correct"]]
    rules.sort(key=lambda r: -len(r[1]))                    # longest phrase first
    return rules, moves


def body_safe(variant, correct):
    """True when the correction is a real respelling that is safe in prose. Not safe: case-only changes, a lowercase
    variant (a common word), one form containing the other (an added article, plural or possessive, trailing
    punctuation) and the Names-line-only list."""
    if variant in NAMES_LINE_ONLY or variant[:1].islower():
        return False
    v, c = variant.lower(), correct.lower()
    if v == c or v in c or c in v:
        return False
    return re.sub(r"[^a-z0-9]", "", v) != re.sub(r"[^a-z0-9]", "", c)


def phrase_re(variant):
    return re.compile(r"(?<![\w])" + re.escape(variant) + r"(?!\w)")


def fix_names_block(block, rules, moves, log):
    """Apply Names-line corrections and category moves to the text of one '## Names' block."""
    lines = block.split("\n")
    parsed = []
    for line in lines:
        m = re.match(r"- ([^:]+): (.*)", line)
        parsed.append((m.group(1).strip(), nv.split_items(m.group(2))) if m and m.group(1).strip() in LABELS else None)
    moved = defaultdict(list)
    out = []
    for line, p in zip(lines, parsed):
        if p is None:
            out.append(line)
            continue
        label, items = p
        new = []
        for item in items:
            fixed = item
            for cat, var, cor in rules:
                if (cat in (label, "any")) and item == var:
                    fixed = cor
                    log[(label, var, cor)] += 1
                    break
            if (label, item) in moves:
                moved[moves[(label, item)]].append(fixed if fixed != item else item)
                log[(label, item, f"moved to {moves[(label, item)]}")] += 1
                continue
            new.append(fixed)
        out.append(f"- {label}: " + ", ".join(new) if new else None)
    for dest, items in moved.items():
        for i, p in enumerate(parsed):
            if p and p[0] == dest and out[i] is not None:
                out[i] += ", " + ", ".join(items)
                break
        else:
            out.append(f"- {dest}: " + ", ".join(items))
    return "\n".join(o for o in out if o is not None)


def fix_body(text, rules, log, samples):
    """Whole-phrase corrections in prose lines; quotes, headers, title and source lines are left alone."""
    out, in_names, in_files = [], False, False
    for line in text.split("\n"):
        if line.startswith("## "):
            in_names, in_files = line.startswith("## Names"), line.startswith("## Source Files")
        if in_names or in_files or SKIP_LINE.match(line) or ": > " in line or re.match(r"^[A-Za-z ]+: ", line) and "Card " in line[:6]:
            out.append(line)
            continue
        new = line
        for cat, var, cor in rules:
            if not body_safe(var, cor) or var not in new:
                continue
            new, n = phrase_re(var).subn(cor, new)
            if n:
                log[(cat, var, cor)] += n
                if len(samples[var]) < 2:
                    samples[var].append(line.strip()[:150])
        out.append(new)
    return "\n".join(out)


def note_line(changes):
    parts = "; ".join(f"{v} -> {c}" + (f" ({n}x)" if n > 1 else "") for (v, c), n in sorted(changes.items()))
    return (f"{NOTE_MARK} (names index, {RUN_DATE}): {parts}. The transcript and the source item keep the original, "
            "mis-transcribed spellings; quotes on this card are verbatim. Do not let a misspelling in the source suggest "
            "a different person, place or work.")


def process(text, rules, moves):
    """-> (new text, {(variant, correct): count}, log, samples)."""
    log, samples = Counter(), defaultdict(list)
    text = re.sub(r"^" + re.escape(NOTE_MARK) + r".*\n?", "", text, flags=re.M)        # idempotent: drop an older note
    m = NAMES_RE.search(text)
    if m:
        text = text[:m.start(1)] + fix_names_block(m.group(1), rules, moves, log) + text[m.end(1):]
    text = fix_body(text, rules, log, samples)
    changes = Counter()
    for (cat, var, cor), n in log.items():
        changes[(var, cor)] += n
    return text, changes, log, samples


def add_note(text, changes):
    text = re.sub(r"^Card Modified Date: .*$", f"Card Modified Date: {RUN_DATE}", text, count=1, flags=re.M)
    return text.rstrip("\n") + "\n" + note_line(changes) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    rules, moves = load_rules()
    totals, per_card, samples_all, titles = Counter(), 0, defaultdict(list), []
    pending = []
    for f in sorted(JOURNALING.rglob("*.md")):
        text = f.read_text(encoding="utf-8")
        new, changes, log, samples = process(text, rules, moves)
        h1 = next((l for l in text.split("\n") if l.startswith("# ")), "")
        for cat, var, cor in rules:
            if phrase_re(var).search(h1):
                titles.append((f.name, var))
        if not changes:
            continue
        per_card += 1
        totals.update(changes)
        for v, ss in samples.items():
            samples_all[v] += ss[:1]
        pending.append((f, add_note(new, changes)))
    print(f"rules {len(rules)}; cards that would change {per_card}; replacements {sum(totals.values())}")
    for (v, c), n in totals.most_common(60):
        print(f"  {n:4d}  {v} -> {c}")
    print("\nsample body contexts (single-word and short variants):")
    for v, ss in samples_all.items():
        if " " not in v:
            print(f"  [{v}] {ss[0]}")
    if titles:
        print("\ntitles/file names containing a variant (not changed):", titles[:10])
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return
    for f, new in pending:
        f.write_text(new, encoding="utf-8")
    shutil.copy(PARSED, PARSED.with_name("vlog_summary_parsed.pre-names-apply.json"))
    data = json.loads(PARSED.read_text(encoding="utf-8"))
    skip = {"span_start", "span_end", "quotes", "idea_quotes"}

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in skip:
                    continue
                o[k] = walk(v)
        elif isinstance(o, list):
            return [walk(v) for v in o]
        elif isinstance(o, str):
            for cat, var, cor in rules:
                if body_safe(var, cor) and var in o:
                    o = phrase_re(var).sub(cor, o)
        return o
    for rec in data["parsed"].values():
        walk(rec)
    PARSED.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {len(pending)} cards and updated the stored summary data (backup: vlog_summary_parsed.pre-names-apply.json).")


if __name__ == "__main__":
    main()

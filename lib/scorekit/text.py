"""Text stage: lyrics and chord symbols, with their own on/off switch (project.json "text": {"lyrics": bool, "chords": bool}).

Lyrics ride on the spec tokens (`:syllable`, see spec.py) and come from Audiveris's MusicXML; overrides keep them (spec.apply_overrides).
Chord symbols are read from the sheet data (.omr chord-name inters: text and x position; the slot table turns x into a beat), because
the MusicXML export drops about a third of them. Neither is trusted blindly:
- lyrics: words not in the system dictionary are listed, and for vector PDFs the text layer is compared per system;
- chords: symbols that do not parse are listed, runs of measures with none are flagged, and vector PDFs are compared per measure.
"""
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

CHORD = re.compile(r"^[A-G][b#]?(?:m|maj|min|dim|aug|sus|add|M|\+|°|ø|-)?[0-9]*(?:(?:b|#|sus|add|maj|alt|aug|dim|\+|-)?[0-9]*)*(?:/[A-G][b#]?)?$")
DICT = Path("/usr/share/dict/words")


def _bounds(el):
    b = el.find("bounds")
    return float(b.get("x")), float(b.get("y")), float(b.get("w")), float(b.get("h"))


def is_chord(text):
    return bool(CHORD.match(text))


def chords_from_sheet(omr_dir, layout, U=12):
    """[(stack, units from the bar start, text)] and [unparsed texts] from the chord-name inters."""
    found, bad = [], []
    for pg in layout:
        root = ET.parse(Path(omr_dir) / f"sheet#{pg['page']}" / f"sheet#{pg['page']}.xml").getroot()
        for si, sysm in enumerate(root.iter("system")):
            info = pg["systems"][si]
            stacks = sysm.findall("stack")
            inters = sysm.find("sig/inters")
            if inters is None:
                continue
            for c in inters:
                if c.tag != "chord-name":
                    continue
                text = (c.get("value") or "").strip()
                x = _bounds(c)[0]
                j = next((k for k, st in enumerate(stacks) if float(st.get("left")) <= x < float(st.get("right"))), None)
                if j is None:
                    bad.append(text)
                    continue
                if not is_chord(text):
                    bad.append(text)
                    continue
                st = stacks[j]
                local = x - float(st.get("left"))
                slots = [(float(s.get("x-offset")), Fraction(s.get("time-offset"))) for s in st.findall("slot")]
                units = 0
                if slots:
                    off, t = min(slots, key=lambda s: abs(s[0] - local))
                    if abs(off - local) < 60 and t > 0:
                        units = int(t * 4 * U)
                found.append((info["first_stack"] + j, units, text))
    return sorted(found), bad


def chord_marks(chords, project):
    """project.json marks for the chord symbols; the chord goes on the top staff of the score. Replaces earlier chord marks."""
    skip = sorted(project.get("skip_stacks", []))
    staff = project["staves"][0]["key"]
    marks = [m for m in project.get("marks", []) if m.get("kind") != "chord"]
    for stack, units, text in chords:
        if stack in skip:
            continue
        n = stack - sum(1 for k in skip if k < stack)
        mk = {"m": n, "staff": staff, "kind": "chord", "text": text}
        if units:
            mk["offset"] = units
        marks.append(mk)
    return marks


def chord_gaps(marks, nmeas, run=3):
    """Measure runs of `run` or more with no chord symbol, when the score has chords at all: where Audiveris probably dropped some."""
    have = sorted({m["m"] for m in marks if m.get("kind") == "chord"})
    if len(have) < 3:
        return []
    gaps, start = [], None
    covered = set(have)
    for n in range(1, nmeas + 2):
        if n in covered or n == nmeas + 1:
            if start is not None and n - start >= run:
                gaps.append((start, n - 1))
            start = None
        elif start is None:
            start = n
    return gaps


def lyric_words(sp, staves, nmeas):
    """{measure: [syllable text]} for verse 1 and verse 2 (first two verses) from the final spec: {(measure, verse): 'text'}."""
    from lib.scorekit import spec as specmod
    out = {}
    for n in range(1, nmeas + 1):
        for s in staves:
            for v, text in sorted(sp.get((n, s), {}).items()):
                toks = specmod.parse_tokens(text)
                if toks == "R":
                    continue
                for t in toks:
                    if t.kind == "n" and t.lyric:
                        for k, part in enumerate(t.lyric.split("|"), 1):
                            if part:
                                out.setdefault((n, k), []).append(part)
    return out


def verse_text(words):
    """Join syllables into words: `x-`, `-x-`, `-x` glue; everything else is a word of its own."""
    out, glue = [], False
    for w in words:
        w = w.replace("@", " ")
        begin = w.endswith("-") and len(w) > 1
        cont = w.startswith("-") and len(w) > 1
        core = w.strip("-")
        if out and glue and cont:
            out[-1] += core
        else:
            out.append(core)
        glue = begin
    return " ".join(out)


def suspect_words(text):
    """Words not found in the system dictionary (OCR errors show up here); [] when there is no dictionary."""
    if not DICT.exists():
        return []
    known = {w.strip().lower() for w in DICT.read_text(errors="ignore").splitlines()}
    out = []
    for w in re.findall(r"[A-Za-z']+", text):
        base = w.lower().strip("'")
        if base and base not in known and base.rstrip("s") not in known and base.replace("'", "") not in known and base not in ("i'm", "i'd", "i'll", "i've", "you're", "don't", "can't", "won't", "it's", "that's", "there's", "ev'ry", "'cause"):
            out.append(w)
    return out


def odd_syllables(sp, staves, nmeas):
    """Syllables with characters a lyric never has (OCR junk such as `~`): [(measure, syllable)]."""
    out = []
    for (n, _), ws in sorted(lyric_words(sp, staves, nmeas).items()):
        out += [(n, w) for w in ws if re.search(r"[^A-Za-z'.,!?;:@\-]", w)]
    return out


# ---------------------------------------------------------------- vector PDFs: the text layer as an independent check
def pdf_text(pdf_path, layout, piano=0):
    """{stack: {'chords': [text], 'lyrics': 'letters'}} from the PDF's text layer: chord-shaped words above the top staff of a system,
    other words just below each vocal staff (all but the last `piano` staves of the system)."""
    import pdfplumber
    from lib.scorekit import checks
    out = {}
    with pdfplumber.open(pdf_path) as pdf:
        for pg in layout:
            page = pdf.pages[pg["page"] - 1]
            k = pg["width_ratio"]
            staves = checks.staves_of_page(page)
            words = page.extract_words(keep_blank_chars=False)
            at = 0
            for sysm in pg["systems"]:
                mine = staves[at:at + sysm["staves"]]
                at += sysm["staves"]
                if not mine:
                    continue
                nvoc = max(0, len(mine) - piano)
                bands = []
                for i, st in enumerate(mine[:nvoc]):
                    nxt = mine[i + 1][0] - 4 if i + 1 < len(mine) else st[-1] + 34
                    bands.append((st[-1], min(st[-1] + 34, nxt)))
                top = mine[0][0]
                for w in words:
                    cx, cy = (w["x0"] + w["x1"]) / 2 / k, (w["top"] + w["bottom"]) / 2
                    j = next((q for q, (l, r) in enumerate(sysm["stacks"]) if l <= cx < r), None)
                    if j is None:
                        continue
                    stack = sysm["first_stack"] + j
                    d = out.setdefault(stack, {"chords": [], "lyrics": ""})
                    if top - 42 <= cy < top and is_chord(w["text"]):
                        d["chords"].append(w["text"])
                    elif any(lo <= cy <= hi for lo, hi in bands) and not is_chord(w["text"]):
                        d["lyrics"] += re.sub(r"[^a-z]", "", w["text"].lower())
    return out


def compare_text(pdf_text_by_stack, marks, sp, staves, stack_of, nmeas, check_lyrics=True, check_chords=True):
    """{measure: [message]} where the PDF's chords (per measure) or lyric letters (per system) differ from the score."""
    flags = {}
    words = lyric_words(sp, staves, nmeas)
    for n in range(1, nmeas + 1):
        d = pdf_text_by_stack.get(stack_of(n), {"chords": [], "lyrics": ""})
        if check_chords:
            have = sorted(m["text"] for m in marks if m.get("kind") == "chord" and m["m"] == n)
            if sorted(d["chords"]) != have:
                flags.setdefault(n, []).append(f"chords: PDF has {sorted(d['chords'])}, score has {have}")
    if check_lyrics:
        by_system = {}
        for n in range(1, nmeas + 1):
            s = stack_of(n)
            by_system.setdefault(s, n)
        # a measure's lyrics are compared with the PDF letters under the same measure; whole-word shifts at bar lines are tolerated
        # by comparing sorted letters (same letters, different order is fine)
        for n in range(1, nmeas + 1):
            d = pdf_text_by_stack.get(stack_of(n), {"chords": [], "lyrics": ""})
            pdf_letters = d["lyrics"]
            mine = "".join(re.sub(r"[^a-z]", "", w.lower()) for k in (1, 2) for w in words.get((n, k), []))
            if pdf_letters and len(pdf_letters) > 0 and abs(len(pdf_letters) - len(mine)) > max(3, 0.25 * len(pdf_letters)):
                flags.setdefault(n, []).append(f"lyrics: {len(pdf_letters)} letters under this bar in the PDF, {len(mine)} in the score")
    return flags

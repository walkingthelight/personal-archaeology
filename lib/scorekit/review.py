"""Verification beyond bar sums and vector glyph pitches: a pitch check for scans (note heads Audiveris detected, read against
the staff lines), a rhythm check (does the score have as many distinct note onsets per staff as the page has note-head columns?),
a tuplet check (printed "3" numerals vs triplet groups in the score), and an HTML review pack that puts the PDF crop next to the
spec text for every flagged measure so only those need reading by eye.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only (pdfplumber for tuplet_numerals; Pillow + pdftoppm via render.measure_crops for the review pack)
"""
import collections
import html
import xml.etree.ElementTree as ET
from pathlib import Path

from . import checks, spec as specmod


# ---------------------------------------------------------------- note heads from Audiveris (works on scans)
def clef_table(xml_path):
    """{(xml part index, staff number): [(xml measure index, clef sign)]} in order."""
    root = ET.parse(xml_path).getroot()
    out = collections.defaultdict(list)
    for pi, part in enumerate(root.findall("part")):
        for k, m in enumerate(part.findall("measure"), 1):
            for c in m.findall("attributes/clef"):
                out[(pi, int(c.get("number", "1")))].append((k, c.findtext("sign")))
    return out


def _clef_at(table, part_index, staff_no, measure_index, default="G"):
    sign = default
    for k, s in table.get((part_index, staff_no), []):
        if k <= measure_index:
            sign = s
    return sign


def _interp(points, x):
    pts = sorted(points)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[0][1] if x < pts[0][0] else pts[-1][1]


def omr_head_positions(omr_dir, layout, xml_path, npiano=2):
    """{stack: [(role, (page, staff id), x in omr pixels, diatonic index, head width)]} from the heads Audiveris found,
    positioned against its own staff lines and the clef the MusicXML says is in force. Accidentals are not read."""
    clefs = clef_table(xml_path)
    out = collections.defaultdict(list)
    for pg in layout:
        root = ET.parse(Path(omr_dir) / f"sheet#{pg['page']}" / f"sheet#{pg['page']}.xml").getroot()
        staves = {}
        for st in root.iter("staff"):
            staves[int(st.get("id"))] = [[(float(p.get("x")), float(p.get("y"))) for p in ln.findall("point")] for ln in st.find("lines")]
        heads_by_staff = collections.defaultdict(list)
        for h in root.iter("head"):
            b = h.find("bounds")
            heads_by_staff[int(h.get("staff"))].append((float(b.get("x")) + float(b.get("w")) / 2, float(b.get("y")) + float(b.get("h")) / 2, float(b.get("w"))))
        for sysm in pg["systems"]:
            for pid, staff_ids in zip(sysm["part_ids"], sysm["part_staves"]):
                piano = npiano and len(staff_ids) >= npiano
                for si, sid in enumerate(staff_ids):
                    role = ("rh" if si == 0 else "lh") if piano else "voc"
                    for cx, cy, w in heads_by_staff.get(sid, []):
                        for j, (l, r) in enumerate(sysm["stacks"]):
                            if l <= cx < r:
                                stack = sysm["first_stack"] + j
                                lines = staves[sid]
                                ys = [_interp(ln, cx) for ln in lines]
                                gap = (ys[-1] - ys[0]) / 4
                                step = round((ys[-1] - cy) / (gap / 2))
                                clef = "T" if _clef_at(clefs, pid - 1, si + 1, stack) == "G" else "B"
                                out[stack].append((role, (pg["page"], sid), cx, checks.pitch_from_step(step, clef), w))
                                break
    return out


def heads_as_pitches(positions):
    """positions -> {stack: {role: [(letter, octave, 0)]}} for checks.compare (no accidentals)."""
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for stack, items in positions.items():
        for role, _, _, d, _ in items:
            out[stack][role].append((checks.LETTERS[d % 7], d // 7, 0))
    return out


# ---------------------------------------------------------------- rhythm: onsets vs note-head columns
def spec_onsets(voices):
    """Distinct pitched onsets (grid units) in one staff's voices {voice: text}."""
    ons = set()
    for text in voices.values():
        toks = specmod.parse_tokens(text)
        if toks == "R":
            continue
        pos = 0
        for t in toks:
            if t.kind == "n":
                ons.add(pos)
            pos += t.dur
    return ons


def columns(xs, tol):
    """Number of note-head columns: heads whose x lie within `tol` of the previous one share a column."""
    n, last = 0, None
    for x in sorted(xs):
        if last is None or x - last > tol:
            n += 1
        last = x
    return n


def rhythm_flags(sp, staves, roles, stack_of, nmeas, positions, tol_of):
    """Measures where the score's distinct onsets per role differ from the page's note-head columns.

    sp: spec {(measure, staff): {voice: text}}; staves: staff keys; roles: {staff key: role}; stack_of: score measure -> stack;
    positions: {stack: [(role, staff id, x, diatonic, width)]} (from omr_head_positions or checks.read_pdf_heads(positions=...));
    tol_of(item) -> x tolerance for merging heads into one column. Returns {measure: [message]}.
    """
    flags = {}
    for n in range(1, nmeas + 1):
        stack = stack_of(n)
        items = positions.get(stack, [])
        for role in ("voc", "rh", "lh"):
            have = 0
            for sid in {it[1] for it in items if it[0] == role}:
                xs = [it[2] for it in items if it[0] == role and it[1] == sid]
                have += columns(xs, max(tol_of(it) for it in items if it[1] == sid and it[0] == role))
            want = sum(len(spec_onsets(sp.get((n, s), {}))) for s in staves if roles[s] == role)
            if have != want and (have or want):
                flags.setdefault(n, []).append(f"{role}: {want} note onset(s) in the score, {have} note-head column(s) on the page")
    return flags


# ---------------------------------------------------------------- tuplets (vector PDFs)
def tuplet_numerals(pdf_path, layout):
    """{stack: count} of printed italic '3' numerals above/below the staves."""
    import pdfplumber
    out = collections.Counter()
    with pdfplumber.open(pdf_path) as pdf:
        for pg in layout:
            page = pdf.pages[pg["page"] - 1]
            staves = checks.staves_of_page(page)
            if not staves:
                continue
            k = pg["width_ratio"]
            words = [w for w in page.extract_words(x_tolerance=1.5, extra_attrs=["fontname", "size"])
                     if w["text"] == "3" and "Italic" in w["fontname"] and w["size"] < 10.5]
            idx = 0
            for sysm in pg["systems"]:
                n_st = sysm["staves"]
                top, bottom = staves[idx][0] - 22, staves[idx + n_st - 1][4] + 22
                for w in words:
                    if top <= w["top"] <= bottom:
                        for j, (l, r) in enumerate(sysm["stacks"]):
                            if l * k <= (w["x0"] + w["x1"]) / 2 < r * k:
                                out[sysm["first_stack"] + j] += 1
                                break
                idx += n_st
    return out


def spec_tuplet_groups(sp, staves, n):
    total = 0
    for s in staves:
        for text in sp.get((n, s), {}).values():
            toks = specmod.parse_tokens(text)
            if toks == "R":
                continue
            run = 0
            for t in toks:
                run = run + 1 if t.triplet else 0
                if run == 3:
                    total += 1
                    run = 0
    return total


def tuplet_flags(sp, staves, stack_of, nmeas, numerals):
    flags = {}
    for n in range(1, nmeas + 1):
        want, have = spec_tuplet_groups(sp, staves, n), numerals.get(stack_of(n), 0)
        if want != have:
            flags[n] = [f"tuplets: {want} triplet group(s) in the score, {have} printed '3' on the page"]
    return flags


# ---------------------------------------------------------------- review pack
def merge(*flag_dicts):
    out = {}
    for d in flag_dicts:
        for n, msgs in d.items():
            out.setdefault(n, []).extend(msgs)
    return out


def write_review(path, title, flags, spec_lines, crop_for):
    """HTML page: one block per flagged measure with its reasons, the PDF crop (crop_for(n) -> relative image path or None)
    and the spec lines of that measure, for reading by eye."""
    rows = []
    for n in sorted(flags):
        img = crop_for(n)
        rows.append(f"<section><h2>Measure {n}</h2><ul>" + "".join(f"<li>{html.escape(m)}</li>" for m in flags[n]) + "</ul>" +
                    (f'<img src="{html.escape(str(img))}" style="max-width:100%">' if img else "<p><em>no crop</em></p>") +
                    "<pre>" + html.escape("\n".join(spec_lines(n))) + "</pre></section>")
    body = "\n".join(rows) or "<p>No measure flagged.</p>"
    Path(path).write_text(f"<!doctype html><meta charset=utf-8><title>{html.escape(title)} review</title>"
                          "<style>body{font:15px system-ui;max-width:1100px;margin:2em auto;padding:0 1em}section{border-top:2px solid #888;margin-top:1.5em}"
                          "pre{background:#f4f4f4;padding:.6em;overflow-x:auto}</style>"
                          f"<h1>{html.escape(title)}: {len(flags)} measure(s) to read</h1>{body}", encoding="utf-8")
    return Path(path)

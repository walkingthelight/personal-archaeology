"""Checks on a built MusicXML score: bar lengths, tie and slur pairing, and (vector PDFs) every pitch and accidental
compared with the note heads printed in the PDF.

`structure(xml)` and `glyphs(...)` return lists of human-readable problems; an empty list means clean.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only (pdfplumber for glyphs())
"""
import collections
import xml.etree.ElementTree as ET

LETTERS = "CDEFGAB"


def diatonic(step, octave):
    return octave * 7 + LETTERS.index(step)


def name(d):
    return LETTERS[d % 7] + str(d // 7)


def staff_step(top, bottom_line_y, line_gap):
    """Half-line steps above the staff's bottom line for a note head at y=`top` (PDF coordinates, y downward)."""
    return round((bottom_line_y - top) / (line_gap / 2))


def pitch_from_step(step, clef, g_octave=4):
    """Diatonic index of a note `step` half-lines above the bottom line under a treble ('T') or bass ('B') clef."""
    base = diatonic("E", g_octave) if clef == "T" else diatonic("G", 2)
    return base + step


# ---------------------------------------------------------------- structure
def _pn(note):
    pt = note.find("pitch")
    a = pt.findtext("alter") or "0"
    return pt.findtext("step") + {"-2": "bb", "-1": "b", "1": "#", "2": "##"}.get(a, "") + pt.findtext("octave")


def structure(xml_path):
    """Bar lengths per voice, tie continuity per voice (a tie must start and stop on the same pitch in consecutive events,
    never into a rest), and slur pairing per staff."""
    problems = []
    root = ET.parse(xml_path).getroot()
    for part in root.findall("part"):
        pid = part.get("id")
        beats, beat_type, div = 4, 4, 1
        events = collections.defaultdict(list)       # voice key -> [(measure, starts, stops)] in time order
        open_slurs = {}
        for m in part.findall("measure"):
            mn = m.get("number")
            a = m.find("attributes")
            if a is not None:
                if a.findtext("divisions"):
                    div = int(a.findtext("divisions"))
                if a.find("time") is not None:
                    beats, beat_type = int(a.findtext("time/beats")), int(a.findtext("time/beat-type"))
            expected = beats * 4 * div // beat_type
            cur, ends = 0, {}
            for e in m:
                if e.tag == "backup":
                    cur -= int(e.findtext("duration"))
                elif e.tag == "forward":
                    cur += int(e.findtext("duration"))
                elif e.tag == "note":
                    key = (e.findtext("staff"), e.findtext("voice"))
                    if e.find("chord") is None:
                        cur += int(e.findtext("duration"))
                        events[key].append((mn, set(), set()))
                    ends[key] = cur
                    if e.find("rest") is None:
                        kinds = {t.get("type") for t in e.findall("tie")}
                        pc = _pn(e)
                        if "start" in kinds:
                            events[key][-1][1].add(pc)
                        if "stop" in kinds:
                            events[key][-1][2].add(pc)
                        for sl in e.findall("notations/slur"):
                            k = (key[0], sl.get("number"))
                            if sl.get("type") == "start":
                                open_slurs[k] = mn
                            elif k in open_slurs:
                                del open_slurs[k]
                            else:
                                problems.append(f"{pid} m{mn}: slur stop without a start")
            for key, v in ends.items():
                if v != expected and not (m.get("implicit") == "yes" and v < expected):
                    problems.append(f"{pid} m{mn} {key}: bar is {v}/{expected}")
        for key, evs in events.items():
            for (m1, s1, _), (m2, _, st2) in zip(evs, evs[1:]):
                for p in sorted(s1 - st2):
                    problems.append(f"{pid} {key}: tie from {p} at m{m1} is not continued at m{m2}")
                for p in sorted(st2 - s1):
                    problems.append(f"{pid} {key}: tie stop on {p} at m{m2} without a start")
            if evs and evs[-1][1]:
                problems.append(f"{pid} {key}: tie left open at the end: {sorted(evs[-1][1])}")
            if evs and evs[0][2]:
                problems.append(f"{pid} {key}: tie stop at m{evs[0][0]} without a start")
        for k, mnum in open_slurs.items():
            problems.append(f"{pid}: slur opened at m{mnum} never closed")
    return problems


# ---------------------------------------------------------------- glyphs (vector PDFs)
def staves_of_page(page):
    """Groups of five parallel horizontal lines -> [[y1..y5]]; [] if the page draws none (a scan)."""
    ys = sorted({round(l["top"], 2) for l in page.lines if abs(l["y0"] - l["y1"]) < 0.1 and l["x1"] - l["x0"] > 100})
    out, cur = [], ys[:1]
    for y in ys[1:]:
        if y - cur[-1] < 7:
            cur.append(y)
        else:
            if len(cur) == 5:
                out.append(cur)
            cur = [y]
    if len(cur) == 5:
        out.append(cur)
    return out


def key_defaults(fifths):
    d = {l: 0 for l in LETTERS}
    for l in "FCGDAEB"[:max(fifths, 0)]:
        d[l] = 1
    for l in "BEADGCF"[:max(-fifths, 0)]:
        d[l] = -1
    return d


def read_pdf_heads(pdf_path, layout, prof, key_at=lambda stack: 0, positions=None):
    """{score stack number: {role: [(letter, octave, alter)]}} for every note head on the pages in `layout`.

    layout: [{'page': n, 'width_ratio': pdf_width/omr_width, 'systems': [{'roles': [...per staff...], 'stacks': [(left, right)]}]}]
    roles are 'voc', 'rh' or 'lh'; stacks are Audiveris measure extents in omr pixels.
    If `positions` is a dict it is filled with {stack: [(role, staff id, x in PDF points, diatonic index, 0.0)]}.
    """
    import pdfplumber
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    heads, cg, cf = set(prof["heads"]), prof["clef_g"], prof["clef_f"]
    acc = prof.get("acc")
    alter_of = {ch: {"b": -1, "#": 1, "n": 0, "x": 2}[sym] for sym, ch in (acc or {}).items()}
    stack_no = 0
    with pdfplumber.open(pdf_path) as pdf:
        for pg_info in layout:
            pg = pdf.pages[pg_info["page"] - 1]
            k = pg_info["width_ratio"]
            staves = staves_of_page(pg)
            if not staves:
                raise ValueError("page %d has no vector staff lines (a scan?): glyph check unavailable" % pg_info["page"])
            glyphs = [c for c in pg.chars if prof["font"] in c["fontname"]]
            clefs = []
            for st in staves:
                cl = []
                for c in glyphs:
                    if c["text"] in (cg, cf) and abs(pg.height - c["matrix"][5] - (st[3] if c["text"] == cg else st[1])) < 2.6:
                        cl.append((c["matrix"][4], "T" if c["text"] == cg else "B"))
                clefs.append(sorted(cl))
            idx = 0
            for sysm in pg_info["systems"]:
                stacks = [(l * k, r * k) for l, r in sysm["stacks"]]
                for i, role in enumerate(sysm["roles"]):
                    si = idx + i
                    st = staves[si]
                    gap = (st[4] - st[0]) / 4
                    cand = []
                    accs = []
                    for c in glyphs:
                        top = pg.height - c["matrix"][5]
                        if not (st[0] - 6 * gap <= top <= st[4] + 6 * gap):
                            continue
                        if min(range(len(staves)), key=lambda j: abs((staves[j][0] + staves[j][4]) / 2 - top)) != si:
                            continue
                        if c["text"] in heads:
                            cand.append((c["matrix"][4], top))
                        elif acc and c["text"] in acc.values() and c["size"] > prof["acc_min_size"]:
                            accs.append((c["matrix"][4], top, c["text"]))
                    by_stack = collections.defaultdict(list)
                    for ox, top in cand:
                        for j, (l, r) in enumerate(stacks):
                            if l <= ox < r:
                                by_stack[j].append((ox, top))
                                break
                    for j, hs in by_stack.items():
                        carry = {}
                        defaults = key_defaults(key_at(stack_no + j + 1))
                        for ox, top in sorted(hs):
                            clef = "T"
                            for x, cf_ in clefs[si]:
                                if x <= ox + 1:
                                    clef = cf_
                            step = staff_step(top, st[4], gap)
                            d = pitch_from_step(step, clef, prof["g_octave"])
                            for ax, atop, at in accs:
                                if 2 < ox - ax < 17 and staff_step(atop, st[4], gap) == step:
                                    carry[d] = alter_of[at]
                            out[stack_no + j + 1][role].append((LETTERS[d % 7], d // 7, carry.get(d, defaults[LETTERS[d % 7]])))
                            if positions is not None:
                                positions.setdefault(stack_no + j + 1, []).append((role, (pg_info["page"], si), ox, d, 0.0))
                idx += len(sysm["roles"])
                stack_no += len(stacks)
    return out


def xml_pitches(xml_path, roles_by_staff):
    """{measure number: {role: [(letter, octave, alter)]}}; `roles_by_staff` maps (part id, staff no. or None) -> role."""
    root = ET.parse(xml_path).getroot()
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for part in root.findall("part"):
        for m in part.findall("measure"):
            for n in m.findall("note"):
                pt = n.find("pitch")
                if pt is None:
                    continue
                st = n.findtext("staff")
                role = roles_by_staff.get((part.get("id"), st)) or roles_by_staff.get((part.get("id"), None), "voc")
                out[int(m.get("number"))][role].append((pt.findtext("step"), int(pt.findtext("octave")), int(pt.findtext("alter") or 0)))
    return out


def compare(pdf_heads, xml, skip_stacks=(), nmeas=None, spelling=True):
    """Problems where the multiset of (letter, octave) or of full spelling differs. `skip_stacks` are Audiveris measures
    that are not real score measures (phantoms); later measures shift down."""
    skip = sorted(skip_stacks)
    problems = []
    n = nmeas or max(xml) if xml else 0
    pdf_by_score = {}
    for stack, roles in pdf_heads.items():
        if stack in skip:
            continue
        pdf_by_score[stack - sum(1 for s in skip if s < stack)] = roles
    fmt = lambda t: f"{t[0]}{ {-2: 'bb', -1: 'b', 1: '#', 2: '##'}.get(t[2], '') }{t[1]}"
    for m in range(1, n + 1):
        for role in ("voc", "rh", "lh"):
            a = pdf_by_score.get(m, {}).get(role, [])
            b = xml.get(m, {}).get(role, [])
            ca, cb = collections.Counter((l, o) for l, o, _ in a), collections.Counter((l, o) for l, o, _ in b)
            if ca != cb:
                problems.append(f"m{m} {role}: PDF only {[l + str(o) for l, o in (ca - cb).elements()]}, score only {[l + str(o) for l, o in (cb - ca).elements()]}")
                continue
            sa, sb = collections.Counter(a), collections.Counter(b)
            if spelling and sa != sb:
                problems.append(f"m{m} {role}: accidentals differ - PDF {[fmt(t) for t in (sa - sb).elements()]} vs score {[fmt(t) for t in (sb - sa).elements()]}")
    return problems

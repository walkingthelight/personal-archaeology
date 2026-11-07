"""Writes MusicXML from a spec plus a project description (parts, staves, meter/key/clef maps, repeats, marks).

`build(project, spec)` returns an ElementTree. The project dict (usually project.json) holds:
  title, creators [[type, name]], rights, credits [[text, x, y, size, justify, type]], U (grid, default 12),
  parts [{id, name, abbr, program}], staves [{key, part, clef ('G', 'G8', 'F'), dyad [measures]}], nmeas,
  time [[from_measure, [beats, beat_type]]], key [[from_measure, fifths]], cut_time,
  clef_changes {STAFF: [[measure, 'F']]}, barlines {measure: {left|right: {style, repeat, ending: [n, type]}}},
  marks [{m, staff, kind: words|dynamics|wedge|tempo|chord, ...}], pickups [measures] (short anacrusis bars, written implicit)
`dyad` measures write a two-note chord on that staff as two voices (upper and lower), e.g. two singers in thirds.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""
import re
import xml.etree.ElementTree as ET

from . import grid
from .spec import parse_tokens, Token


def _sub(parent, tag, text=None, **attrs):
    e = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if text is not None:
        e.text = str(text)
    return e


def _pick(table, n, default):
    cur = default
    for start, val in sorted(table, key=lambda x: x[0]):
        if n >= start:
            cur = val
    return cur


def _pitchnum(p):
    q = re.match(r"([A-G])(?:##|bb|[b#])?(\d+)", p)
    return int(q.group(2)) * 7 + "CDEFGAB".index(q.group(1))


class _Voices:
    """Per-score writer state: open ties per voice, slur numbering per staff."""

    def __init__(self, U):
        self.U, self.open_ties, self.open_slurs, self.slur_no = U, {}, {}, {}

    # -- lyrics
    def lyric(self, note, text, number=1):
        if "|" in text:
            for k, part in enumerate(text.split("|"), 1):
                if part:
                    self.lyric(note, part, k)
            return
        ly = _sub(note, "lyric", number=number)
        if text == "_":
            _sub(ly, "extend", type="stop")
            return
        ext = text.endswith("_")
        txt = text.rstrip("_")
        syl = "single"
        if len(txt) > 2 and txt.startswith("-") and txt.endswith("-"):
            syl, txt = "middle", txt[1:-1]
        elif len(txt) > 1 and txt.endswith("-"):
            syl, txt = "begin", txt[:-1]
        elif len(txt) > 1 and txt.startswith("-"):
            syl, txt = "end", txt[1:]
        _sub(ly, "syllabic", syl)
        _sub(ly, "text", txt.replace("@", " "))
        if ext:
            _sub(ly, "extend", type="start")

    def note(self, parent, pitch, xhead, dur, trip, voice, staff, chord, tie_start, tie_stop, slur, lyric, tup):
        n = _sub(parent, "note")
        if chord:
            _sub(n, "chord")
        q = re.match(r"([A-G])((?:##|bb|[b#])?)(\d+)", pitch)
        pt = _sub(n, "pitch")
        _sub(pt, "step", q.group(1))
        if q.group(2):
            _sub(pt, "alter", {"bb": -2, "b": -1, "#": 1, "##": 2}[q.group(2)])
        _sub(pt, "octave", q.group(3))
        _sub(n, "duration", dur)
        if tie_stop:
            _sub(n, "tie", type="stop")
        if tie_start:
            _sub(n, "tie", type="start")
        _sub(n, "voice", voice)
        name, dots = grid.note_type(dur, trip, self.U)
        _sub(n, "type", name)
        for _ in range(dots):
            _sub(n, "dot")
        if trip:
            tm = _sub(n, "time-modification")
            _sub(tm, "actual-notes", 3)
            _sub(tm, "normal-notes", 2)
        if xhead:
            _sub(n, "notehead", "x")
        if staff:
            _sub(n, "staff", staff)
        if tie_start or tie_stop or slur or tup:
            nt = _sub(n, "notations")
            if tie_stop:
                _sub(nt, "tied", type="stop")
            if tie_start:
                _sub(nt, "tied", type="start")
            if tup:
                _sub(nt, "tuplet", type=tup, **({"bracket": "yes"} if tup == "start" else {}))
            if slur:
                _sub(nt, "slur", type=slur[0], number=slur[1])
        if lyric is not None and not chord:
            self.lyric(n, lyric)

    def rest(self, parent, dur, voice, staff, trip=False, whole=False, tup=None):
        n = _sub(parent, "note")
        _sub(n, "rest", **({"measure": "yes"} if whole else {}))
        _sub(n, "duration", dur)
        _sub(n, "voice", voice)
        if not whole:
            name, dots = grid.note_type(dur, trip, self.U)
            _sub(n, "type", name)
            for _ in range(dots):
                _sub(n, "dot")
            if trip:
                tm = _sub(n, "time-modification")
                _sub(tm, "actual-notes", 3)
                _sub(tm, "normal-notes", 2)
        if staff:
            _sub(n, "staff", staff)
        if tup:
            _sub(_sub(n, "notations"), "tuplet", type=tup, **({"bracket": "yes"} if tup == "start" else {}))

    def voice(self, parent, toks, voice, staff, skey, vkey):
        tup, run = {}, []
        for i, tk in enumerate(toks):          # every 3 consecutive triplet tokens form one bracket
            run = run + [i] if tk.triplet else []
            if len(run) == 3:
                tup[run[0]], tup[run[2]] = "start", "stop"
                run = []
        pos = 0
        for i, tk in enumerate(toks):
            if tk.kind == "f":
                _sub(_sub(parent, "forward"), "duration", tk.dur)
                pos += tk.dur
                continue
            if tk.kind == "r":
                pieces = [tk.dur] if tk.triplet else grid.split_rest(tk.dur, pos, self.U)
                for x in pieces:
                    self.rest(parent, x, voice, staff, tk.triplet, tup=tup.get(i))
                pos += tk.dur
                self.open_ties[vkey] = set()
                continue
            prev = self.open_ties.get(vkey, set())
            slur = None
            if tk.slur_start:
                self.slur_no[skey] = self.slur_no.get(skey, 0) % 6 + 1
                self.open_slurs.setdefault(skey, []).append(self.slur_no[skey])
                slur = ("start", self.slur_no[skey])
            if tk.slur_stop and self.open_slurs.get(skey) and not slur:
                slur = ("stop", self.open_slurs[skey].pop(0))
            new_open = set()
            for j, (p, tie, xh) in enumerate(tk.pitches):
                self.note(parent, p, xh, tk.dur, tk.triplet, voice, staff, j > 0, tie, p in prev,
                          slur if j == 0 else None, tk.lyric if j == 0 else None, tup.get(i) if j == 0 else None)
                if tie:
                    new_open.add(p)
            self.open_ties[vkey] = new_open
            pos += tk.dur
        return pos


def _split_dyads(toks):
    top, bottom = [], []
    for t in toks:
        if t.kind == "n" and len(t.pitches) >= 2:
            srt = sorted(t.pitches, key=lambda p: _pitchnum(p[0]))
            top.append(Token("n", t.dur, [srt[-1]], t.triplet, t.slur_start, t.slur_stop, t.lyric))
            bottom.append(Token("n", t.dur, [srt[0]], t.triplet))
        else:
            top.append(t)
            bottom.append(Token(t.kind, t.dur, t.pitches, t.triplet))
    return top, bottom


def _barline(parent, loc, spec):
    b = _sub(parent, "barline", location=loc)
    if spec.get("style"):
        _sub(b, "bar-style", spec["style"])
    if spec.get("ending"):
        num, typ = spec["ending"]
        _sub(b, "ending", number=num, type=typ)
    if spec.get("repeat"):
        _sub(b, "repeat", direction=spec["repeat"])


CHORD_KINDS = {"": "major", "m": "minor", "7": "dominant", "maj7": "major-seventh", "m7": "minor-seventh", "6": "major-sixth", "m6": "minor-sixth",
               "9": "dominant-ninth", "dim": "diminished", "dim7": "diminished-seventh", "aug": "augmented", "sus4": "suspended-fourth",
               "sus2": "suspended-second", "m7b5": "half-diminished"}


def _harmony(m, offset, text):
    q = re.match(r"([A-G])([b#]?)(.*?)(?:/([A-G])([b#]?))?$", text)
    step, acc, suffix, bass, bacc = q.groups()
    h = _sub(m, "harmony")
    r = _sub(h, "root")
    _sub(r, "root-step", step)
    if acc:
        _sub(r, "root-alter", -1 if acc == "b" else 1)
    k = _sub(h, "kind", CHORD_KINDS.get(suffix, "other"))
    if suffix:
        k.set("text", suffix)
    if bass:
        b = _sub(h, "bass")
        _sub(b, "bass-step", bass)
        if bacc:
            _sub(b, "bass-alter", -1 if bacc == "b" else 1)
    if offset:
        _sub(h, "offset", offset)


def _mark(m, mk, stn):
    kind = mk["kind"]
    if kind == "chord":
        _harmony(m, mk.get("offset", 0), mk["text"])
        return
    d = _sub(m, "direction", placement=mk.get("placement", "below" if kind in ("dynamics", "wedge") else "above"))
    dt = _sub(d, "direction-type")
    if kind == "words":
        attrs = {}
        if mk.get("bold"):
            attrs["font-weight"] = "bold"
        if mk.get("italic"):
            attrs["font-style"] = "italic"
        _sub(dt, "words", mk["text"], **attrs)
    elif kind == "dynamics":
        _sub(_sub(dt, "dynamics"), mk["name"])
    elif kind == "wedge":
        _sub(dt, "wedge", type=mk["type"], number=1)
    elif kind == "tempo":
        me = _sub(dt, "metronome")
        _sub(me, "beat-unit", mk.get("unit", "quarter"))
        _sub(me, "per-minute", mk["bpm"])
    if mk.get("offset"):
        _sub(d, "offset", mk["offset"])
    if stn:
        _sub(d, "staff", stn)
    if kind == "tempo":
        _sub(d, "sound", tempo=mk["bpm"])


def build(project, spec):
    U = project.get("U", grid.DEFAULT_U)
    nm = project["nmeas"]
    root = ET.Element("score-partwise", version="4.0")
    _sub(_sub(root, "work"), "work-title", project["title"])
    _sub(root, "movement-title", project["title"])
    ident = _sub(root, "identification")
    for typ, name in project.get("creators", []):
        _sub(ident, "creator", name, type=typ)
    if project.get("rights"):
        _sub(ident, "rights", project["rights"])
    d = _sub(root, "defaults")
    sc = _sub(d, "scaling")
    _sub(sc, "millimeters", 7.2)
    _sub(sc, "tenths", 40)
    pl = _sub(d, "page-layout")
    _sub(pl, "page-height", 1552)
    _sub(pl, "page-width", 1200)
    pm = _sub(pl, "page-margins", type="both")
    for side in ("left", "right", "top", "bottom"):
        _sub(pm, side + "-margin", 80)
    for text, x, y, size, just, ctype in project.get("credits", []):
        c = _sub(root, "credit", page=1)
        _sub(c, "credit-type", ctype)
        _sub(c, "credit-words", text, **{"default-x": x, "default-y": y, "font-size": size, "justify": just, "halign": just})
    pls = _sub(root, "part-list")
    for i, p in enumerate(project["parts"], 1):
        sp = _sub(pls, "score-part", id=p["id"])
        _sub(sp, "part-name", p["name"])
        _sub(sp, "part-abbreviation", p.get("abbr", p["name"]))
        _sub(_sub(sp, "score-instrument", id=p["id"] + "-I1"), "instrument-name", p["name"])
        mi = _sub(sp, "midi-instrument", id=p["id"] + "-I1")
        _sub(mi, "midi-channel", i)
        _sub(mi, "midi-program", p.get("program", 1))
    marks = {}
    for mk in project.get("marks", []):
        marks.setdefault((mk["m"], mk["staff"]), []).append(mk)
    state = _Voices(U)
    for p in project["parts"]:
        staves = [s for s in project["staves"] if s["part"] == p["id"]]
        nst = len(staves)
        part = _sub(root, "part", id=p["id"])
        prev_ts = prev_key = None
        for n in range(1, nm + 1):
            m = _sub(part, "measure", number=n)
            if n in project.get("pickups", []):
                m.set("implicit", "yes")
            ts = tuple(_pick(project.get("time", []), n, [4, 4]))
            key = _pick(project.get("key", []), n, 0)
            if n == 1 or ts != prev_ts or key != prev_key:
                a = _sub(m, "attributes")
                if n == 1:
                    _sub(a, "divisions", U)
                if n == 1 or key != prev_key:
                    _sub(_sub(a, "key"), "fifths", key)
                if n == 1 or ts != prev_ts:
                    t = _sub(a, "time")
                    if ts == (2, 2) and project.get("cut_time"):
                        t.set("symbol", "cut")
                    _sub(t, "beats", ts[0])
                    _sub(t, "beat-type", ts[1])
                if n == 1:
                    if nst > 1:
                        _sub(a, "staves", nst)
                    for si, s in enumerate(staves, 1):
                        c = _sub(a, "clef", **({"number": si} if nst > 1 else {}))
                        sign = s["clef"][0]
                        _sub(c, "sign", sign)
                        _sub(c, "line", {"G": 2, "F": 4, "C": 3}[sign])
                        if s["clef"].endswith("8"):
                            _sub(c, "clef-octave-change", -1)
            prev_ts, prev_key = ts, key
            for si, s in enumerate(staves, 1):
                for cm, sign in project.get("clef_changes", {}).get(s["key"], []):
                    if cm == n:
                        a = _sub(m, "attributes")
                        c = _sub(a, "clef", **({"number": si} if nst > 1 else {}))
                        _sub(c, "sign", sign)
                        _sub(c, "line", 2 if sign == "G" else 4)
            bl = project.get("barlines", {}).get(str(n), {})
            if "left" in bl:
                _barline(m, "left", bl["left"])
            for si, s in enumerate(staves, 1):
                for mk in marks.get((n, s["key"]), []):
                    _mark(m, mk, si if nst > 1 else None)
            cur, first = 0, True
            mlen = grid.measure_units(ts[0], ts[1], U)
            for si, s in enumerate(staves, 1):
                stn = si if nst > 1 else None
                parsed = {v: parse_tokens(t) for v, t in sorted(spec[(n, s["key"])].items())}
                if n in s.get("dyad", []) and list(parsed) == [1] and parsed[1] != "R":
                    parsed = dict(zip((1, 2), _split_dyads(parsed[1])))
                for v, toks in parsed.items():
                    vnum = v + 4 * (si - 1) if nst > 1 else v
                    if not first:
                        _sub(_sub(m, "backup"), "duration", cur)
                    first = False
                    if toks == "R":
                        state.rest(m, mlen, vnum, stn, whole=True)
                        cur = mlen
                    else:
                        cur = state.voice(m, toks, vnum, stn, s["key"], (s["key"], v))
            if "right" in bl:
                _barline(m, "right", bl["right"])
            elif n == nm:
                _barline(m, "right", {"style": "light-heavy"})
    ET.indent(root)
    return ET.ElementTree(root)

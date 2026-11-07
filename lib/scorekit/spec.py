"""The editable score spec: one text line per measure / staff / voice, generated from Audiveris's MusicXML and corrected by overrides.

Line:   m<N> <STAFF> v<K>: <tokens>        (or `<tokens>` = R for a whole-measure rest)
Token:  PITCHES/DUR[t][(][)][:lyric]       r/DUR rest, f/DUR forward (skip), t = member of a triplet
Pitch:  letter [b|#] octave, joined with +; trailing ~ = tie starts on that pitch; * = x notehead (e.g. P4*)
DUR:    integer units on the grid of grid.py (12 per quarter by default)
Lyric:  `text`, `x-` begins a word, `-x` ends it, trailing `_` starts an extension line, `_` alone continues it;
        `a|b` stacks verse 2 under verse 1; `@` stands for a space.
Overrides use the same lines; the text `DELETE` removes a voice.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""
import collections
import re
import unicodedata
import xml.etree.ElementTree as ET

LINE = re.compile(r"^m(\d+) (\w+) v(\d+): (.*)$")
TOKEN = re.compile(r"^((?:[A-G](?:##|bb|[b#])?\d+[~*]*\+?)+|r|f)/(\d+)(t?)(\(?)(\)?)(?::(.*))?$")
PITCH = re.compile(r"^([A-G])((?:##|bb|[b#])?)(\d+)([~*]*)$")


class Token:
    __slots__ = ("kind", "dur", "pitches", "triplet", "slur_start", "slur_stop", "lyric")

    def __init__(self, kind, dur, pitches=(), triplet=False, slur_start=False, slur_stop=False, lyric=None):
        self.kind, self.dur, self.pitches = kind, dur, list(pitches)   # kind: n / r / f ; pitches: [(name, tie, xhead)]
        self.triplet, self.slur_start, self.slur_stop, self.lyric = triplet, slur_start, slur_stop, lyric


def parse_tokens(text):
    """-> 'R' or [Token]. Raises ValueError naming the bad token."""
    if text.strip() == "R":
        return "R"
    out = []
    for raw in text.split():
        m = TOKEN.match(raw)
        if not m:
            raise ValueError("bad spec token: " + raw)
        ps, dur, trip, ss, se, ly = m.groups()
        if ps in ("r", "f"):
            out.append(Token(ps, int(dur), triplet=bool(trip)))
            continue
        pitches = []
        for p in ps.split("+"):
            q = PITCH.match(p)
            pitches.append((q.group(1) + q.group(2) + q.group(3), "~" in q.group(4), "*" in q.group(4)))
        out.append(Token("n", int(dur), pitches, bool(trip), bool(ss), bool(se), ly))
    return out


def format_tokens(tokens):
    if tokens == "R":
        return "R"
    parts = []
    for t in tokens:
        if t.kind in ("r", "f"):
            s = f"{t.kind}/{t.dur}" + ("t" if t.triplet else "")
        else:
            s = "+".join(n + ("*" if x else "") + ("~" if tie else "") for n, tie, x in t.pitches) + f"/{t.dur}" + ("t" if t.triplet else "")
        if t.slur_start:
            s += "("
        if t.slur_stop:
            s += ")"
        if t.lyric:
            s += ":" + t.lyric
        parts.append(s)
    return " ".join(parts)


def total(tokens, U=12):
    return 0 if tokens == "R" else sum(t.dur for t in tokens)


def read_lines(text):
    """-> {(measure, staff): {voice: text}}"""
    spec = collections.defaultdict(dict)
    for ln in text.splitlines():
        m = LINE.match(ln.strip())
        if m:
            spec[(int(m.group(1)), m.group(2))][int(m.group(3))] = m.group(4)
    return spec


def _carry_lyrics(old_text, new_text):
    """Copy the replaced voice's lyrics onto an override that has none, note for note; None when the note counts differ."""
    old, new = parse_tokens(old_text), parse_tokens(new_text)
    if old == "R" or new == "R" or any(t.lyric for t in new if t.kind == "n"):
        return new_text
    on, nn = [t for t in old if t.kind == "n"], [t for t in new if t.kind == "n"]
    if not any(t.lyric for t in on):
        return new_text
    if len(on) != len(nn):
        return None
    for a, b in zip(on, nn):
        b.lyric = a.lyric
    return format_tokens(new)


def apply_overrides(spec, override_text, lost=None):
    """Overrides replace whole voices; `DELETE` removes one. Returns the list of keys touched (for the report).
    An override without lyrics keeps the lyrics of the voice it replaces when the note count is unchanged; otherwise the
    key is appended to `lost` (if given) so the report can say the lyrics of that voice need re-entering."""
    touched = []
    for (m, st), voices in read_lines(override_text).items():
        for v, txt in voices.items():
            if txt.strip() == "DELETE":
                spec[(m, st)].pop(v, None)
            else:
                parse_tokens(txt)          # fail early on typos
                if v in spec[(m, st)] and spec[(m, st)][v].strip() != "R":
                    carried = _carry_lyrics(spec[(m, st)][v], txt)
                    if carried is None:
                        if lost is not None:
                            lost.append((m, st, v))
                    else:
                        txt = carried
                spec[(m, st)][v] = txt
            touched.append((m, st, v))
    return touched


def write_lines(spec, staves, nmeas):
    out = []
    for n in range(1, nmeas + 1):
        for st in staves:
            for v, t in sorted(spec[(n, st)].items()):
                out.append(f"m{n} {st} v{v}: {t}")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- generation from Audiveris MusicXML
def _pname(note):
    pt = note.find("pitch")
    if pt is None:
        return "r"
    a = pt.findtext("alter")
    acc = {"-2": "bb", "-1": "b", "1": "#", "2": "##"}.get(a, "") if a else ""
    return pt.findtext("step") + acc + pt.findtext("octave")


def _lyric_of(note):
    """The note's lyric in spec syntax: verses joined by `|`, syllabic marks as `x-` / `-x-` / `-x`, spaces as `@`; None when it has none."""
    verses = {}
    for ly in note.findall("lyric"):
        text = unicodedata.normalize("NFKC", (ly.findtext("text") or "")).replace("\u2019", "'").strip().replace(" ", "@").replace("|", "").replace("_", "")
        if not text:
            continue
        syl = ly.findtext("syllabic") or "single"
        text = {"begin": text + "-", "middle": "-" + text + "-", "end": "-" + text}.get(syl, text)
        verses[int(ly.get("number") or 1)] = text
    if not verses:
        return None
    return "|".join(verses.get(k, "") for k in range(1, max(verses) + 1))


def generate(xml_path, mapping, nmeas, measure_index=None, U=12, lyrics=False):
    """Spec text for every staff in `mapping`.

    mapping: {STAFF: fn(measure_number) -> (part_index, staff_number_or_None) or (None, None) for 'absent'}.
    measure_index: optional list; position n-1 gives Audiveris's measure index for score measure n (drops phantom measures).
    """
    root = ET.parse(xml_path).getroot()
    parts = root.findall("part")
    divs = {}
    for pi, p in enumerate(parts):
        d = 1
        for k, m in enumerate(p.findall("measure"), 1):
            a = m.find("attributes")
            if a is not None and a.findtext("divisions"):
                d = int(a.findtext("divisions"))
            divs[(pi, k)] = d
    lines = []
    for n in range(1, nmeas + 1):
        xi = measure_index[n - 1] if measure_index else n
        for skey, fn in mapping.items():
            pi, stn = fn(n)
            if pi is None:
                lines.append(f"m{n} {skey} v1: R")
                continue
            ms = parts[pi].findall("measure")
            if xi > len(ms):                       # a part shorter than the layout: treat the missing measures as rests
                lines.append(f"m{n} {skey} v1: R")
                continue
            m = ms[xi - 1]
            div = divs[(pi, xi)]
            cur = last = 0
            voices = collections.OrderedDict()
            for e in m:
                if e.tag == "backup":
                    cur -= int(e.findtext("duration"))
                elif e.tag == "forward":
                    cur += int(e.findtext("duration"))
                elif e.tag == "note":
                    d = int(e.findtext("duration") or 0)
                    if e.find("chord") is not None:
                        on = last
                    else:
                        on, cur = cur, cur + d
                    last = on
                    if stn is not None and (e.findtext("staff") or "1") != str(stn):
                        continue
                    tie = {t.get("type") for t in e.findall("tie")}
                    slur = [s.get("type") for s in e.findall("notations/slur")]
                    lst = voices.setdefault(e.findtext("voice") or "1", [])
                    if e.find("chord") is not None and lst:
                        lst[-1]["pitches"].append((_pname(e), "start" in tie, False))
                    else:
                        lst.append({"on": on * U // div, "dur": d * U // div, "pitches": [(_pname(e), "start" in tie, False)],
                                    "slur": slur, "trip": e.find("time-modification") is not None,
                                    "lyric": _lyric_of(e) if lyrics else None})
            voices = sorted(voices.items(), key=lambda kv: int(kv[0]))
            if not voices or all(all(p[0] == "r" for p in ev["pitches"]) for _, v in voices for ev in v):
                lines.append(f"m{n} {skey} v1: R")
                continue
            for k, (_, evs) in enumerate(voices, 1):
                toks, pos = [], 0
                for ev in evs:
                    if ev["on"] > pos:
                        toks.append(Token("f", ev["on"] - pos))
                    if len(ev["pitches"]) == 1 and ev["pitches"][0][0] == "r":
                        toks.append(Token("r", ev["dur"], triplet=ev["trip"]))
                    else:
                        toks.append(Token("n", ev["dur"], ev["pitches"], ev["trip"], "start" in ev["slur"], "stop" in ev["slur"], ev.get("lyric")))
                    pos = ev["on"] + ev["dur"]
                lines.append(f"m{n} {skey} v{k}: {format_tokens(toks)}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- clean-up passes
def sanitize_slurs(spec, nmeas, staves, max_span=2):
    """Pair each `(` with the next `)` on a staff (FIFO) and drop marks with no partner or a partner more than `max_span`
    measures away. Returns the number of marks dropped."""
    dropped = 0
    for st in staves:
        opens = []
        toks = {}
        order = []
        for m in range(1, nmeas + 1):
            for v, t in sorted(spec[(m, st)].items()):
                toks[(m, v)] = parse_tokens(t)
                order.append((m, v))
        for key in order:
            tl = toks[key]
            if tl == "R":
                continue
            for tk in tl:
                if tk.slur_start and not tk.slur_stop:
                    opens.append((key[0], tk))
                elif tk.slur_stop and not tk.slur_start:
                    while opens and key[0] - opens[0][0] > max_span:
                        opens.pop(0)[1].slur_start = False
                        dropped += 1
                    if opens:
                        opens.pop(0)
                    else:
                        tk.slur_stop = False
                        dropped += 1
        for _, tk in opens:
            tk.slur_start = False
            dropped += 1
        for (m, v), tl in toks.items():
            spec[(m, st)][v] = format_tokens(tl)
    return dropped

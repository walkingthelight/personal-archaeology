#!/usr/bin/env python3
"""Build one MusicXML (.mxl) file holding the 18 Star Wars leitmotif melodic incipits
transcribed by hand from Frank Lehman's "Complete Catalogue of the Musical Themes of Star Wars"
(Original Trilogy pages 1, 3, 5).  Four measures of rest (multi-measure rest) separate consecutive melodies.

Token DSL (whitespace separated):
  PITCH/DUR[flags]      note, e.g.  E-5/e   F#4/q.~   Cn5/e*
  P1+P2/DUR             two-note chord (used for a two-voice figure)
  r/DUR                 rest
  g:PITCH/DUR           grace note (appoggiatura style)
  @Chord                chord symbol, e.g. @Fm7sus4   @(Gm/D) = printed in parentheses (shown as text)
  "text"                staff text
 PITCH = letter + optional accidental (# - n) + octave.  A letter with NO accidental takes the key
 signature, or any accidental already seen for that letter+octave earlier in the same measure.
 DUR   = w h q e s t (whole..32nd) + dots + optional T (triplet) + optional :X (printed note type
         override, for the two-note tremolo)
 flags = ~ tie to next note,  * single-stroke tremolo,  %s3 / %e3 two-note tremolo start / stop

Project: Star Wars leitmotif melodies (hand transcription to MusicXML)
Status: active
Needs: stdlib only
"""
import re, sys, shlex, zipfile
from fractions import Fraction
from xml.sax.saxutils import escape

DIV = 48  # divisions per quarter note
BASE = {"w": Fraction(4), "h": Fraction(2), "q": Fraction(1), "e": Fraction(1, 2),
        "s": Fraction(1, 4), "t": Fraction(1, 8)}
TYPE = {"w": "whole", "h": "half", "q": "quarter", "e": "eighth", "s": "16th", "t": "32nd"}
SHARP_ORDER = "FCGDAEB"
FLAT_ORDER = "BEADGCF"
ACC_NAME = {1: "sharp", -1: "flat", 0: "natural", 2: "double-sharp", -2: "flat-flat"}


def key_alters(fifths):
    d = {c: 0 for c in "ABCDEFG"}
    if fifths > 0:
        for c in SHARP_ORDER[:fifths]:
            d[c] = 1
    elif fifths < 0:
        for c in FLAT_ORDER[:-fifths]:
            d[c] = -1
    return d


def pretty(s):
    s = re.sub(r"(?<=[A-G])b", "♭", s)
    s = re.sub(r"b(?=\d)", "♭", s)
    return s.replace("#", "♯")


KIND = {"": "major", "m": "minor", "7": "dominant", "ma7": "major-seventh", "m7": "minor-seventh",
        "m7b5": "half-diminished", "sus4": "suspended-fourth", "sus2": "suspended-second"}


def harmony_xml(name):
    if name == "N.C.":
        return ('<harmony><root><root-step>C</root-step></root>'
                '<kind text="N.C.">none</kind></harmony>')
    m = re.match(r"^([A-G])([b#]?)(.*?)(?:/([A-G])([b#]?))?$", name)
    if not m:
        raise ValueError("bad chord " + name)
    step, acc, suffix, bstep, bacc = m.groups()
    kind = KIND.get(suffix, "other")
    x = "<harmony><root><root-step>%s</root-step>" % step
    if acc:
        x += "<root-alter>%d</root-alter>" % (1 if acc == "#" else -1)
    x += "</root>"
    x += '<kind text="%s">%s</kind>' % (escape(pretty(suffix)), kind)
    if bstep:
        x += "<bass><bass-step>%s</bass-step>" % bstep
        if bacc:
            x += "<bass-alter>%d</bass-alter>" % (1 if bacc == "#" else -1)
        x += "</bass>"
    return x + "</harmony>"


PITCH_RE = re.compile(r"^([A-G])(##|#|-|n)?(\d)$")
DUR_RE = re.compile(r"^([whqest])(\.*)(T?)(?::([whqest]))?(~)?(\*)?(?:%([se])(\d))?$")


def parse_dur(s):
    m = DUR_RE.match(s)
    if not m:
        raise ValueError("bad duration " + s)
    base, dots, trip, override, tie, trem1, tremkind, tremn = m.groups()
    ql = BASE[base]
    n = len(dots)
    ql = ql * (2 - Fraction(1, 2 ** n))
    if trip:
        ql = ql * Fraction(2, 3)
    return dict(base=base, dots=n, trip=bool(trip), ql=ql, override=override,
                tie=bool(tie), trem1=bool(trem1), tremkind=tremkind, tremn=tremn)


class Measure:
    def __init__(self, text, pickup=False, rep_start=False, rep_end=False,
                 end_start=None, end_stop=None, expect=None):
        self.text = text
        self.pickup = pickup
        self.rep_start = rep_start
        self.rep_end = rep_end
        self.end_start = end_start      # "1" / "2"
        self.end_stop = end_stop        # ("1","stop") or ("2","discontinue")
        self.expect = expect


class Melody:
    def __init__(self, title, fifths, beats, beat_type, clef, tempo, measures):
        self.title, self.fifths, self.beats, self.beat_type = title, fifths, beats, beat_type
        self.clef, self.tempo, self.measures = clef, tempo, measures   # tempo = (unit, shown_bpm, approx)


def build_measure_xml(meas, melody, mnum, state_ties, report, first_in_melody, attrs_xml, extra_dirs):
    keyd = key_alters(melody.fifths)
    acc_state = {}
    out = []
    total = Fraction(0)
    out.append(attrs_xml)
    out.extend(extra_dirs)
    toks = re.findall(r'"[^"]*"|\S+', meas.text)
    trip_run = 0
    tremolo_open = False
    for tok in toks:
        if tok.startswith("@"):
            name = tok[1:]
            if name.startswith("("):
                out.append('<direction placement="above"><direction-type><words>%s</words></direction-type></direction>'
                           % escape(pretty(name)))
            else:
                out.append(harmony_xml(name))
            continue
        if tok.startswith('"'):
            out.append('<direction placement="above"><direction-type><words>%s</words></direction-type></direction>'
                       % escape(tok.strip('"')))
            continue
        left, dur = tok.split("/", 1)
        grace = left.startswith("g:")
        if grace:
            left = left[2:]
        d = parse_dur(dur)
        is_rest = (left == "r")
        pitches = [] if is_rest else left.split("+")
        notes_xml = []
        for idx, p in enumerate(pitches):
            m = PITCH_RE.match(p)
            if not m:
                raise ValueError("bad pitch %r in %r" % (p, tok))
            letter, acc, octv = m.group(1), m.group(2), int(m.group(3))
            printed = None
            if acc:
                alter = {"#": 1, "-": -1, "n": 0, "##": 2}[acc]
                acc_state[(letter, octv)] = alter
                printed = alter
            else:
                alter = acc_state.get((letter, octv), keyd[letter])
            notes_xml.append((letter, alter, octv, printed))
        durdiv = int(d["ql"] * DIV)
        assert d["ql"] * DIV == durdiv, tok
        typ = TYPE[d["override"] or d["base"]]
        if not grace:
            total += d["ql"]
        # triplet bookkeeping
        tup = ""
        if d["trip"]:
            trip_run += 1
            if trip_run % 3 == 1:
                tup = '<tuplet type="start" bracket="yes"/>'
            elif trip_run % 3 == 0:
                tup = '<tuplet type="stop"/>'
        else:
            assert trip_run % 3 == 0, "incomplete triplet before " + tok
            trip_run = 0
        if is_rest:
            n = "<note><rest/><duration>%d</duration><voice>1</voice><type>%s</type>%s" % (
                durdiv, typ, "<dot/>" * d["dots"])
            if d["trip"]:
                n += "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"
            n += ("<notations>%s</notations>" % tup) if tup else ""
            n += "</note>"
            out.append(n)
            continue
        for idx, (letter, alter, octv, printed) in enumerate(notes_xml):
            n = "<note>"
            if grace:
                n += '<grace slash="no"/>'
            if idx > 0:
                n += "<chord/>"
            n += "<pitch><step>%s</step>" % letter
            if alter:
                n += "<alter>%d</alter>" % alter
            n += "<octave>%d</octave></pitch>" % octv
            if not grace:
                n += "<duration>%d</duration>" % durdiv
            key = (letter, alter, octv)
            ties = ""
            notat = ""
            if key in state_ties and not grace:
                ties += '<tie type="stop"/>'
                notat += '<tied type="stop"/>'
                del state_ties[key]
            if d["tie"]:
                ties += '<tie type="start"/>'
                notat += '<tied type="start"/>'
                state_ties[key] = True
            n += ties + "<voice>1</voice><type>%s</type>%s" % (typ, "<dot/>" * d["dots"])
            if printed is not None:
                n += "<accidental>%s</accidental>" % ACC_NAME[printed]
            if d["trip"]:
                n += "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"
            if idx == 0:
                notat += tup
            orn = ""
            if d["trem1"]:
                orn = '<tremolo type="single">1</tremolo>'
            if d["tremkind"]:
                orn = '<tremolo type="%s">%s</tremolo>' % (
                    "start" if d["tremkind"] == "s" else "stop", d["tremn"])
            if orn:
                notat += "<ornaments>%s</ornaments>" % orn
            if notat:
                n += "<notations>%s</notations>" % notat
            n += "</note>"
            out.append(n)
    assert trip_run % 3 == 0, "incomplete triplet at end of measure: " + meas.text
    full = Fraction(melody.beats * 4, melody.beat_type)
    exp = meas.expect if meas.expect is not None else (None if meas.pickup else full)
    report.append((melody.title, mnum, total, exp, meas.pickup))
    return "".join(out), total


def attributes_xml(melody, first, prev=None):
    x = "<attributes>"
    if first:
        x += "<divisions>%d</divisions>" % DIV
    # restate key / time / clef only where they change from the previous melody
    if prev is None or melody.fifths != prev.fifths:
        x += "<key><fifths>%d</fifths></key>" % melody.fifths
    if prev is None or (melody.beats, melody.beat_type) != (prev.beats, prev.beat_type):
        x += "<time><beats>%d</beats><beat-type>%d</beat-type></time>" % (melody.beats, melody.beat_type)
    if prev is None or melody.clef != prev.clef:  # restate the clef only when it changes
        sign, line = ("G", 2) if melody.clef == "G" else ("F", 4)
        x += "<clef><sign>%s</sign><line>%d</line></clef>" % (sign, line)
    return x + "</attributes>"


def tempo_dir(melody):
    unit, bpm, approx = melody.tempo
    qpm = bpm * (2 if unit == "half" else 1)
    pm = ("≈%d" % bpm) if approx else str(bpm)
    return ('<direction placement="above"><direction-type><metronome><beat-unit>%s</beat-unit>'
            '<per-minute>%s</per-minute></metronome></direction-type><sound tempo="%d"/></direction>'
            % (unit, pm, qpm))


def rehearsal_dir(title):
    return ('<direction placement="above"><direction-type><rehearsal font-size="7">%s</rehearsal></direction-type></direction>'
            % escape(title))


GAP = 4  # measures of rest between melodies


def build(melodies, title, outpath, xmlpath=None):
    parts = []
    report = []
    num = 0
    for mi, mel in enumerate(melodies):
        if mi > 0:
            # GAP bars of rest, in the incoming melody's key / meter / clef,
            # marked as one multi-measure rest (MusicXML multiple-rest)
            full = int(Fraction(mel.beats * 4, mel.beat_type) * DIV)
            for g in range(GAP):
                num += 1
                a = attributes_xml(mel, False, melodies[mi - 1]) if g == 0 else ""
                if g == 0:
                    a = a.replace("</attributes>", '<measure-style><multiple-rest>%d</multiple-rest></measure-style></attributes>' % GAP)
                parts.append('<measure number="%d">%s<note><rest measure="yes"/><duration>%d</duration><voice>1</voice></note></measure>'
                             % (num, a, full))
        ties = {}
        for k, m in enumerate(mel.measures):
            num += 1
            attrs = attributes_xml(mel, True) if (mi == 0 and k == 0) else ""
            dirs = []
            if k == 0:
                dirs += [rehearsal_dir(mel.title), tempo_dir(mel)]
            body, total = build_measure_xml(m, mel, num, ties, report, k == 0, attrs, dirs)
            head = '<measure number="%d"%s>' % (num, ' implicit="yes"' if m.pickup else "")
            bl = ""
            if m.rep_start or m.end_start:
                bl += '<barline location="left">'
                if m.rep_start:
                    bl += "<bar-style>heavy-light</bar-style>"
                if m.end_start:
                    bl += '<ending number="%s" type="start"/>' % m.end_start
                if m.rep_start:
                    bl += '<repeat direction="forward"/>'
                bl += "</barline>"
            br = ""
            if m.rep_end or m.end_stop:
                br += '<barline location="right">'
                if m.rep_end:
                    br += "<bar-style>light-heavy</bar-style>"
                if m.end_stop:
                    br += '<ending number="%s" type="%s"/>' % m.end_stop
                if m.rep_end:
                    br += '<repeat direction="backward"/>'
                br += "</barline>"
            # left barline must come before the attributes/notes
            pr = '<print new-system="yes"/>' if (k == 0 and mi > 0) else ""  # each melody starts a new system
            parts.append(head + pr + bl + body + br + "</measure>")
        if ties:
            print("WARNING: dangling tie in", mel.title, ties)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
           '"http://www.musicxml.org/dtds/partwise.dtd">\n'
           '<score-partwise version="3.1"><work><work-title>%s</work-title></work>'
           '<identification><creator type="composer">John Williams</creator>'
           '<encoding><software>hand transcription + build script</software></encoding>'
           '<miscellaneous><miscellaneous-field name="source">Frank Lehman, Complete Catalogue of the Musical Themes of Star Wars (Original Trilogy)</miscellaneous-field></miscellaneous>'
           '</identification>'
           '<part-list><score-part id="P1"><part-name>Melody</part-name></score-part></part-list>'
           '<part id="P1">%s</part></score-partwise>' % (escape(title), "".join(parts)))
    if xmlpath:
        open(xmlpath, "w", encoding="utf-8").write(xml)
    with zipfile.ZipFile(outpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
                   '<rootfile full-path="score.xml" media-type="application/vnd.recordare.musicxml+xml"/>'
                   '</rootfiles></container>')
        z.writestr("score.xml", xml)
    return report


M = Measure
MELODIES = [
    # ---------------------------------------------------------------- Episode IV (page 1)
    Melody("Main Theme (A Section)", -2, 2, 2, "G", ("half", 100, False), [
        M("F4/qT F4/qT F4/qT", pickup=True),
        M("@Bb B4/w"),
        M("F5/w"),
        M("@Fm7sus4 E5/qT D5/qT C5/qT B5/h~"),
        M("B5/h @Bb F5/h"),
        M("@Fm7sus4 E5/qT D5/qT C5/qT B5/h~"),
        M("B5/h @Bb F5/h"),
        M("@Ab E5/qT @G D5/qT @Ab E5/qT @F C5/h~"),
        M("C5/h", expect=Fraction(2)),
    ]),
    Melody("Main Theme (B Section)", -2, 2, 2, "G", ("half", 100, False), [
        M("@F F4/q. F4/e", pickup=True),
        M("@Eb/F G4/h. G4/q", rep_start=True),
        M("E5/q D5/q C5/q B4/q"),
        M("@Eb/F B4/qT C5/qT D5/qT C5/q. G4/e", end_start="1"),
        M("A4/h @F F4/q. F4/e", rep_end=True, end_stop=("1", "stop")),
        M("@Db F5/q. C5/e @F C5/h~", end_start="2"),
        M("@F7sus2 C5/h.", end_stop=("2", "discontinue"), expect=Fraction(3)),
    ]),
    Melody("Rebel Fanfare", -2, 4, 4, "G", ("quarter", 150, False), [
        M("F5/s", pickup=True),
        M("@Bb F5/q @G D5/s r/e @Bb F5/s F5/q @G D5/s r/e @Db A-5/s"),
        M("@Db A-5/q @C G5/e @Db A-5/s @C G5/s @Bb F5/e @G D5/e~ D5/q"),
    ]),
    Melody("Force", -2, 4, 4, "G", ("quarter", 64, False), [
        M("D4/q", pickup=True),
        M("@Gm G4/h A4/q. B4/s C5/s"),
        M("B4/h D4/q. @(D) D4/e"),
        M("@Gm G4/q. A4/e B4/e D4/e B4/eT G4/eT D5/eT"),
        M("@C \"(alt. A♭)\" C5/h.", expect=Fraction(3)),
    ]),
    Melody("Leia", 4, 4, 4, "G", ("quarter", 60, False), [
        M("B3/q", pickup=True),
        M("@E B3/e G4/e G4/h~ G4/e G4/e"),
        M("@F#m7b5/E A4/e A4/s G4/s F4/h r/e B3/e"),
        M("@E B3/e G4/e G4/h~ G4/e B4/e"),
        M("@F#m7b5/E Cn5/e C5/s B4/s A4/h."),
    ]),
    Melody("Imperials", 3, 4, 4, "G", ("half", 80, False), [
        M("@(F#m) r/q C4/q C4/q C4/q"),
        M("@(Am/F#) C4/e E4/e~ E4/h.~"),
        M("E4/h. C4/e E4/e"),
        M("E4/q. r/e @(Gm/F#) Dn4/q:h%s3 E4/q:h%e3"),
        M("@(F#m) g:C4/s g:D4/s C4/w"),
    ]),
    # ---------------------------------------------------------------- Episode V (page 3)
    Melody("Darth Vader / Imperial March (Theme)", -2, 4, 4, "G", ("quarter", 100, False), [
        M("@Gm G4/q G4/q G4/q @Ebm/Gb E4/e. B4/s"),
        M("@Gm G4/q @Ebm/Gb E4/e. B4/s @Gm G4/h"),
        M("@Gm D5/q D5/q D5/q @Ebm/Gb E5/e. B4/s"),
        M("@Ebm G-4/q @Cm7b5 E4/e. B4/s @Gm Gn4/h"),
    ]),
    Melody("Darth Vader / Imperial March (Bridge)", -2, 4, 4, "G", ("quarter", 100, False), [
        M("@(Gm/D) r/e D5/sT D5/sT D5/sT E5/e* C5/e r/e B5/e* A5/e* F#5/e*"),
        M("r/e D6/e* C#6/e* A5/e* Cn6/e* B5/e* F#5/e* E5/e*"),
    ]),
    Melody("Han & Leia (A Section)", -5, 4, 4, "G", ("quarter", 70, False), [
        M("A3/q", pickup=True),
        M("@Dbadd2 F4/h~ F4/e E4/e F4/e A4/e"),
        M("@Ebm7b5/Db E4/h. G3/q"),
        M("@D/Db Dn4/e r/e D4/q~ D4/e C#4/e D4/e F#4/e"),
        M("@D7/Db Cn4/h @Db D-4/e.", expect=Fraction(11, 4)),
    ]),
    Melody("Han & Leia (B Section)", -5, 4, 4, "G", ("quarter", 60, False), [
        M("D5/e C5/e A4/e", pickup=True),
        M("@Gbm G4/q. @(Gb) F4/e @(Gbsus#4) G4/e F4/e G4/e A4/e"),
        M("@Fmadd6 F4/h~ F4/e D5/e C5/e A4/e"),
        M("@Gb A4/q G4/q~ G4/e F4/e G4/e A4/e"),
        M("@Fm F4/h", expect=Fraction(2)),
    ]),
    Melody("Yoda (A Section)", 0, 4, 4, "G", ("quarter", 70, False), [
        M("G4/q", pickup=True),
        M("@C G4/h C4/q A4/q"),
        M("@D/C F#4/w"),
        M("@C G4/q E4/q C4/q B4/q"),
        M("@D/C A4/w"),
        M("@C G4/q E4/q C4/q B4/q"),
        M("@Dm7/C A4/q F4/q D4/q @Db/G F5/q"),
        M("@Cma7 E5/w"),
    ]),
    Melody("Yoda (B Section)", 0, 4, 4, "G", ("quarter", 102, False), [
        M("@F F5/s. F5/t F5/e~ F5/q~ F5/e E5/e @C C5/e E5/e", rep_start=True),
        M("@F F5/s. F5/t F5/e~ F5/e E5/e @C C5/s. C5/t C5/e~ C5/e C5/e", rep_end=True),
        M("@Em G5/s. G5/t G5/e~ G5/q~ G5/e @Bm F#5/e D5/e F#5/e"),
        M("@Em G5/s. G5/t G5/e~ G5/e F#5/e @Bm D5/s. D5/t D5/e~ D5/e D5/e"),
    ]),
    # ---------------------------------------------------------------- Episode VI (page 5)
    Melody("Jabba", 0, 4, 4, "F", ("quarter", 70, False), [
        M("G2/tT A-2/tT An2/tT", pickup=True),
        M("@Gm B-2/e~ B2/t D3/t F#3/t B-3/t C#4/e~ C#4/t B3/t F#3/t D3/t B2/q.. "
          "\"[2nd time]\" C3+A2/tT D-3+B2/tT C3+A2/tT", rep_start=True),
        M("@Dbm A-2/e F-2/e D-2/e F2/e A2/q.. G2/tT A2/tT An2/tT", end_start="1",
          rep_end=True, end_stop=("1", "stop")),
        M("@Fm C3/e A-2/e F2/e A2/e C3/q..", end_start="2", end_stop=("2", "discontinue"),
          expect=Fraction(15, 4)),
    ]),
    Melody("Emperor", -2, 4, 4, "F", ("quarter", 60, False), [
        M("@Gm G2/q B2/q G2/h", rep_start=True),
        M("B2/q G2/q @Bbm/F \"(alt. Fm)\" F2/h"),
        M("@Gm G2/q B2/q G2/q D3/q", end_start="1"),
        M("@C#m C#3/h Cn3/h", rep_end=True, end_stop=("1", "stop")),
        M("@Fm F2/q C3/q Bn2/q F2/q", end_start="2"),
        M("@Dbm/Ab A-2/h G2/h", end_stop=("2", "discontinue")),
    ]),
    Melody("Ewok Parade (A Section)", -2, 4, 4, "G", ("quarter", 112, False), [
        M("F4/s r/e En4/s", pickup=True),
        M("@Bbsus#4 En4/e r/e F4/s r/e E4/s E4/e r/e B4/s r/e B4/s"),
        M("D-5/e F-5/e B4/e D-5/e En4/e r/e F4/s r/e E4/s"),
        M("En4/e r/e D-5/s r/e B4/s B4/e r/e F5/s r/e En5/s"),
        M("@C7/F En5/e C5/q.", expect=Fraction(2)),
    ]),
    Melody("Ewok Parade (B Section)", -2, 4, 4, "G", ("quarter", 112, False), [
        M("@Ab E-4/s @A En4/s", pickup=True),
        M("@Bb F4/q~ F4/s r/s @Cm G4/s @Dm A4/s @Eb B4/e B4/e B4/e B4/e"),
        M("@Eb B4/e @F C5/e @Dm A4/s r/e @Bb F4/s @C/F G4/q @Bb F4/e", expect=Fraction(7, 2)),
    ]),
    Melody("Ewok Horn Call", 0, 4, 4, "G", ("quarter", 112, False), [
        M("C5/s", pickup=True),
        M("@N.C. G5/h.~ G5/s r/e C5/s"),
        M("G5/h.~ G5/s r/e C5/s"),
        M("G5/q G5/e. B4/s F#5/q F5/e. A#5/s"),
        M("G5/h C5/q", expect=Fraction(3)),
    ]),
    Melody("Luke & Leia", -5, 4, 4, "G", ("quarter", 78, True), [
        M("A3/q D4/q A4/q", pickup=True),
        M("@B7(#11)/Db G4/h F4/h~"),
        M("@Db F4/q A3/q D4/q A4/q"),
        M("@B7(#11)/Db G4/q F4/q E4/q. D4/e"),
        M("@Db F4/q A3/q D4/q F4/q"),
        M("@D/Db En4/h Dn4/h~"),
        M("Dn4/q An3/q En4/q A3/q"),
        M("Dn4/q A3/q En4/q A3/q"),
        M("@Ab7sus#4 Dn4/q", expect=Fraction(1)),
    ]),
]

if __name__ == "__main__":
    out = sys.argv[1]
    xmlp = sys.argv[2] if len(sys.argv) > 2 else None
    rep = build(MELODIES, "Star Wars melodic incipits (Original Trilogy)", out, xmlp)
    bad = 0
    for title, n, total, exp, pickup in rep:
        flag = ""
        if exp is not None and total != exp:
            flag = "  <-- MISMATCH (expected %s)" % exp
            bad += 1
        print("%-42s m%-3d %-8s%s%s" % (title, n, total, " pickup" if pickup else "", flag))
    print("measures:", len(rep), " mismatches:", bad)

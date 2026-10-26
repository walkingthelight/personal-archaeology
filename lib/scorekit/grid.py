"""Duration arithmetic on an integer grid: `U` units per quarter note (default 12, which holds eighth-note triplets
(4), sixteenths (3) and quarter triplets (8); use 24 or 48 for 32nd/64th notes).

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""

DEFAULT_U = 12
_NAMES = (("whole", 1), ("half", 2), ("quarter", 4), ("eighth", 8), ("16th", 16), ("32nd", 32), ("64th", 64))


def note_type(d, triplet=False, U=DEFAULT_U):
    """(MusicXML type name, number of dots) for duration `d` units; ValueError if `d` is not a note value."""
    whole = 4 * U
    for name, den in _NAMES:
        base = whole / den
        for dots in (0, 1, 2):
            val = base * (2 - 2 ** -dots)
            if triplet:
                val = val * 2 / 3
            if abs(val - d) < 1e-6:
                return name, dots
    raise ValueError(f"{d} units is not a note value on a grid of U={U}" + (" (triplet)" if triplet else ""))


def legal_durations(U=DEFAULT_U):
    """Plain (non-triplet) durations expressible as one note, longest first."""
    out = set()
    for _, den in _NAMES:
        base = 4 * U / den
        for dots in (0, 1, 2):
            v = base * (2 - 2 ** -dots)
            if abs(v - round(v)) < 1e-9:
                out.add(int(round(v)))
    return sorted(out, reverse=True)


def measure_units(beats, beat_type, U=DEFAULT_U):
    return beats * 4 * U // beat_type


def split_rest(duration, pos, U=DEFAULT_U):
    """Break a rest of `duration` starting at `pos` into legal pieces that do not straddle the half-measure."""
    half = 2 * U
    out, rem = [], duration
    legal = legal_durations(U)
    while rem > 0:
        x = next(v for v in legal if v <= rem)
        room = half - (pos % half) if pos % half else half
        if x > room and pos % half:
            x = next(v for v in legal if v <= room)
        out.append(x)
        rem -= x
        pos += x
    return out

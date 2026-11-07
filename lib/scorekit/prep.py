"""Page preparation for hand-lettered "fakebook" lead-sheet scans, run before Audiveris.

Fakebook pages print the clef, key and time signature once (first system of the first page) and leave them off every other
system, and their hand-lettered title banner can make Audiveris throw a whole page away (it measures a staff spacing of ~3 px
and flags the sheet invalid). `prepare()` fixes both on a copy of the scan: it straightens each page, finds the single-staff
systems, crops away everything above the first and below the last staff, and copies the header (clef + key + time) of the
first system onto every system that has none, widening that system to make room. It returns a new set of page images; the
original PDF is never touched.

`find_staves()` / `has_header()` / `header_width()` are pure numpy functions on a grayscale page and are tested on synthetic
pages (tests/test_prep.py). `analyze()` reports what `prepare()` would do without writing anything.
Single-melody-staff pages only: a page whose staves differ in size or left edge, or that holds a grand staff, is left alone.

Project: pdf -> MuseScore
Status: active
Needs: numpy, scipy, Pillow; pdftoppm (poppler) to rasterise the PDF
"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

DARK = 190                  # gray level below which a pixel counts as ink
CROP_ABOVE = 5.0            # interlines kept above the first staff (chord symbols), title banner is further away
CROP_BELOW = 7.0            # interlines kept below the last staff (lyrics)
HEADER_GAP = 1.6            # interlines of empty columns that end a header (gaps inside a header are about 1)
HEADER_MAX = 12.0           # a header is never wider than this many interlines
GAP_SPREAD = 1.6            # single-melody pages: the biggest gap between staves is at most this times the smallest
MISSING_SHARE = 0.4         # fakebook pattern: at least this share of the systems have no clef (a missed clef or two does not count)
CLEF_HEIGHT = 6.0           # a clef is one connected shape at least this many interlines tall...
CLEF_REACH = 0.8            # ...and sticking out this many interlines above the top line and below the bottom line
DECOR_DENSITY = 1.6         # a "staff" this many times inkier than the median is title lettering on ruled lines, not a staff


# ---------------------------------------------------------------- facts the person can give
_MAJOR = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7, "F": -1, "BB": -2, "EB": -3, "AB": -4, "DB": -5,
          "GB": -6, "CB": -7}


def key_to_fifths(text):
    """'G', 'G major', 'Bb', 'E minor', 'Am', '2' or '-3' -> number of sharps (negative: flats)."""
    t = str(text).strip()
    try:
        return int(t)
    except ValueError:
        pass
    words = t.split()
    name = words[0] if words else ""
    minor = len(words) > 1 and words[1].lower().startswith("min")
    if len(words) == 1 and len(name) > 1 and name.endswith("m") and name[:-1].upper() in _MAJOR:
        name, minor = name[:-1], True
    name = name.upper()
    if name not in _MAJOR:
        raise ValueError(f"cannot read key {text!r} (try 'G', 'Bb', 'E minor' or a number of sharps/flats)")
    return _MAJOR[name] - (3 if minor else 0)


def parse_time(text):
    """'4/4', '6/8', 'C' (common time) or 'cut' -> (beats, beat type)."""
    t = str(text).strip().lower()
    if t in ("c", "common"):
        return 4, 4
    if t in ("cut", "alla breve", "c|"):
        return 2, 2
    b, _, d = t.partition("/")
    return int(b), int(d)


def parse_clef(text):
    """Octave offset (sounding vs written) of the G clef the person names: treble -> 0, tenor / treble8vb / G8 -> -1,
    treble8va -> +1. Other clefs are not handled by the header copy and raise ValueError."""
    t = str(text).strip().lower().replace(" ", "").replace("_", "").replace("-", "")
    if t in ("treble", "g", "g2", "violin"):
        return 0
    if t in ("tenor", "treble8vb", "g8", "treble8", "trebledown", "octavetreble"):
        return -1
    if t in ("treble8va", "g8va", "trebleup"):
        return 1
    raise ValueError(f"cannot handle clef {text!r} (use treble, tenor / treble8vb, or treble8va)")


def clef_octave(xml_path):
    """The octave change Audiveris exported for the first clef of the first part (0 when none), or None when no clef."""
    import xml.etree.ElementTree as ET
    for part in ET.parse(xml_path).getroot().findall("part"):
        for clef in part.iter("clef"):
            return int(clef.findtext("clef-octave-change") or 0)
        break
    return None


# ---------------------------------------------------------------- raster helpers
def rasterise(pdf, dpi=300, pages=None):
    """-> list of (page number, 2-D uint8 array) for the PDF's pages (all, or the given page numbers)."""
    out = []
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-png", str(pdf), str(Path(td) / "p")], check=True, capture_output=True)
        for f in sorted(Path(td).glob("p-*.png"), key=lambda p: int(p.stem.split("-")[1])):
            n = int(f.stem.split("-")[1])
            if pages is None or n in pages:
                out.append((n, np.array(Image.open(f).convert("L"))))
    return out


def estimate_skew(gray, span=1.5, step=0.05):
    """Skew angle in degrees (rotate by this to straighten) found by maximising the sharpness of the row projection."""
    small = ndimage.zoom((gray < DARK).astype(np.float32), 0.33, order=1)
    best, best_a = -1.0, 0.0
    for a in np.arange(-span, span + 1e-9, step):
        r = ndimage.rotate(small, a, reshape=False, order=1)
        s = float(np.var(r.sum(1)))
        if s > best:
            best, best_a = s, float(a)
    return best_a


def deskew(gray, angle):
    if abs(angle) < 0.02:
        return gray
    return ndimage.rotate(gray, angle, reshape=False, order=1, cval=255).astype(np.uint8)


# ---------------------------------------------------------------- staves
def _runs(idx, gap=2):
    out = []
    if len(idx) == 0:
        return out
    s = p = int(idx[0])
    for y in idx[1:]:
        if y - p > gap:
            out.append((s, p))
            s = int(y)
        p = int(y)
    out.append((s, p))
    return out


def find_staves(gray):
    """Five-line staves on a straightened page -> list of dicts {top, bottom, il, left, right}, top to bottom.

    top/bottom are the centre rows of the first and fifth line, il the interline in pixels, left/right the ink extent of the
    middle line. Rows count as staff-line rows when more than half the page width is ink there."""
    dark = gray < DARK
    h, w = dark.shape
    rows = dark.sum(1)
    thr = 0.5 * w
    if rows.max() < thr:
        thr = 0.5 * rows.max()
    cand = np.where(rows >= thr)[0]
    centres = [(a + b) / 2 for a, b in _runs(cand)]
    staves, i = [], 0
    while i + 4 < len(centres):
        five = centres[i:i + 5]
        gaps = np.diff(five)
        il = float(np.median(gaps))
        if il >= 4 and np.all(np.abs(gaps - il) <= 0.3 * il):
            mid = dark[int(round(five[2]))]
            xs = np.where(mid)[0]
            staves.append({"top": five[0], "bottom": five[4], "il": il, "left": int(xs.min()), "right": int(xs.max())})
            i += 5
        else:
            i += 1
    return drop_decor(gray, staves)


def drop_decor(gray, staves):
    """Remove ruled lines that are title lettering, not music: past the header area their body is far inkier than a real
    staff's. Needs at least four staves to judge (the decoration is one extra among a page of systems)."""
    if len(staves) < 4:
        return staves
    dens = []
    for st in staves:
        ink, r0 = _ink_without_lines(gray, st)
        a, b = int(st["top"] - r0 + 3), int(st["bottom"] - r0 - 3)
        x0 = min(int(st["left"] + 6 * st["il"]), st["right"] - 1)
        dens.append(float(ink[a:b, x0:st["right"]].mean()))
    med = float(np.median(dens))
    return [st for st, d in zip(staves, dens) if d <= DECOR_DENSITY * med]


def consistent(staves, tol=0.15):
    """True for a single-melody lead sheet: every staff has about the same interline and left edge, and the staves are evenly
    spaced down the page (a grand-staff page alternates small gaps inside a system with large ones between systems)."""
    if not staves:
        return False
    il = np.median([s["il"] for s in staves])
    left = np.median([s["left"] for s in staves])
    if not all(abs(s["il"] - il) <= tol * il and abs(s["left"] - left) <= 4 * il for s in staves):
        return False
    gaps = [b["top"] - a["bottom"] for a, b in zip(staves, staves[1:])]
    return len(gaps) < 2 or max(gaps) <= GAP_SPREAD * min(gaps)


# ---------------------------------------------------------------- headers
def _ink_without_lines(gray, st):
    """Dark mask of the rows around a staff with the five staff lines removed."""
    il = st["il"]
    r0, r1 = int(st["top"] - 3 * il), int(st["bottom"] + 3 * il)
    r0 = max(r0, 0)
    dark = gray[r0:r1] < DARK
    for k in range(5):
        c = int(round(st["top"] + k * (st["bottom"] - st["top"]) / 4)) - r0
        lo, hi = max(c - 2, 0), min(c + 3, dark.shape[0])
        # remove only line pixels: keep a pixel when ink continues above or below the line band
        above = dark[max(lo - 1, 0)]
        below = dark[min(hi, dark.shape[0] - 1)]
        dark[lo:hi] &= (above | below)[None, :]
    return dark, r0


def barline_right(gray, st):
    """Column just right of the system's left barline (or the staff's left edge when there is none)."""
    il = st["il"]
    c0, c1 = max(st["left"] - 6, 0), int(st["left"] + 1.2 * il)
    r0, r1 = int(st["top"] + 3), int(st["bottom"] - 3)
    cov = (gray[r0:r1, c0:c1] < DARK).mean(0)
    solid = np.where(cov >= 0.85)[0]
    if len(solid) == 0:
        return st["left"]
    run = _runs(solid, gap=1)[0]
    return c0 + run[1] + 1


def has_header(gray, st):
    """True when a clef stands just right of the left barline: one connected shape (staff lines removed) at least CLEF_HEIGHT
    interlines tall that reaches above the top line and below the bottom line. Chord letters, lyrics, stems and beams never
    do all three."""
    il = st["il"]
    ink, r0 = _ink_without_lines(gray, st)
    xs = barline_right(gray, st) + 2
    win = ink[:, xs:int(xs + 3.5 * il)]
    win = ndimage.binary_closing(win, structure=np.ones((5, 3)))
    lab, _ = ndimage.label(win, structure=np.ones((3, 3)))
    for sl in ndimage.find_objects(lab):
        height = (sl[0].stop - sl[0].start) / il
        top = (sl[0].start + r0 - st["top"]) / il
        bot = (sl[0].stop + r0 - st["bottom"]) / il
        if height >= CLEF_HEIGHT and top <= -CLEF_REACH and bot >= CLEF_REACH:
            return True
    return False


def header_width(gray, st):
    """(x start, x end) of the header cluster on a system that has one: from the barline to the first run of empty columns
    (at least HEADER_GAP interlines) after the clef, capped at HEADER_MAX interlines."""
    il = st["il"]
    ink, r0 = _ink_without_lines(gray, st)
    xs = barline_right(gray, st) + 2
    cols = ink[int(st["top"] - r0 - 0.5 * il):int(st["bottom"] - r0 + 0.5 * il)].sum(0)
    empty = cols < 1
    need = int(HEADER_GAP * il)
    x = int(2.0 * il)            # the clef alone is about two interlines wide
    limit = int(HEADER_MAX * il)
    while xs + x < ink.shape[1] and x < limit:
        seg = empty[xs + x:xs + x + need]
        if len(seg) == need and seg.all():
            break
        x += 1
    return xs, xs + min(x + int(0.3 * il), limit)


# ---------------------------------------------------------------- page assembly
def _system_rows(staves, i, h):
    """Row range [r0, r1) that belongs to staff i: halfway to the neighbours, or the crop margins at the page ends."""
    st = staves[i]
    il = st["il"]
    r0 = int(st["top"] - CROP_ABOVE * il) if i == 0 else int((staves[i - 1]["bottom"] + st["top"]) / 2)
    r1 = int(st["bottom"] + CROP_BELOW * il) if i == len(staves) - 1 else int((st["bottom"] + staves[i + 1]["top"]) / 2)
    return max(r0, 0), min(r1, h)


def analyze(pdf, dpi=300):
    """What prepare() would do, per page: staves found, which have a header, the header template's source, no pixels written."""
    pages = []
    for n, g in rasterise(pdf, dpi):
        ang = estimate_skew(g)
        g2 = deskew(g, ang)
        staves = find_staves(g2)
        info = {"page": n, "skew": round(ang, 2), "staves": len(staves), "consistent": consistent(staves), "headers": []}
        if staves:
            info["headers"] = [bool(has_header(g2, s)) for s in staves]
            info["il"] = round(float(np.median([s["il"] for s in staves])), 1)
        pages.append(info)
    return pages


def needs_prep(report):
    """Fakebook pattern: on consistent single-staff pages, at least one system carries a clef and at least MISSING_SHARE of
    the systems carry none."""
    flags = [h for p in report if p["consistent"] for h in p["headers"]]
    return any(flags) and flags.count(False) / len(flags) >= MISSING_SHARE


ASK = "I can't read the clef or the time signature on this score, what is it?"


def prepare(pdf, out_pdf, dpi=300):
    """Straighten, crop and inject headers; write the pages as a new PDF. Returns a report dict with "status":
    "ok" (written), "nothing" (no consistent single-staff pages: nothing written) or "need_user" (a header could not be
    located or its end is ambiguous: nothing written; "ask" holds the question to put to the person). Pages without a
    consistent single-staff layout are copied through unchanged."""
    pages = rasterise(pdf, dpi)
    prepped, report, template = [], [], None
    # pass 1: straighten, find staves, find the header template (first system that has one)
    for n, g in pages:
        ang = estimate_skew(g)
        g2 = deskew(g, ang)
        staves = find_staves(g2)
        ok = consistent(staves)
        flags = [bool(has_header(g2, s)) for s in staves] if ok else []
        prepped.append((n, g2, staves, ok, flags))
        if template is None and ok and any(flags):
            i = flags.index(True)
            st = staves[i]
            x0, x1 = header_width(g2, st)
            il = st["il"]
            r0, r1 = int(st["top"] - 3 * il), int(st["bottom"] + 3 * il)
            piece = g2[max(r0, 0):r1, x0:x1].copy()
            # keep the staff lines, the clef, key and time signature; drop chord text and lyrics outside the clef's reach
            keep_top = int(st["top"] - 2.2 * il) - max(r0, 0)
            keep_bot = int(st["bottom"] + 2.2 * il) - max(r0, 0)
            piece[:max(keep_top, 0)] = 255
            piece[max(keep_bot, 0):] = 255
            template = {"img": piece, "top_row": int(round(st["top"])) - max(r0, 0), "il": il, "width": x1 - x0}
    if not any(ok for _, _, _, ok, _ in prepped):
        return {"status": "nothing", "pages": report}
    if template is None:
        return {"status": "need_user", "ask": ASK, "why": "no system on any page has a clef-sized shape at its left edge"}
    if template["width"] >= HEADER_MAX * template["il"] - 3:
        return {"status": "need_user", "ask": ASK, "why": "the header's right edge is ambiguous (it runs into the first notes)"}
    out_pages, injected = [], []
    for n, g2, staves, ok, flags in prepped:
        rep = {"page": n, "staves": len(staves), "injected": [], "cropped": False}
        if not ok:
            out_pages.append(Image.fromarray(g2))
            report.append(rep)
            continue
        h, w = g2.shape
        hw = template["width"]
        sys_imgs = []
        r_first, _ = _system_rows(staves, 0, h)
        _, r_last = _system_rows(staves, len(staves) - 1, h)
        rep["cropped"] = r_first > 0 or r_last < h
        for i, st in enumerate(staves):
            r0, r1 = _system_rows(staves, i, h)
            seg = g2[r0:r1]
            if flags[i]:
                new = np.full((r1 - r0, w + hw), 255, np.uint8)
                new[:, :w] = seg
            else:
                xb = barline_right(g2, st)
                new = np.full((r1 - r0, w + hw), 255, np.uint8)
                new[:, hw:w + hw] = seg                       # everything moves right as a block (chords/lyrics stay whole)
                band0 = int(st["top"] - 0.8 * st["il"]) - r0
                band1 = int(st["bottom"] + 0.8 * st["il"]) - r0
                band0, band1 = max(band0, 0), min(band1, new.shape[0])
                new[band0:band1, :xb] = 255
                new[band0:band1, :xb] = seg[band0:band1, :xb]   # the staff rows keep the left barline in place...
                new[band0:band1, xb:xb + hw] = 255              # ...and open a gap right after it for the header
                # paste the header with its top staff line on this staff's top line
                tpl = template["img"]
                scale = st["il"] / template["il"]
                if abs(scale - 1) > 0.03:
                    tpl = np.array(Image.fromarray(tpl).resize((max(int(tpl.shape[1] * scale), 1), max(int(tpl.shape[0] * scale), 1)), Image.LANCZOS))
                top_in_seg = int(round(st["top"])) - r0
                y0 = top_in_seg - int(round(template["top_row"] * scale))
                ys0, ys1 = max(y0, 0), min(y0 + tpl.shape[0], new.shape[0])
                new[ys0:ys1, xb:xb + tpl.shape[1]] = np.minimum(new[ys0:ys1, xb:xb + tpl.shape[1]], tpl[ys0 - y0:ys1 - y0])
                rep["injected"].append(i + 1)
            sys_imgs.append(new)
        out_pages.append(Image.fromarray(np.vstack(sys_imgs)))
        report.append(rep)
    first = out_pages[0]
    first.save(out_pdf, save_all=True, append_images=out_pages[1:], resolution=float(dpi))
    return {"status": "ok", "pages": report, "header_width": int(template["width"]), "dpi": dpi}


# ---------------------------------------------------------------- reading aid
_TREBLE_STEPS = ["C6", "B5", "A5", "G5", "F5", "E5", "D5", "C5", "B4", "A4", "G4", "F4", "E4", "D4", "C4"]   # top line F5 = index 4


def _draw_ruler(im, st, r0):
    """Faint line at every note position of a treble staff, letters in the left margin."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    half = st["il"] / 2
    for k, name in enumerate(_TREBLE_STEPS):
        y = st["top"] - r0 + (k - 4) * half
        on_line = name in ("F5", "D5", "B4", "G4", "E4")
        d.line([(0, y), (im.width, y)], fill=(150, 190, 255) if on_line else (255, 200, 200), width=1)
        d.text((10, y - 5), name, fill=(0, 0, 160) if on_line else (170, 0, 0))
        d.text((im.width - 28, y - 5), name, fill=(0, 0, 160) if on_line else (170, 0, 0))

def strips(pdf, out_dir, bars_per_system=None, per_image=3, dpi=200, ruler=False):
    """Cut every page of a lead sheet into one strip per system and stack `per_image` strips in each PNG (strips_NN.png),
    each strip labelled "p<page> s<system>" and, when `bars_per_system` ([[bars of each system on page 1], ...]) is given,
    with the number of bars Audiveris found there, so a dropped or merged bar shows up by eye. With `ruler`, faint lines mark
    every note position of a treble staff (F5 on the top line down to E4 on the bottom line, D4/C4 and G5-C6 beyond) and the
    note names stand in the left margin, so a head's pitch can be read straight off. Returns the PNG paths."""
    from PIL import ImageDraw
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pieces = []
    for pi, (n, g) in enumerate(rasterise(pdf, dpi)):
        g2 = deskew(g, estimate_skew(g))
        staves = find_staves(g2)
        for i, st in enumerate(staves):
            r0, r1 = _system_rows(staves, i, g2.shape[0])
            im = Image.fromarray(g2[r0:r1]).convert("RGB")
            if ruler:
                _draw_ruler(im, st, r0)
            tag = f"p{n} s{i + 1}"
            if bars_per_system and pi < len(bars_per_system) and i < len(bars_per_system[pi]):
                tag += f"   Audiveris: {bars_per_system[pi][i]} bars"
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, 8 * len(tag) + 12, 18], fill=(255, 235, 140))
            d.text((6, 3), tag, fill=(0, 0, 0))
            pieces.append(im)
    paths = []
    for k in range(0, len(pieces), per_image):
        group = pieces[k:k + per_image]
        sheet = Image.new("RGB", (max(i.width for i in group), sum(i.height for i in group)), "white")
        y = 0
        for im in group:
            sheet.paste(im, (0, y))
            y += im.height
        path = out_dir / f"strips_{k // per_image + 1:02d}.png"
        sheet.save(path)
        paths.append(path)
    return paths

"""lib/scorekit/prep.py and the p2m octave helper: staff finding, decorative-line rejection, clef detection, header copy and
crop on synthetic lead-sheet pages (numpy arrays; no PDFs, Audiveris or MuseScore needed).

Run:  python3 -m unittest tests.test_prep -v     (from the repo root)
"""
import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lib.scorekit import prep  # noqa: E402

IL = 20          # interline of the synthetic pages
W, H = 1200, 1700


def line(img, y, x0, x1, thick=3):
    img[y - thick // 2:y - thick // 2 + thick, x0:x1] = 0


def box(img, y0, y1, x0, x1):
    img[int(y0):int(y1), int(x0):int(x1)] = 0


def staff(img, top, x0=100, x1=1100):
    for k in range(5):
        line(img, top + k * IL, x0, x1)
    box(img, top, top + 4 * IL, x0, x0 + 4)                 # left barline


def page(with_header=(True, False, False), banner=True, decor=False):
    img = np.full((H, W), 255, np.uint8)
    tops = [400, 760, 1120]
    if banner:                                               # title lettering well above the first staff
        box(img, 80, 150, 300, 900)
    if decor:                                                # ruled lines under inky lettering, like a hand-drawn title
        for k in range(5):
            line(img, 200 + k * IL, 100, 1100)
        box(img, 190, 290, 200, 1000)
    for top, header in zip(tops, with_header):
        staff(img, top)
        box(img, top - 3.5 * IL, top - 2.5 * IL, 130, 150)   # a chord letter above the first note
        box(img, top + 6 * IL, top + 6.8 * IL, 130, 160)     # a lyric below
        if header:
            box(img, top - 1.8 * IL, top + 4 * IL + 1.8 * IL, 118, 124)   # clef: one tall shape
            box(img, top - 0.2 * IL, top + 1.5 * IL, 150, 158)            # key signature mark
            box(img, top + 0.5 * IL, top + 3.5 * IL, 185, 200)            # time signature
        box(img, top + 1 * IL, top + 1 * IL + 14, 280, 296)               # a note head
        box(img, top - 2.5 * IL, top + 1 * IL + 7, 294, 297)              # its stem, shorter than a clef
    return img


class Facts(unittest.TestCase):
    def test_key(self):
        for text_, want in (("G", 1), ("G major", 1), ("Bb", -2), ("E minor", 1), ("Am", 0), ("2", 2), ("-3", -3), ("F#", 6)):
            self.assertEqual(prep.key_to_fifths(text_), want, text_)
        with self.assertRaises(ValueError):
            prep.key_to_fifths("H")

    def test_time(self):
        self.assertEqual(prep.parse_time("4/4"), (4, 4))
        self.assertEqual(prep.parse_time("6/8"), (6, 8))
        self.assertEqual(prep.parse_time("C"), (4, 4))
        self.assertEqual(prep.parse_time("cut"), (2, 2))

    def test_clef(self):
        self.assertEqual(prep.parse_clef("treble"), 0)
        self.assertEqual(prep.parse_clef("Treble 8vb"), -1)
        self.assertEqual(prep.parse_clef("tenor"), -1)
        with self.assertRaises(ValueError):
            prep.parse_clef("bass")


class Staves(unittest.TestCase):
    def test_three_staves(self):
        st = prep.find_staves(page())
        self.assertEqual(len(st), 3)
        for s, top in zip(st, (400, 760, 1120)):
            self.assertAlmostEqual(s["top"], top, delta=2)
            self.assertAlmostEqual(s["il"], IL, delta=1)
            self.assertAlmostEqual(s["left"], 100, delta=3)

    def test_decorative_lines_are_not_a_staff(self):
        st = prep.find_staves(page(decor=True))
        self.assertEqual(len(st), 3)
        self.assertGreater(st[0]["top"], 300)

    def test_skew_is_found_and_removed(self):
        img = page()
        tilted = ndimage.rotate(img, 0.6, reshape=False, order=1, cval=255).astype(np.uint8)
        angle = prep.estimate_skew(tilted)
        self.assertAlmostEqual(angle, -0.6, delta=0.15)
        self.assertEqual(len(prep.find_staves(prep.deskew(tilted, angle))), 3)


class Headers(unittest.TestCase):
    def test_only_the_clef_counts(self):
        img = page()
        st = prep.find_staves(img)
        self.assertEqual([prep.has_header(img, s) for s in st], [True, False, False])

    def test_header_ends_before_the_first_note(self):
        img = page()
        st = prep.find_staves(img)
        x0, x1 = prep.header_width(img, st[0])
        self.assertGreaterEqual(x1, 200)     # past the time signature
        self.assertLess(x1, 280)             # but not into the first note head

    def test_needs_prep_pattern(self):
        self.assertTrue(prep.needs_prep([{"consistent": True, "headers": [True, False, False]}]))
        self.assertFalse(prep.needs_prep([{"consistent": True, "headers": [True, True, True]}]))
        self.assertFalse(prep.needs_prep([{"consistent": True, "headers": [False, False]}]))


class Prepare(unittest.TestCase):
    def run_prepare(self, pages):
        """prepare() on in-memory pages; returns (report, the pages of the written PDF as arrays)."""
        original = prep.rasterise
        prep.rasterise = lambda pdf, dpi=300, pages_=None: [(i + 1, p) for i, p in enumerate(pages)]
        try:
            with tempfile.TemporaryDirectory() as td:
                out = Path(td) / "out.pdf"
                res = prep.prepare("ignored.pdf", out)
                prep.rasterise = original
                imgs = [im for _, im in prep.rasterise(out, 300)] if res["status"] == "ok" else []
                return res, imgs
        finally:
            prep.rasterise = original

    @unittest.skipUnless(shutil.which("pdftoppm"), "pdftoppm (poppler) not installed")
    def test_header_copied_and_banner_cropped(self):
        res, imgs = self.run_prepare([page(), page((False, False, False))])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["pages"][0]["injected"], [2, 3])
        self.assertEqual(res["pages"][1]["injected"], [1, 2, 3])
        self.assertTrue(res["pages"][0]["cropped"])
        for img in imgs:
            st = prep.find_staves(img)
            self.assertEqual(len(st), 3)
            self.assertTrue(all(prep.has_header(img, s) for s in st), "every system now starts with a clef")
        # the title banner (rows 80-150 of the original) is gone: the first staff now sits near the top
        self.assertLess(prep.find_staves(imgs[0])[0]["top"], 400)

    def test_no_clef_anywhere_asks_the_person(self):
        res, _ = self.run_prepare([page((False, False, False))])
        self.assertEqual(res["status"], "need_user")
        self.assertIn("clef", res["ask"])

    def test_page_without_staves_is_left_alone(self):
        res, _ = self.run_prepare([np.full((H, W), 255, np.uint8)])
        self.assertEqual(res["status"], "nothing")


class OctaveShift(unittest.TestCase):
    def test_shift_octaves(self):
        spec_ = importlib.util.spec_from_file_location("p2m", ROOT / "py scripts" / "pdf_to_musescore" / "p2m.py")
        p2m = importlib.util.module_from_spec(spec_)
        spec_.loader.exec_module(p2m)
        text_ = "m1 VOICE v1: D6/12 F#5~/6 r/6 C5+E5/24:la\nm2 VOICE v1: R\n"
        got = p2m.shift_octaves(text_, -1)
        self.assertIn("D5/12", got)
        self.assertIn("F#4~/6", got)
        self.assertIn("C4+E4/24:la", got)
        self.assertIn("m2 VOICE v1: R", got)


if __name__ == "__main__":
    unittest.main()

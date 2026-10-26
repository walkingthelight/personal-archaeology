"""MuseScore 4 command-line wrappers and review images: convert MusicXML to .mscz, render pages to PNG, and build
side-by-side crops (PDF vs score) labelled with measure numbers.

Project: pdf -> MuseScore
Status: active
Needs: MuseScore 4 (mscore), pdftoppm (poppler), pip: Pillow
"""
import subprocess
from pathlib import Path

MSCORE = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"

DEFAULT_STYLE = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="4.20"><Style>
<hideEmptyStaves>1</hideEmptyStaves><dontHideStavesInFirstSystem>0</dontHideStavesInFirstSystem>
<lyricsMinDistance>1.0</lyricsMinDistance></Style></museScore>
"""


def to_mscz(musicxml, mscz, style_text=DEFAULT_STYLE):
    """Convert (always `-f`: without it measure-length warnings crash the importer). Judged by the file existing."""
    style = Path(mscz).with_suffix(".mss")
    style.write_text(style_text, encoding="utf-8")
    subprocess.run([MSCORE, "-f", "-S", str(style), "-o", str(mscz), str(musicxml)], capture_output=True)
    if not Path(mscz).exists():
        raise RuntimeError("MuseScore produced no file for " + str(musicxml))
    return Path(mscz)


def render_pages(mscz, png_stem, dpi=80):
    subprocess.run([MSCORE, "-f", "-r", str(dpi), "-o", str(png_stem) + ".png", str(mscz)], capture_output=True)
    return sorted(Path(png_stem).parent.glob(Path(png_stem).name + "-*.png"))


def measure_crops(pdf, layout, out_png, measures, dpi=170, pad=(40, 30)):
    """Side by side crops of the PDF systems that contain `measures` (Audiveris stack numbers)."""
    from PIL import Image
    ims, cache = [], {}
    wanted = set(measures)
    for pg in layout:
        for sysm in pg["systems"]:
            for j, (l, r) in enumerate(sysm["stacks"]):
                n = sysm["first_stack"] + j
                if n not in wanted:
                    continue
                if pg["page"] not in cache:
                    tmp = Path(out_png).with_suffix(f".p{pg['page']}")
                    subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pg["page"]), "-l", str(pg["page"]), "-png", str(tmp)] + [str(pdf)], capture_output=True)
                    cache[pg["page"]] = Image.open(sorted(Path(tmp).parent.glob(tmp.name + "*.png"))[0]).convert("RGB")
                    for f in Path(tmp).parent.glob(tmp.name + "*.png"):
                        f.unlink()
                k = pg["width_ratio"] * dpi / 72      # omr pixels -> image pixels
                y0, y1 = sysm["y"]
                ims.append(cache[pg["page"]].crop((max(0, int(l * k) - 6), max(0, int(y0 * k) - pad[0] * 2), int(r * k) + 6, int(y1 * k) + pad[1] * 2)))
    if not ims:
        return None
    W = sum(i.width for i in ims) + 10 * len(ims)
    out = Image.new("RGB", (W, max(i.height for i in ims)), "white")
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.width + 10
    out.save(out_png)
    return Path(out_png)

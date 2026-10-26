"""Audiveris wrapper and reader for its .omr project: runs recognition on a PDF, unpacks the MusicXML, and reports the
page / system / measure layout (which staves belong to which part, where each measure sits).

Project: pdf -> MuseScore
Status: active
Needs: Audiveris 5.11 (Audiveris.app), stdlib only
"""
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

AUDIVERIS_JAVA = "/Applications/Audiveris.app/Contents/runtime/Contents/Home/bin/java"
AUDIVERIS_CP = "/Applications/Audiveris.app/Contents/app/*"


def expand_pages(spec_text):
    """'2-4,6' -> [2, 3, 4, 6]"""
    out = []
    for part in spec_text.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        elif part:
            out.append(int(part))
    return out


def failed_sheets(log_text, pages):
    """Pages Audiveris rejected: its log names them by position in the requested list (`[in#K]`)."""
    import re
    bad = set()
    for m in re.finditer(r"\[in#(\d+)\].*Error processing stub", log_text):
        bad.add(int(m.group(1)))
    return sorted(p for p in bad if p in pages)


def run_audiveris(pdf, out_dir, sheets=None, retries=3):
    """Recognise `pdf` (optionally only `sheets`, e.g. '2-6'). A page with no staves aborts the whole batch, so rejected pages are
    dropped and the run is repeated (up to `retries` times). Returns (MusicXML path, list of .mxl files)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = expand_pages(sheets) if sheets else None
    for attempt in range(retries + 1):
        cmd = [AUDIVERIS_JAVA, "-cp", AUDIVERIS_CP, "Audiveris", "-batch", "-transcribe", "-export", "-save"]
        if pages:
            cmd += ["-sheets", ",".join(map(str, pages))]
        cmd += ["-output", str(out_dir), str(pdf)]      # -sheets must come before -output (it swallows following numbers)
        log = subprocess.run(cmd, capture_output=True, text=True)
        text = log.stdout + "\n" + log.stderr
        (out_dir / "audiveris.log").write_text(text, encoding="utf-8")
        mxl = sorted(out_dir.glob("*.mxl"))
        if mxl:
            return unpack(mxl[0], out_dir / "mx"), mxl
        bad = failed_sheets(text, pages or [])
        if not bad or attempt == retries:
            break
        pages = [p for p in pages if p not in bad]
        (out_dir / "pages_dropped.txt").write_text(f"dropped pages Audiveris rejected: {bad}\n", encoding="utf-8")
    raise RuntimeError("Audiveris exported nothing; see " + str(out_dir / "audiveris.log"))


def unpack(mxl, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(mxl) as z:
        names = [n for n in z.namelist() if n.endswith(".xml") and "container" not in n]
        z.extract(names[0], dest)
    return dest / names[0]


def unpack_omr(omr, dest):
    dest = Path(dest)
    with zipfile.ZipFile(omr) as z:
        z.extractall(dest)
    return dest


def layout(omr_dir, pdf_widths):
    """Page/system/stack layout from the unpacked .omr.

    pdf_widths: {page: pdf page width in points}. Returns [{'page', 'width_ratio', 'systems': [{'staves': n, 'part_ids': [...],
    'part_staves': [[staff ids]], 'y': (top, bottom) of the system in omr pixels, 'stacks': [(left, right)], 'first_stack': k}]}], with stack numbers running across pages.
    """
    pages = sorted(int(p.name.split("#")[1]) for p in Path(omr_dir).glob("sheet#*"))
    out, stack_no = [], 0
    for page in pages:
        root = ET.parse(Path(omr_dir) / f"sheet#{page}" / f"sheet#{page}.xml").getroot()
        ratio = pdf_widths[page] / float(root.find("picture").get("width"))
        systems = []
        for sysm in root.iter("system"):
            stacks = [(float(s.get("left")), float(s.get("right"))) for s in sysm.findall("stack")]
            parts = sysm.findall("part")
            ys = [float(p.get("y")) for st in sysm.iter("staff") for ln in (st.find("lines")[0], st.find("lines")[-1]) for p in ln.findall("point")]
            systems.append({"y": (min(ys), max(ys)), "staves": len(list(sysm.iter("staff"))), "part_ids": [int(p.get("id")) for p in parts],
                            "part_staves": [[int(s.get("id")) for s in p.iter("staff")] for p in parts],
                            "stacks": stacks, "first_stack": stack_no + 1})
            stack_no += len(stacks)
        out.append({"page": page, "width_ratio": ratio, "systems": systems})
    return out


def staff_roles(n_staves, npiano):
    """Role of each staff top-down: the last `npiano` staves are the piano (rh/lh), the rest vocal."""
    roles = ["voc"] * (n_staves - npiano)
    if npiano == 2:
        roles += ["rh", "lh"]
    elif npiano == 1:
        roles += ["rh"]
    return roles


def default_staff_names(n_vocal):
    """Bottom-aligned names for vocal staves: VOICE is the lowest, then V2, V3 above it (the usual divisi layout)."""
    if n_vocal <= 0:
        return []
    names = ["VOICE"] + [f"V{i}" for i in range(2, n_vocal + 1)]
    return list(reversed(names))

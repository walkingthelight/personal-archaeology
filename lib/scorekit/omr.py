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


def run_audiveris(pdf, out_dir, sheets=None):
    """Recognise `pdf` (optionally only `sheets`, e.g. '2-6' to skip cover pages; a page with no staves aborts the batch).
    Returns the unpacked MusicXML path inside out_dir/mx/."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [AUDIVERIS_JAVA, "-cp", AUDIVERIS_CP, "Audiveris", "-batch", "-transcribe", "-export", "-save"]
    if sheets:
        cmd += ["-sheets", sheets]
    cmd += ["-output", str(out_dir), str(pdf)]      # -sheets must come before -output (it swallows following numbers)
    log = subprocess.run(cmd, capture_output=True, text=True)
    (out_dir / "audiveris.log").write_text(log.stdout + "\n" + log.stderr, encoding="utf-8")
    mxl = sorted(out_dir.glob("*.mxl"))
    if not mxl:
        raise RuntimeError("Audiveris exported nothing; see " + str(out_dir / "audiveris.log"))
    return unpack(mxl[0], out_dir / "mx"), sorted(out_dir.glob("*.mxl"))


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
    names = ["VOICE"] + [f"V{i}" for i in range(2, n_vocal + 1)]
    return list(reversed(names))

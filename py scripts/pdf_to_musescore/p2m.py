"""PDF score -> MuseScore, version 2: a work folder per score holding Audiveris's output, an editable text spec, an overrides
file and the checks, so every correction is a line of text that survives a rebuild.

Subcommands (NAME = work folder under pa.paths.PDF_TO_MUSESCORE):
  probe PDF       what kind of PDF (vector / scan, dpi, music font) and which pages hold music; no Audiveris
  init NAME PDF [--pages 2-6] [--piano 2] [--font Doremi|MScore|Maestro]   run Audiveris (pages auto-detected unless given),
                  write project.json + spec_auto.txt + triage.json and print the verdict: convert / risky / skip, with reasons
  triage NAME     re-print the verdict from triage.json
  build NAME      spec_auto.txt + overrides.txt -> spec_final.txt, out.musicxml; runs the structure checks
  check NAME      structure checks, plus (vector PDFs) every pitch and accidental against the PDF's music-font glyphs
  render NAME     out.musicxml -> <title>.mscz and page PNGs
  crops NAME M..  side-by-side PDF crops for Audiveris measure numbers M (for reading a measure by eye)
  deliver NAME --as "File name"   copy the .mscz and NAME/changelog.md into My Scores (never overwrites)
Edit project.json (meter/key/clef maps, repeats, marks, skip_stacks) and overrides.txt (spec lines that replace a voice;
`DELETE` removes one); rerun build. Lyrics, chord symbols and articulations are not handled here.

Usage: python3 "py scripts/pdf_to_musescore/p2m.py" init Chandelier chandelier.pdf --pages 2-9
Project: pdf -> MuseScore
Status: active
Needs: Audiveris, MuseScore 4, pdftoppm; pip: pdfplumber, Pillow
"""
import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lib.scorekit import builder, checks, fonts, omr, render, spec, triage  # noqa: E402
from pa import paths  # noqa: E402


def work(name):
    return paths.PDF_TO_MUSESCORE / name


def load_project(name):
    return json.loads((work(name) / "project.json").read_text(encoding="utf-8"))


def pdf_widths(pdf):
    import pdfplumber
    with pdfplumber.open(pdf) as doc:
        return {i + 1: float(p.width) for i, p in enumerate(doc.pages)}


def part_roles(sysm, npiano):
    """(piano part id or None, [vocal part ids top-down]) for one system, from Audiveris's own part grouping."""
    ids, staves = sysm["part_ids"], sysm["part_staves"]
    piano = None
    if npiano:
        for pid, st in zip(ids, staves):
            if len(st) >= npiano:
                piano = pid
    return piano, [pid for pid in ids if pid != piano]


def system_of(layout, n):
    for pg in layout:
        for sysm in pg["systems"]:
            if sysm["first_stack"] <= n < sysm["first_stack"] + len(sysm["stacks"]):
                return sysm
    raise KeyError(n)


def cmd_init(a):
    w = work(a.name)
    if (w / "project.json").exists():
        sys.exit(f"{w} already exists; delete it or pick another NAME (nothing was changed)")
    prof = triage.pdf_profile(a.pdf)
    pages = a.pages or triage.page_spec(triage.music_pages(a.pdf))
    print(f"PDF: {prof['kind']}, {prof['pages']} pages" + (f", {prof['min_dpi']} dpi" if prof["min_dpi"] else "") + f"; music pages: {pages}")
    w.mkdir(parents=True)
    pdf = w / "in.pdf"
    shutil.copy(a.pdf, pdf)
    a.pages = pages
    try:
        xml_path, mxls = omr.run_audiveris(pdf, w / "audiveris", a.pages)
    except RuntimeError as e:
        (w / "triage.json").write_text(json.dumps({"verdict": "skip", "reasons": [str(e)], "profile": prof}, indent=1), encoding="utf-8")
        sys.exit("SKIP: " + str(e))
    omr_dir = omr.unpack_omr(next((w / "audiveris").glob("*.omr")), w / "audiveris" / "omr")
    lay = omr.layout(omr_dir, pdf_widths(pdf))
    prof_name = a.font or prof["font_profile"]
    log_text = (w / "audiveris" / "audiveris.log").read_text(encoding="utf-8", errors="replace")
    extra = [omr.unpack(x, w / "audiveris" / ("mx_" + x.stem)) for x in mxls[1:]]
    metrics = triage.analyze(xml_path, lay, log_text, a.piano, extra)
    kind, reasons = triage.verdict(prof, metrics)
    (w / "triage.json").write_text(json.dumps({"verdict": kind, "reasons": reasons, "profile": prof, "metrics": metrics}, indent=1), encoding="utf-8")
    print_verdict(kind, reasons, metrics)
    nstacks = sum(len(s["stacks"]) for p in lay for s in p["systems"])
    most_vocal = 0
    for pg in lay:
        for s in pg["systems"]:
            _, voc = part_roles(s, a.piano)
            most_vocal = max(most_vocal, len(voc))
    voc_keys = omr.default_staff_names(most_vocal)
    staves = [{"key": k, "part": "V" + k, "clef": "G"} for k in voc_keys]
    parts = [{"id": "V" + k, "name": "Voice" if k == "VOICE" else k, "abbr": k, "program": 54} for k in voc_keys]
    if a.piano:
        parts.append({"id": "PNO", "name": "Piano", "abbr": "Pno.", "program": 1})
        staves += [{"key": "RH", "part": "PNO", "clef": "G"}] + ([{"key": "LH", "part": "PNO", "clef": "F"}] if a.piano == 2 else [])
    root = ET.parse(xml_path).getroot()
    xml_parts = root.findall("part")
    n_xml = max(len(p.findall("measure")) for p in xml_parts)
    meter, key = [], []
    for m in xml_parts[0].findall("measure"):
        at = m.find("attributes")
        if at is None:
            continue
        if at.find("time") is not None:
            meter.append([int(m.get("number")), [int(at.findtext("time/beats")), int(at.findtext("time/beat-type"))]])
        if at.find("key") is not None:
            key.append([int(m.get("number")), int(at.findtext("key/fifths"))])
    project = {"title": a.name, "creators": [], "rights": "", "credits": [], "U": 12, "pages": a.pages, "piano_staves": a.piano,
               "font": prof_name, "parts": parts, "staves": staves, "nmeas": nstacks, "skip_stacks": [],
               "time": meter or [[1, [4, 4]]], "key": key or [[1, 0]], "cut_time": False, "clef_changes": {},
               "barlines": {}, "marks": [], "detected_by_audiveris": {"xml_measures": n_xml, "stacks": nstacks}}
    (w / "project.json").write_text(json.dumps(project, indent=1), encoding="utf-8")
    (w / "layout.json").write_text(json.dumps(lay), encoding="utf-8")
    (w / "overrides.txt").write_text("# spec lines that replace a voice; `DELETE` removes one\n", encoding="utf-8")
    text = auto_spec(project, lay, xml_path)
    (w / "spec_auto.txt").write_text(text, encoding="utf-8")
    (w / "xml_path.txt").write_text(str(xml_path), encoding="utf-8")
    print(f"Audiveris: {nstacks} measures, {most_vocal} vocal staff/staves, font profile: {prof_name or 'none (scan or unknown font: no glyph check)'}")
    print("Wrote", w / "project.json", "and spec_auto.txt. Edit project.json (title, credits, meter/key, repeats), then: build")
    report_structure(spec.read_lines(text), project)


def print_verdict(kind, reasons, metrics=None):
    print({"convert": "VERDICT: convert", "risky": "VERDICT: risky (convertible, plan for the items below)", "skip": "VERDICT: skip"}[kind])
    for r in reasons:
        print("  -", r)
    if metrics:
        print(f"  ({metrics['irregular']}/{metrics['measures']} measures do not add up; first two systems {metrics['spot_irregular']}/{metrics['spot_measures']})")


def cmd_probe(a):
    prof = triage.pdf_profile(a.pdf)
    pages = triage.page_spec(triage.music_pages(a.pdf))
    print(f"{prof['kind']} PDF, {prof['pages']} pages ({prof['vector_pages']} vector, {prof['scan_pages']} scanned)" +
          (f", {prof['min_dpi']} dpi" if prof["min_dpi"] else "") + f"; music font: {prof['font_profile'] or 'none'}; music pages: {pages}")
    if prof["kind"] == "scan" and prof["min_dpi"] and prof["min_dpi"] < triage.SKIP_SCAN_DPI:
        print(f"  warning: below {triage.SKIP_SCAN_DPI} dpi, Audiveris is unlikely to read this reliably")


def cmd_triage(a):
    w = work(a.name)
    if a.redo:                                   # recompute from the saved Audiveris output (after a threshold change)
        project = load_project(a.name) if (w / "project.json").exists() else {"piano_staves": 2}
        lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
        xml = next((w / "audiveris" / "mx").glob("*.xml"))
        log_text = (w / "audiveris" / "audiveris.log").read_text(encoding="utf-8", errors="replace")
        prof = triage.pdf_profile(w / "in.pdf")
        extras = sorted((w / "audiveris").glob("mx_*/*.xml"))
        metrics = triage.analyze(xml, lay, log_text, project["piano_staves"], extras)
        kind, reasons = triage.verdict(prof, metrics)
        (w / "triage.json").write_text(json.dumps({"verdict": kind, "reasons": reasons, "profile": prof, "metrics": metrics}, indent=1), encoding="utf-8")
        print_verdict(kind, reasons, metrics)
        return
    t = json.loads((w / "triage.json").read_text(encoding="utf-8"))
    print_verdict(t["verdict"], t["reasons"], t.get("metrics"))


def auto_spec(project, lay, xml_path):
    npiano = project["piano_staves"]
    skip = set(project["skip_stacks"])
    idx = [n for n in range(1, project["nmeas"] + 1) if n not in skip]

    def staff_fn(key):
        def fn(n):
            sysm = system_of(lay, idx[n - 1])
            piano, voc = part_roles(sysm, npiano)
            if key in ("RH", "LH"):
                return (piano - 1, 1 if key == "RH" else 2) if piano else (None, None)
            names = omr.default_staff_names(len(voc))
            return (voc[names.index(key)] - 1, None) if key in names else (None, None)
        return fn
    mapping = {s["key"]: staff_fn(s["key"]) for s in project["staves"]}
    project["nmeas_scored"] = len(idx)
    return spec.generate(xml_path, mapping, len(idx), idx, project["U"])


def report_structure(sp, project):
    bad = 0
    for (m, st), voices in sorted(sp.items()):
        for v, t in voices.items():
            try:
                tk = spec.parse_tokens(t)
            except ValueError:
                bad += 1
                continue
            if tk != "R":
                ts = [x for x in project["time"] if x[0] <= m]
                b, bt = (ts[-1][1] if ts else [4, 4])
                if spec.total(tk) != b * 4 * project["U"] // bt:
                    bad += 1
    print(f"{bad} voice-measures in spec_auto.txt do not add up to the meter yet (these are what overrides.txt must fix)")


def do_build(name):
    w = work(name)
    project = load_project(name)
    sp = spec.read_lines((w / "spec_auto.txt").read_text(encoding="utf-8"))
    touched = spec.apply_overrides(sp, "\n".join(l for l in (w / "overrides.txt").read_text(encoding="utf-8").splitlines() if not l.startswith("#")))
    staves = [s["key"] for s in project["staves"]]
    n = spec.sanitize_slurs(sp, project["nmeas"] - len(project["skip_stacks"]), staves)
    project["nmeas"] = project["nmeas"] - len(project["skip_stacks"])
    (w / "spec_final.txt").write_text(spec.write_lines(sp, staves, project["nmeas"]), encoding="utf-8")
    tree = builder.build(project, sp)
    tree.write(w / "out.musicxml", encoding="UTF-8", xml_declaration=True)
    print(f"built {project['nmeas']} measures; {len(touched)} override lines applied; {n} unmatched slur marks dropped")
    return project


def do_check(name, glyphs=True):
    w = work(name)
    project = load_project(name)
    nscored = project["nmeas"] - len(project["skip_stacks"])
    problems = checks.structure(w / "out.musicxml")
    print(f"structure: {len(problems)} problem(s)")
    for p in problems[:60]:
        print("  ", p)
    if glyphs and project.get("font"):
        prof = fonts.profile(project["font"])
        lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
        npiano = project["piano_staves"]
        for pg in lay:
            for s in pg["systems"]:
                s["roles"] = omr.staff_roles(s["staves"], npiano)
                s["stacks"] = [tuple(x) for x in s["stacks"]]
        keymap = project["key"]
        def key_at(stack):
            f = 0
            for start, val in keymap:
                if stack >= start:
                    f = val
            return f
        heads = checks.read_pdf_heads(w / "in.pdf", lay, prof, key_at)
        roles = {(p["id"], None): "voc" for p in project["parts"]}
        if npiano:
            roles[("PNO", "1")] = "rh"
            roles[("PNO", "2")] = "lh"
        xml = checks.xml_pitches(w / "out.musicxml", roles)
        gl = checks.compare(heads, xml, project["skip_stacks"], nscored)
        print(f"glyphs: {len(gl)} measure-role mismatch(es)")
        for p in gl[:80]:
            print("  ", p)
        problems += gl
    elif glyphs:
        print("glyphs: skipped (no music-font profile: scan or unknown font); verify by reading the crops")
    return problems


def cmd_render(a):
    w = work(a.name)
    project = load_project(a.name)
    out = render.to_mscz(w / "out.musicxml", w / (project["title"] + ".mscz"))
    pages = render.render_pages(out, w / "render")
    print(out, f"+ {len(pages)} page image(s) in {w}")


def cmd_crops(a):
    w = work(a.name)
    lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
    lay = [dict(pg, systems=[dict(s, stacks=[tuple(x) for x in s["stacks"]]) for s in pg["systems"]]) for pg in lay]
    img = render.measure_crops(w / "in.pdf", lay, w / ("crops_" + "_".join(map(str, a.measures)) + ".png"), a.measures)
    print(img or "none of those measures found")


def cmd_deliver(a):
    w = work(a.name)
    project = load_project(a.name)
    log = w / "changelog.md"
    if not log.exists():
        sys.exit("write " + str(log) + " first (what was fixed, left out and uncertain)")
    src = w / (project["title"] + ".mscz")
    dst = paths.MY_SCORES / (a.as_name + ".mscz")
    if dst.exists():
        sys.exit(f"{dst.name} already exists in My Scores; choose another --as name (nothing copied)")
    shutil.copy(src, dst)
    shutil.copy(log, paths.MY_SCORES / (a.as_name + " change log.md"))
    print("delivered", dst)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("name")
    p.add_argument("pdf")
    p.add_argument("--pages")
    p.add_argument("--piano", type=int, default=2, choices=(0, 1, 2), help="piano staves at the bottom of each system")
    p.add_argument("--font")
    sub.add_parser("probe").add_argument("pdf")
    for c in ("build", "check", "render"):
        sub.add_parser(c).add_argument("name")
    p = sub.add_parser("triage")
    p.add_argument("name")
    p.add_argument("--redo", action="store_true", help="recompute the verdict from the saved Audiveris output")
    p = sub.add_parser("crops")
    p.add_argument("name")
    p.add_argument("measures", type=int, nargs="+")
    p = sub.add_parser("deliver")
    p.add_argument("name")
    p.add_argument("--as", dest="as_name", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "init":
        cmd_init(a)
    elif a.cmd == "probe":
        cmd_probe(a)
    elif a.cmd == "triage":
        cmd_triage(a)
    elif a.cmd == "build":
        do_build(a.name)
        do_check(a.name, glyphs=False)
    elif a.cmd == "check":
        do_check(a.name)
    elif a.cmd == "render":
        cmd_render(a)
    elif a.cmd == "crops":
        cmd_crops(a)
    elif a.cmd == "deliver":
        cmd_deliver(a)


if __name__ == "__main__":
    main()

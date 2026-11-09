"""PDF score -> MuseScore, version 2: a work folder per score holding Audiveris's output, an editable text spec, an overrides
file and the checks, so every correction is a line of text that survives a rebuild.

Subcommands (NAME = work folder under pa.paths.PDF_TO_MUSESCORE):
  probe PDF       what kind of PDF (vector / scan, dpi, music font) and which pages hold music; no Audiveris
  init NAME PDF [--pages 2-6] [--piano 2] [--font Doremi|MScore|Maestro] [--prep auto|off] [--key G] [--time 4/4] [--pickup BEATS]
                  run Audiveris (pages auto-detected unless given), write project.json + spec_auto.txt + triage.json and print the
                  verdict: convert / risky / skip, with reasons. On scans, --prep auto (default) straightens the pages, crops the
                  title/footer and copies the first system's clef + key + time onto every system that lacks one (fakebook
                  pages print them once), when the pages look like that; the prepared pages become in.pdf and the original is kept as
                  in_original.pdf. If the header cannot be read it stops and asks: answer with --key / --time (pitches are then read by eye).
                  --key / --time / --pickup record facts you give and override what Audiveris read.
  prep PDF [--out FILE]   preview that step: per page, the staves found, which have a clef, and (with --out) write the prepared PDF
  triage NAME     re-print the verdict from triage.json
  build NAME      spec_auto.txt + overrides.txt -> spec_final.txt, out.musicxml; runs the structure checks
  check NAME      structure; pitches (vector: music-font glyphs; scans: heads Audiveris detected); rhythm (note onsets vs note-head
                  columns); tuplets (printed 3s vs triplet groups); writes review.html
  render NAME     out.musicxml -> <title>.mscz and page PNGs
  crops NAME M..  PDF crops for Audiveris measure numbers M (for reading a measure by eye)
  strips NAME [--per-image 3] [--ruler]   one strip per system from in.pdf, labelled with page / system / how many bars Audiveris found there,
                  stacked into NAME/strips/strips_NN.png (single-melody lead sheets; for reading a whole page by eye)
  (check also writes review.html: the PDF crop and spec text of every flagged measure, so only those need reading by eye)
  text NAME [--lyrics on|off] [--chords on|off]   the text stage (on by default): lyrics into the spec, chord symbols into marks; writes text_report.md
  structure NAME [--apply-all]   re-read pickups, repeats, endings (applied) and meter / key / clef changes (reported) from Audiveris's sheet data
  queue           every score: state (active / parked / skipped / done), minutes, build rounds, measures still open
  park NAME [--reason ..] / resume NAME [--minutes 30 --rounds 3]   set a score aside (work kept) / give it more budget
  batch PDF..  [--piano N]   init + build + check for each file with no eye-reading; prints what each one needs
  Budget (ADR 0008): 45 min since init, 6 build rounds, or overrides on over 25% of measures parks the score: build / render /
  deliver then refuse (--force overrides) and PARKED.md lists the open measures.
  deliver NAME --as "File name"   copy the .mscz and NAME/changelog.md into My Scores (never overwrites)
Edit project.json (meter/key/clef maps, repeats, marks, skip_stacks) and overrides.txt (spec lines that replace a voice;
`DELETE` removes one); rerun build. Lyrics, chord symbols and articulations are not handled here.

Usage: python3 "py scripts/pdf_to_musescore/p2m.py" init Chandelier chandelier.pdf --pages 2-9
Project: pdf -> MuseScore
Status: active
Needs: Audiveris, MuseScore 4, pdftoppm; pip: pdfplumber, Pillow, numpy, scipy
"""
import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import re  # noqa: E402
from lib.scorekit import budget, builder, checks, fonts, omr, prep, render, review, spec, structure, text, triage  # noqa: E402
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


def gate(name, force=False, count_round=False):
    """Stop (exit 2) when the score is parked or its budget is spent. The work folder is kept either way."""
    w = work(name)
    st = budget.ensure(w)
    if force:
        return st
    if st["state"] in ("parked", "skipped", "done") and st["state"] != "active":
        sys.exit(f"{name} is {st['state']}: {st['reason']} (see {w / 'PARKED.md'}). `resume {name}` to continue or pass --force for this step. Nothing was changed.")
    project = load_project(name)
    ov = budget.count_override_measures((w / "overrides.txt").read_text(encoding="utf-8")) if (w / "overrides.txt").exists() else 0
    over, reason = budget.evaluate(st, project["nmeas"] - len(project["skip_stacks"]), ov)
    if over:
        budget.park(w, st, reason)
        sys.exit(f"BUDGET SPENT, {name} parked: {reason}. Work kept; open items in {w / 'PARKED.md'}. Move on to the next file. Nothing was changed.")
    if count_round:
        st["rounds"] += 1
        budget.save(w, st)
    return st


def remember_flags(name, flags, source):
    w = work(name)
    st = budget.ensure(w)
    st["flagged"] = {str(n): m for n, m in flags.items()}
    st["flagged_from"] = source
    budget.save(w, st)


def cmd_queue(a):
    rows = []
    for d in sorted(paths.PDF_TO_MUSESCORE.iterdir()):
        st = budget.load(d)
        if st:
            rows.append((d.name, st["state"], f"{budget.minutes_used(st):.0f} min", st["rounds"], len(st.get("flagged", {})), st.get("reason", "")))
    print(f"{'score':28} {'state':8} {'time':>7} {'rounds':>6} {'open':>5}  reason")
    for r in rows:
        print(f"{r[0]:28} {r[1]:8} {r[2]:>7} {r[3]:>6} {r[4]:>5}  {r[5]}")


def cmd_park(a):
    w = work(a.name)
    budget.park(w, budget.ensure(w), a.reason or "parked by hand")
    print(f"{a.name} parked; see {w / 'PARKED.md'}")


def cmd_resume(a):
    w = work(a.name)
    st = budget.resume(w, budget.ensure(w), a.minutes, a.rounds)
    print(f"{a.name} active again: +{a.minutes} min, +{a.rounds} rounds (now {budget.DEFAULTS['minutes'] + st['extra_minutes']} min / {budget.DEFAULTS['rounds'] + st['extra_rounds']} rounds)")


def cmd_batch(a):
    """init + build + check for each PDF; nothing is read by eye here. Summarises what each file needs."""
    summary = []
    for pdf in a.pdfs:
        name = Path(pdf).stem.replace(" ", "_")
        ns = argparse.Namespace(name=name, pdf=pdf, pages=None, piano=a.piano, font=None)
        try:
            cmd_init(ns)
        except SystemExit as e:
            summary.append((name, "skipped" if "SKIP" in str(e) else "error", str(e)[:80]))
            w = work(name)
            if w.exists() and not budget.load(w):
                budget.start(w, state="skipped")
            continue
        w = work(name)
        tri = json.loads((w / "triage.json").read_text(encoding="utf-8"))
        if tri["verdict"] == "skip":
            budget.park(w, budget.load(w), "; ".join(tri["reasons"]), state="skipped")
            summary.append((name, "skipped", "; ".join(tri["reasons"])[:80]))
            continue
        do_build(name)
        flags = do_check(name)
        remember_flags(name, flags, "check")
        summary.append((name, tri["verdict"], f"{len(flags)} measure(s) to read"))
    print("\nBATCH SUMMARY")
    for n, v, note in summary:
        print(f"  {n:28} {v:8} {note}")


def run_structure(name, apply_all=False):
    """Structure layer: pickups, repeats, endings (applied) and meter / key / clef reads (reported) from Audiveris's sheet data."""
    w = work(name)
    project = load_project(name)
    lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
    prop = structure.propose(w / "audiveris" / "omr", lay, project)
    (w / "structure.json").write_text(json.dumps(prop, indent=1), encoding="utf-8")
    fields = ("pickups", "barlines", "time", "key", "clef_changes") if apply_all else structure.SAFE_FIELDS
    lines = structure.diff(project, prop, fields)
    structure.apply(project, prop, fields)
    (w / "project.json").write_text(json.dumps(project, indent=1), encoding="utf-8")
    print(f"structure: pickups {prop['pickups']}, {sum(1 for b in prop['barlines'].values() for x in b.values() if x.get('repeat'))} repeat sign(s), "
          f"{sum(1 for b in prop['barlines'].values() for x in b.values() if x.get('ending'))} ending mark(s) applied" + ("; meter/key/clef applied too" if apply_all else ""))
    for l in lines:
        print("  check:", l)
    return prop


def run_text(name, lyrics=None, chords=None):
    """Text stage: lyrics (into spec_auto.txt tokens) and chord symbols (into project marks), each with an on/off switch."""
    w = work(name)
    project = load_project(name)
    sw = project.setdefault("text", {"lyrics": True, "chords": True})
    if lyrics is not None:
        sw["lyrics"] = lyrics
    if chords is not None:
        sw["chords"] = chords
    lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
    for pg in lay:
        for s in pg["systems"]:
            s["stacks"] = [tuple(x) for x in s["stacks"]]
    xml_path = Path((w / "xml_path.txt").read_text(encoding="utf-8"))
    sp_text = auto_spec(project, lay, xml_path)
    (w / "spec_auto.txt").write_text(sp_text, encoding="utf-8")
    sp = spec.read_lines(sp_text)
    staves = [s["key"] for s in project["staves"]]
    nscored = project["nmeas"] - len(project["skip_stacks"])
    report = [f"# Text report: {project['title']}", f"switches: lyrics {'on' if sw['lyrics'] else 'off'}, chords {'on' if sw['chords'] else 'off'}", ""]
    if sw["lyrics"]:
        words = text.lyric_words(sp, staves, nscored)
        nsyl = sum(len(v) for v in words.values())
        report.append(f"## Lyrics: {nsyl} syllable(s) in {len({n for n, _ in words})} measure(s)")
        verses = {}
        for (n, k), ws in sorted(words.items()):
            verses.setdefault(k, []).extend(ws)
        for k, ws in sorted(verses.items()):
            line = text.verse_text(ws)
            bad = text.suspect_words(line)
            report += [f"verse {k}: {line}", f"  words not in the dictionary: {bad or 'none'}"]
        odd = text.odd_syllables(sp, staves, nscored)
        if odd:
            report.append("syllables with odd characters (OCR junk): " + ", ".join(f"m{n} {w!r}" for n, w in odd[:20]))
        report.append("Audiveris OCR reads lyrics from the page image; a label such as a character name in front of the first word can swallow it. Proofread against the PDF.")
    else:
        report.append("## Lyrics: off")
    if sw["chords"]:
        chords_found, bad = text.chords_from_sheet(w / "audiveris" / "omr", lay, project["U"])
        project["marks"] = text.chord_marks(chords_found, project)
        gaps = text.chord_gaps(project["marks"], nscored)
        report += ["", f"## Chords: {len(chords_found)} read" + (f", {len(bad)} unparsed {bad}" if bad else ""),
                   "runs of 3 or more measures with no chord (Audiveris probably dropped some): " + (", ".join(f"m{a}-m{b}" for a, b in gaps) or "none")]
    else:
        project["marks"] = [m for m in project.get("marks", []) if m.get("kind") != "chord"]
        report += ["", "## Chords: off"]
    (w / "project.json").write_text(json.dumps(project, indent=1), encoding="utf-8")
    (w / "text_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))


def run_prep(a, w, pdf):
    """Fakebook-style scans: straighten, crop and copy the clef/key/time onto systems that lack them (lib/scorekit/prep.py).
    Replaces w/in.pdf with the prepared pages and keeps the scan as in_original.pdf. Exits, with the work folder removed,
    to ask the person when the header cannot be read and no key/time was given. Returns True when pages were replaced."""
    report = prep.analyze(a.pdf)
    if not prep.needs_prep(report):
        return False
    res = prep.prepare(a.pdf, w / "in_prepped.pdf")
    if res["status"] == "need_user":
        if getattr(a, "key", None) or getattr(a, "time", None):
            print(f"PREP skipped ({res['why']}); using the key/time you gave, pitches will need to be read by eye")
            return False
        shutil.rmtree(w)
        sys.exit(f"ASK: {res['ask']}  ({res['why']})\nAnswer with --key (e.g. G) and --time (e.g. 4/4), and --pickup BEATS if the piece starts with a pickup; nothing was changed.")
    if res["status"] != "ok":
        return False
    shutil.copy(pdf, w / "in_original.pdf")
    shutil.move(str(w / "in_prepped.pdf"), str(pdf))
    for p in res["pages"]:
        print(f"PREP page {p['page']}: {p['staves']} staves, header copied onto system(s) {p['injected'] or 'none'}" + ("; cropped" if p["cropped"] else ""))
    return True


def shift_octaves(text, n):
    """Move every pitch in spec text up (n > 0) or down (n < 0) by n octaves."""
    out = []
    for line in text.splitlines():
        head, sep, body = line.partition(": ")
        if not sep:
            out.append(line)
            continue
        tokens = spec.parse_tokens(body)
        if tokens != "R":
            for tk in tokens:
                if tk.kind == "n":
                    tk.pitches = [(re.sub(r"(\d+)$", lambda m: str(int(m.group(1)) + n), name), tie, x) for name, tie, x in tk.pitches]
            body = spec.format_tokens(tokens)
        out.append(head + sep + body)
    return "\n".join(out) + "\n"


def apply_facts(a, w):
    """--key / --time / --pickup override what Audiveris read (stored in project.json)."""
    key, time, pickup = getattr(a, "key", None), getattr(a, "time", None), getattr(a, "pickup", None)
    if not (key or time or pickup):
        return
    project = json.loads((w / "project.json").read_text(encoding="utf-8"))
    if key:
        project["key"] = [[1, prep.key_to_fifths(key)]]
    if time:
        beats, beat = prep.parse_time(time)
        project["time"] = [[1, [beats, beat]]]
        project["cut_time"] = str(time).strip().lower() in ("cut", "alla breve", "c|")
    if pickup:
        project["pickups"] = [1]
        project["pickup_beats"] = float(pickup)
    (w / "project.json").write_text(json.dumps(project, indent=1), encoding="utf-8")
    print("Using what you gave:", {k: v for k, v in (("key", key), ("time", time), ("pickup beats", pickup)) if v})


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
    prepared = False
    if getattr(a, "prep", "auto") != "off" and prof["kind"] == "scan":
        prepared = run_prep(a, w, pdf)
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
    if re.search(r"<divisions>\s*0\s*</divisions>", Path(xml_path).read_text(encoding="utf-8", errors="replace")):
        # Audiveris writes divisions 0 and exports almost nothing when a system has no time signature to size its bars
        # against (seen on Tears in Heaven: only the CODA system, which carries none, came out).
        stacks = sum(len(s["stacks"]) for pg in lay for s in pg["systems"])
        why = (f"Audiveris saw {stacks} bars but exported almost none: a system without a time signature (often a coda) "
               "can make it drop the rest. Crop that system off into Cropped_PDFs and run init again.")
        (w / "triage.json").write_text(json.dumps({"verdict": "skip", "reasons": [why], "profile": prof}, indent=1), encoding="utf-8")
        sys.exit("SKIP: " + why)
    metrics = triage.analyze(xml_path, lay, log_text, a.piano, extra)
    kind, reasons = triage.verdict(prof, metrics)
    if prepared and kind == "skip":
        kind = "risky"
        reasons = reasons + ["hand-lettered fakebook scan, header copied onto every system: rhythm needs to be read by eye (not skipped)"]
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
    wanted = prep.parse_clef(a.clef) if getattr(a, "clef", None) else (0 if prepared else None)
    seen = prep.clef_octave(xml_path)
    if wanted is not None and seen is not None and wanted != seen:
        project["octave_shift"] = wanted - seen
        (w / "project.json").write_text(json.dumps(project, indent=1), encoding="utf-8")
        print(f"Clef: Audiveris read the G clef with octave change {seen:+d}; pitches moved {wanted - seen:+d} octave(s) to match the clef you gave"
              + ("" if getattr(a, "clef", None) else " (treble assumed)"))
    text = auto_spec(project, lay, xml_path)
    (w / "spec_auto.txt").write_text(text, encoding="utf-8")
    (w / "xml_path.txt").write_text(str(xml_path), encoding="utf-8")
    budget.start(w, state="skipped" if kind == "skip" else "active")
    run_structure(a.name)
    run_text(a.name)
    apply_facts(a, w)
    print(f"Audiveris: {nstacks} measures, {most_vocal} vocal staff/staves, font profile: {prof_name or 'none (scan or unknown font: no glyph check)'}")
    print("Wrote", w / "project.json", "and spec_auto.txt. Edit project.json (title, credits, meter/key, repeats), then: build")
    report_structure(spec.read_lines(text), project)


def print_verdict(kind, reasons, metrics=None):
    print({"convert": "VERDICT: convert", "risky": "VERDICT: risky (convertible, plan for the items below)", "skip": "VERDICT: skip"}[kind])
    for r in reasons:
        print("  -", r)
    if metrics:
        print(f"  ({metrics['irregular']}/{metrics['measures']} measures do not add up; first two systems {metrics['spot_irregular']}/{metrics['spot_measures']})")


def cmd_prep(a):
    report = prep.analyze(a.pdf)
    for p in report:
        print(f"page {p['page']}: skew {p['skew']} deg, {p['staves']} staves" + ("" if p["consistent"] else " (not a single-melody layout: left alone)")
              + (f", clef on staff/staves {[i + 1 for i, h in enumerate(p['headers']) if h]}" if p["staves"] else ""))
    print("fakebook pattern (some systems have a clef, some do not):", prep.needs_prep(report))
    if a.out:
        res = prep.prepare(a.pdf, a.out)
        print(res.get("ask") or f"status {res['status']}" + (f", wrote {a.out}" if res["status"] == "ok" else ""))


def cmd_strips(a):
    w = work(a.name)
    lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
    bars = [[len(s["stacks"]) for s in pg["systems"]] for pg in lay]
    paths = prep.strips(w / "in.pdf", w / "strips", bars, per_image=a.per_image, ruler=a.ruler)
    print("\n".join(str(p) for p in paths))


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
    text = spec.generate(xml_path, mapping, len(idx), idx, project["U"], lyrics=project.get("text", {}).get("lyrics", True))
    return shift_octaves(text, project["octave_shift"]) if project.get("octave_shift") else text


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
    lost = []
    touched = spec.apply_overrides(sp, "\n".join(l for l in (w / "overrides.txt").read_text(encoding="utf-8").splitlines() if not l.startswith("#")), lost)
    if lost:
        print(f"lyrics dropped where an override changed the note count (re-enter them in overrides.txt): {', '.join(f'm{m} {s} v{v}' for m, s, v in lost[:12])}")
    staves = [s["key"] for s in project["staves"]]
    n = spec.sanitize_slurs(sp, project["nmeas"] - len(project["skip_stacks"]), staves)
    project["nmeas"] = project["nmeas"] - len(project["skip_stacks"])
    (w / "spec_final.txt").write_text(spec.write_lines(sp, staves, project["nmeas"]), encoding="utf-8")
    tree = builder.build(project, sp)
    tree.write(w / "out.musicxml", encoding="UTF-8", xml_declaration=True)
    print(f"built {project['nmeas']} measures; {len(touched)} override lines applied; {n} unmatched slur marks dropped")
    return project


def _score_layout(w, project):
    lay = json.loads((w / "layout.json").read_text(encoding="utf-8"))
    for pg in lay:
        for s in pg["systems"]:
            s["roles"] = omr.staff_roles(s["staves"], project["piano_staves"])
            s["stacks"] = [tuple(x) for x in s["stacks"]]
    return lay


def _flag_from_messages(messages, flags, label):
    for msg in messages:
        m = re.match(r"(?:\S+ )?m(\d+)\b", msg) or re.search(r" m(\d+)\b", msg)
        if m:
            flags.setdefault(int(m.group(1)), []).append(f"{label}: {msg}")


def do_check(name, glyphs=True):
    """Structure, pitch (glyphs on vector PDFs, detected heads on scans), rhythm columns and tuplet numerals.
    Writes review.html with a PDF crop and the spec text for every flagged measure; returns the flag dict."""
    w = work(name)
    project = load_project(name)
    skip = project["skip_stacks"]
    nscored = project["nmeas"] - len(skip)
    idx = [n for n in range(1, project["nmeas"] + 1) if n not in skip]
    stack_of = lambda n: idx[n - 1]
    flags = {}
    problems = checks.structure(w / "out.musicxml")
    print(f"structure: {len(problems)} problem(s)")
    for p in problems[:40]:
        print("  ", p)
    _flag_from_messages(problems, flags, "structure")
    if not glyphs:
        return flags
    lay = _score_layout(w, project)
    sp = spec.read_lines((w / "spec_final.txt").read_text(encoding="utf-8"))
    staves = [s["key"] for s in project["staves"]]
    roles = {k: ("rh" if k == "RH" else "lh" if k == "LH" else "voc") for k in staves}
    npiano = project["piano_staves"]
    keymap = project["key"]
    def key_at(stack):
        f = 0
        for start, val in keymap:
            if stack >= start:
                f = val
        return f
    xml_roles = {(p["id"], None): "voc" for p in project["parts"]}
    if npiano:
        xml_roles[("PNO", "1")], xml_roles[("PNO", "2")] = "rh", "lh"
    xml = checks.xml_pitches(w / "out.musicxml", xml_roles)
    positions, numerals = {}, None
    if project.get("font"):
        prof = fonts.profile(project["font"])
        heads = checks.read_pdf_heads(w / "in.pdf", lay, prof, key_at, positions)
        gl = checks.compare(heads, xml, skip, nscored)
        print(f"glyph pitches: {len(gl)} measure-role mismatch(es)")
        for p in gl[:60]:
            print("  ", p)
        _flag_from_messages(gl, flags, "pitch (PDF glyphs)")
        tol = lambda it: 8.0
        numerals = review.tuplet_numerals(w / "in.pdf", lay)
    else:
        xml_file = Path((w / "xml_path.txt").read_text(encoding="utf-8"))
        positions = review.omr_head_positions(w / "audiveris" / "omr", json.loads((w / "layout.json").read_text(encoding="utf-8")), xml_file, npiano)
        gl = checks.compare(review.heads_as_pitches(positions), xml, skip, nscored, spelling=False)
        print(f"scan pitches (heads Audiveris detected, no accidentals; advisory): {len(gl)} measure-role difference(s)")
        for p in gl[:60]:
            print("  ", p)
        _flag_from_messages(gl, flags, "pitch (detected heads)")
        tol = lambda it: 0.7 * it[4]
    sw = project.get("text", {"lyrics": True, "chords": True})
    textflags = {}
    if project.get("font") and (sw.get("lyrics") or sw.get("chords")):
        ptext = text.pdf_text(w / "in.pdf", lay, project["piano_staves"])
        textflags = text.compare_text(ptext, project.get("marks", []), sp, staves, stack_of, nscored, sw.get("lyrics"), sw.get("chords"))
        print(f"text layer (chords per measure, lyric letters per bar): {len(textflags)} measure(s) differ")
    rf = review.rhythm_flags(sp, staves, roles, stack_of, nscored, positions, tol)
    print(f"rhythm (onsets vs note-head columns): {len(rf)} measure(s)")
    for n in sorted(rf)[:40]:
        print("  m%d: %s" % (n, "; ".join(rf[n])))
    flags = review.merge(flags, rf, textflags)
    if numerals is not None:
        tf = review.tuplet_flags(sp, staves, stack_of, nscored, numerals)
        print(f"tuplets: {len(tf)} measure(s) where the printed '3' count differs")
        flags = review.merge(flags, tf)
    write_review_pack(name, project, lay, sp, staves, stack_of, flags)
    return flags


def write_review_pack(name, project, lay, sp, staves, stack_of, flags, limit=80):
    w = work(name)
    crops = w / "review_crops"
    crops.mkdir(exist_ok=True)
    lay_t = [dict(pg, systems=[dict(s, stacks=[tuple(x) for x in s["stacks"]]) for s in pg["systems"]]) for pg in lay]
    made = {}
    for n in sorted(flags)[:limit]:
        img = render.measure_crops(w / "in.pdf", lay_t, crops / f"m{n}.png", [stack_of(n)], dpi=140)
        if img:
            made[n] = Path("review_crops") / f"m{n}.png"
    lines = lambda n: [f"m{n} {s} v{v}: {t}" for s in staves for v, t in sorted(sp.get((n, s), {}).items())]
    out = review.write_review(w / "review.html", project["title"], flags, lines, lambda n: made.get(n))
    print(f"review pack: {len(flags)} measure(s) flagged -> {out}")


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
    p.add_argument("--prep", choices=("auto", "off"), default="auto", help="scans: straighten/crop/copy the header onto every system")
    p.add_argument("--key", help="key signature you read off the page: G, Bb, 'E minor', or sharps (+) / flats (-)")
    p.add_argument("--time", help="time signature: 4/4, 6/8, C (common time) or cut")
    p.add_argument("--pickup", type=float, help="length of the opening pickup measure in beats")
    p.add_argument("--clef", help="G clef as printed: treble (default), tenor / treble8vb, treble8va; fixes the octave Audiveris read")
    sub.add_parser("probe").add_argument("pdf")
    p = sub.add_parser("prep")
    p.add_argument("pdf")
    p.add_argument("--out", help="write the prepared pages to this PDF")
    for c in ("build", "check", "render"):
        q = sub.add_parser(c)
        q.add_argument("name")
        if c != "check":
            q.add_argument("--force", action="store_true", help="run this step even if the score is parked or over budget")
    sub.add_parser("queue")
    q = sub.add_parser("text")
    q.add_argument("name")
    q.add_argument("--lyrics", choices=("on", "off"))
    q.add_argument("--chords", choices=("on", "off"))
    q = sub.add_parser("structure")
    q.add_argument("name")
    q.add_argument("--apply-all", action="store_true", help="also write the meter, key and clef reads into project.json")
    q = sub.add_parser("park")
    q.add_argument("name")
    q.add_argument("--reason")
    q = sub.add_parser("resume")
    q.add_argument("name")
    q.add_argument("--minutes", type=int, default=30)
    q.add_argument("--rounds", type=int, default=3)
    q = sub.add_parser("batch")
    q.add_argument("pdfs", nargs="+")
    q.add_argument("--piano", type=int, default=2, choices=(0, 1, 2))
    p = sub.add_parser("triage")
    p.add_argument("name")
    p.add_argument("--redo", action="store_true", help="recompute the verdict from the saved Audiveris output")
    p = sub.add_parser("crops")
    p.add_argument("name")
    p.add_argument("measures", type=int, nargs="+")
    p = sub.add_parser("strips")
    p.add_argument("name")
    p.add_argument("--per-image", type=int, default=3)
    p.add_argument("--ruler", action="store_true", help="draw note-position lines and names (treble staff) so pitches can be read off")
    p = sub.add_parser("deliver")
    p.add_argument("name")
    p.add_argument("--as", dest="as_name", required=True)
    p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "init":
        cmd_init(a)
    elif a.cmd == "probe":
        cmd_probe(a)
    elif a.cmd == "prep":
        cmd_prep(a)
    elif a.cmd == "strips":
        cmd_strips(a)
    elif a.cmd == "triage":
        cmd_triage(a)
    elif a.cmd == "build":
        gate(a.name, a.force, count_round=True)
        do_build(a.name)
        remember_flags(a.name, do_check(a.name, glyphs=False), "build")
    elif a.cmd == "check":
        remember_flags(a.name, do_check(a.name), "check")
    elif a.cmd == "render":
        gate(a.name, a.force)
        cmd_render(a)
    elif a.cmd == "text":
        run_text(a.name, None if a.lyrics is None else a.lyrics == "on", None if a.chords is None else a.chords == "on")
    elif a.cmd == "structure":
        run_structure(a.name, a.apply_all)
    elif a.cmd == "queue":
        cmd_queue(a)
    elif a.cmd == "park":
        cmd_park(a)
    elif a.cmd == "resume":
        cmd_resume(a)
    elif a.cmd == "batch":
        cmd_batch(a)
    elif a.cmd == "crops":
        cmd_crops(a)
    elif a.cmd == "deliver":
        gate(a.name, a.force)
        cmd_deliver(a)
        w = work(a.name)
        st = budget.ensure(w)
        st["state"] = "done"
        budget.save(w, st)


if __name__ == "__main__":
    main()

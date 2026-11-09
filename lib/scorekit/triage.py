"""Convert-or-skip triage for a score PDF, from cheap facts about the PDF (vector or scan, resolution, which pages hold music)
and from Audiveris's first pass (how many measures do not add up, missed meter changes, suspect clefs, phantom measures,
fragmented parts, fatal errors).

`pdf_profile()` / `music_pages()` need only the PDF; `analyze()` needs Audiveris's MusicXML and layout; `verdict()` turns the
metrics into 'convert', 'risky' or 'skip' with the reasons. Thresholds are constants below, calibrated on the 15 scores
converted or skipped by hand (see ADR 0006).

Project: pdf -> MuseScore
Status: active
Needs: stdlib only (pdfplumber for pdf_profile/music_pages; Pillow for scans)
"""
import collections
import statistics
import xml.etree.ElementTree as ET

from . import checks, fonts

# --- thresholds (fractions of measures)
SPOT_BAIL = 0.25            # spot-check rule: more than 1 in 4 of the first two systems mis-counted
SPOT_AND_IRREGULAR = 0.30   # ...and the whole score is at least this irregular (Chandelier: 38% spot, 24% overall, was convertible)
SKIP_IRREGULAR = 0.35       # whole score: more than this fraction of measures with a voice that does not add up
RISKY_IRREGULAR = 0.15
SKIP_SCAN_DPI = 150         # scans below this resolution: recognition output is not trustworthy
METER_RUN_SKIP = 0.10       # measures sitting in runs where every bar has the same unexpected length
PHANTOM_RISKY = 3


# ---------------------------------------------------------------- PDF only
def pdf_profile(pdf_path):
    """Facts about the PDF itself: pages, whether staves are drawn as vector lines, scan resolution, music font."""
    import pdfplumber
    out = {"pages": 0, "vector_pages": 0, "scan_pages": 0, "min_dpi": None, "font_profile": None}
    with pdfplumber.open(pdf_path) as pdf:
        out["pages"] = len(pdf.pages)
        dpis = []
        for pg in pdf.pages:
            if checks.staves_of_page(pg):
                out["vector_pages"] += 1
            elif pg.images:
                out["scan_pages"] += 1
                big = max(pg.images, key=lambda i: i["width"] * i["height"])
                px = big.get("srcsize", (0, 0))[0]
                if px:
                    dpis.append(px / (pg.width / 72))
        if dpis:
            out["min_dpi"] = round(min(dpis))
    out["font_profile"] = fonts.detect(pdf_path) if out["vector_pages"] else None
    out["music_font"] = out["font_profile"]
    out["heads_found"] = 0
    if out["font_profile"]:
        prof = fonts.PROFILES[out["font_profile"]]
        with pdfplumber.open(pdf_path) as pdf:
            for pg in pdf.pages[:4]:
                out["heads_found"] += sum(1 for c in pg.chars if prof["font"] in c["fontname"] and c["text"] in prof["heads"])
        if out["heads_found"] < 10:
            out["font_profile"] = None            # font present but encoded differently: the glyph check cannot be used
    out["kind"] = "vector" if out["vector_pages"] >= out["scan_pages"] else "scan"
    return out


def music_pages(pdf_path):
    """1-based pages worth sending to Audiveris: vector pages with staff lines, or every scanned page (Audiveris itself decides
    which scanned pages have staves; `omr.run_audiveris` retries without the pages it rejects)."""
    import pdfplumber
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, pg in enumerate(pdf.pages, 1):
            covered = max((im["width"] * im["height"] for im in pg.images), default=0) / (pg.width * pg.height)
            if checks.staves_of_page(pg) or covered > 0.5:      # a full-page image is a scan (footer text may sit on top)
                pages.append(i)
    return pages


def page_spec(pages):
    """[2,3,4,6] -> '2-4,6' (Audiveris's -sheets syntax; a page without staves would abort the whole run)."""
    out, start, prev = [], None, None
    for p in pages + [None]:
        if start is None:
            start = prev = p
        elif p is not None and p == prev + 1:
            prev = p
        else:
            out.append(str(start) if start == prev else f"{start}-{prev}")
            start = prev = p
    return ",".join(out)


# ---------------------------------------------------------------- Audiveris output
def _bar_totals(xml_path):
    """[(part id, measure index, {voice: quarters}, has_pitch)] in quarters (float)."""
    root = ET.parse(xml_path).getroot()
    out = []
    for part in root.findall("part"):
        div = 1
        for k, m in enumerate(part.findall("measure"), 1):
            a = m.find("attributes")
            if a is not None and a.findtext("divisions"):
                div = int(a.findtext("divisions")) or 1      # Audiveris writes 0 when it found no time signature
            cur, per, pitched = 0, {}, False
            for e in m:
                if e.tag == "backup":
                    cur -= int(e.findtext("duration"))
                elif e.tag == "forward":
                    cur += int(e.findtext("duration"))
                elif e.tag == "note":
                    key = (e.findtext("staff"), e.findtext("voice"))
                    if e.find("chord") is None:
                        per[key] = per.get(key, 0) + int(e.findtext("duration") or 0) / div
                    if e.find("pitch") is not None:
                        pitched = True
            out.append((part.get("id"), k, per, pitched))
    return out


def _meter_by_measure(xml_path):
    root = ET.parse(xml_path).getroot()
    cur, table = 4.0, {}
    first = root.findall("part")[0]
    for k, m in enumerate(first.findall("measure"), 1):
        t = m.find("attributes/time")
        if t is not None:
            cur = int(t.findtext("beats")) * 4 / int(t.findtext("beat-type"))
        table[k] = cur
    return table


def _median_pitch(xml_path):
    """{(part id, staff): (median diatonic index, clef sign)} over pitched notes."""
    root = ET.parse(xml_path).getroot()
    res = {}
    for part in root.findall("part"):
        vals = collections.defaultdict(list)
        clef = {}
        for m in part.findall("measure"):
            for c in m.findall("attributes/clef"):
                clef[c.get("number", "1")] = c.findtext("sign")
            for n in m.findall("note"):
                pt = n.find("pitch")
                if pt is not None:
                    st = n.findtext("staff") or "1"
                    vals[st].append((checks.diatonic(pt.findtext("step"), int(pt.findtext("octave"))), clef.get(st, "G")))
        for st, v in vals.items():
            res[(part.get("id"), st)] = (statistics.median(x for x, _ in v), collections.Counter(c for _, c in v).most_common(1)[0][0], len(v))
    return res


def analyze(xml_path, layout, log_text="", npiano=2, extra_xml=()):
    """Metrics from Audiveris's first pass. `layout` is omr.layout()'s list."""
    totals = _bar_totals(xml_path)
    meter = _meter_by_measure(xml_path)
    by_meas = collections.defaultdict(list)
    for pid, k, per, pitched in totals:
        by_meas[k].append((per, pitched))
    n = len(by_meas)
    bad, unexpected = set(), {}
    for k, items in by_meas.items():
        exp = meter.get(k, 4.0)
        for per, pitched in items:
            for v in per.values():
                if abs(v - exp) > 0.01 and v > 0:
                    bad.add(k)
                    unexpected.setdefault(k, set()).add(round(v, 3))
    # meter changes Audiveris missed: runs of >= 4 consecutive bad measures that all have one single unexpected length
    runs, run = [], []
    for k in range(1, n + 1):
        if k in unexpected and len(unexpected[k]) == 1:
            if run and unexpected[run[-1]] == unexpected[k] and run[-1] == k - 1:
                run.append(k)
            else:
                run = [k]
            if len(run) == 4:
                runs.append(run)
            elif len(run) > 4:
                runs[-1] = run
        else:
            run = []
    in_runs = sum(len(r) for r in runs)
    # spot check: first two systems
    first = []
    for pg in layout:
        for s in pg["systems"]:
            first.append(range(s["first_stack"], s["first_stack"] + len(s["stacks"])))
    spot = [k for r in first[:2] for k in r if k <= n]
    spot_bad = sum(1 for k in spot if k in bad)
    # phantom measures: no pitched notes anywhere and much narrower than typical
    widths = [r - l for pg in layout for s in pg["systems"] for (l, r) in s["stacks"]]
    med_w = statistics.median(widths) if widths else 0
    phantoms = []
    stack_no = 0
    for pg in layout:
        for s in pg["systems"]:
            for j, (l, r) in enumerate(s["stacks"]):
                stack_no += 1
                k = stack_no
                if k in by_meas and not any(p for _, p in by_meas[k]) and (r - l) < 0.4 * med_w:
                    phantoms.append(k)
    # clef sanity: treble-clef staff whose median pitch is low (< C3) or bass-clef staff whose median is high (> E4)
    clef_suspects = []
    for (pid, st), (med, clef, cnt) in _median_pitch(xml_path).items():
        if cnt >= 8 and ((clef == "G" and med < checks.diatonic("C", 3)) or (clef == "F" and med > checks.diatonic("E", 4))):
            clef_suspects.append(f"{pid}/staff {st}: median {checks.name(int(med))} under a {clef} clef")
    max_staves = max((len(s["part_ids"]) for pg in layout for s in pg["systems"]), default=0)
    xml_parts = len(ET.parse(xml_path).getroot().findall("part"))
    extra = sum(len(ET.parse(x).getroot().find("part").findall("measure")) for x in extra_xml)
    stack_count = sum(len(s["stacks"]) for pg in layout for s in pg["systems"])
    # chord-name NullPointers are harmless; "Error visiting Measure" means a measure's content was lost in the export
    fatal = [l.strip() for l in log_text.splitlines() if "Error in reaching step" in l][:3]
    lost = [l.strip() for l in log_text.splitlines() if "Error visiting Measure" in l]
    return {"measures": n, "irregular": len(bad), "irregular_frac": round(len(bad) / n, 3) if n else 1.0,
            "spot_measures": len(spot), "spot_irregular": spot_bad, "spot_frac": round(spot_bad / len(spot), 3) if spot else 0.0,
            "meter_runs": [[r[0], r[-1], sorted(unexpected[r[0]])[0]] for r in runs], "meter_run_frac": round(in_runs / n, 3) if n else 0,
            "phantoms": phantoms, "clef_suspects": clef_suspects, "xml_parts": xml_parts, "max_parts_in_a_system": max_staves,
            "stacks": stack_count, "xml_measures": n, "movements": 1 + len(extra_xml), "extra_measures": extra, "fatal": fatal, "lost_measures": len(lost)}


def verdict(profile, metrics):
    """('convert' | 'risky' | 'skip', [reasons]). Skip reasons are blockers; risky reasons are things to plan for."""
    skip, risky = [], []
    if profile and profile.get("kind") == "scan" and profile.get("min_dpi") and profile["min_dpi"] < SKIP_SCAN_DPI:
        skip.append(f"scan at {profile['min_dpi']} dpi (below {SKIP_SCAN_DPI})")
    if metrics["fatal"]:
        skip.append("Audiveris reported fatal errors: " + "; ".join(metrics["fatal"]))
    if metrics["spot_frac"] > SPOT_BAIL and metrics["irregular_frac"] > SPOT_AND_IRREGULAR:
        skip.append(f"spot check: {metrics['spot_irregular']} of {metrics['spot_measures']} measures in the first two systems do not add up, "
                    f"and {metrics['irregular_frac']:.0%} overall")
    if metrics["irregular_frac"] > SKIP_IRREGULAR:
        skip.append(f"{metrics['irregular']} of {metrics['measures']} measures ({metrics['irregular_frac']:.0%}) do not add up")
    if metrics["meter_run_frac"] > METER_RUN_SKIP:
        skip.append(f"{metrics['meter_run_frac']:.0%} of measures sit in runs with the same unexpected length: meter changes were missed")
    if skip:
        return "skip", skip
    if metrics["irregular_frac"] > RISKY_IRREGULAR:
        risky.append(f"{metrics['irregular_frac']:.0%} of measures do not add up")
    if metrics["clef_suspects"]:
        risky.append("clef looks misread: " + "; ".join(metrics["clef_suspects"][:3]))
    if len(metrics["phantoms"]) >= PHANTOM_RISKY:
        risky.append(f"{len(metrics['phantoms'])} probable phantom measures (stacks {metrics['phantoms'][:6]})")
    elif metrics["phantoms"]:
        risky.append(f"probable phantom measure(s): stacks {metrics['phantoms']}")
    if metrics.get("lost_measures"):
        risky.append(f"Audiveris lost the content of {metrics['lost_measures']} measure(s) while exporting")
    if profile and profile.get("music_font") and not profile.get("heads_found"):
        risky.append(f"music font {profile['music_font']} present but its note heads were not recognised: no glyph check")
    if metrics.get("movements", 1) > 1:
        risky.append(f"Audiveris exported {metrics['movements']} movements (a coda or D.S. section split off, {metrics['extra_measures']} measures in the extra part(s)); "
                     "the spec covers only the first")
    elif metrics["stacks"] != metrics["xml_measures"]:
        risky.append(f"Audiveris layout has {metrics['stacks']} measures but the MusicXML has {metrics['xml_measures']}")
    if metrics["xml_parts"] > metrics["max_parts_in_a_system"] + 1:
        risky.append(f"parts fragmented: {metrics['xml_parts']} parts in the file, at most {metrics['max_parts_in_a_system']} per system")
    if metrics["meter_runs"]:
        risky.append("meter changes missed in measures " + ", ".join(f"{a}-{b}" for a, b, _ in metrics["meter_runs"][:4]))
    if profile and profile.get("kind") == "scan":
        risky.append("scan: no music-font glyph check available, pitches must be verified by eye")
    return ("risky" if risky else "convert"), risky

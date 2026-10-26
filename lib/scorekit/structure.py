"""Structure layer: pickup bars, repeats, endings and meter / key / clef changes read from Audiveris's own sheet data (.omr).

Audiveris decides these in its .omr (stack `special` / `repeat` attributes, ENDING, time, key and clef inters) but its MusicXML export
drops or misplaces several of them, so the layout is rebuilt here. Everything is in Audiveris stack numbers (1-based, across pages);
`to_project` converts to score measure numbers (after `skip_stacks`) and the project.json fields.

features(omr_dir, layout) -> {stack: {'pickup', 'repeat': LEFT|RIGHT|BOTH, 'ending': (num, 'start'|'stop'|'discontinue'|'both'...)}, events: [...]}
"""
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

HEAD_TAGS = ("head", "rest")
CLEF_SIGN = {"G_CLEF": "G", "G_CLEF_8VA": "G", "G_CLEF_8VB": "G8", "F_CLEF": "F", "F_CLEF_SMALL": "F"}
SAFE_FIELDS = ("pickups", "barlines")           # applied automatically by init; meter, key and clef reads are only reported
MIN_ENDING_LEG = 30          # px: an ending bracket has a vertical leg; thin horizontal lines alone are not endings


def _b(el):
    b = el.find("bounds")
    return float(b.get("x")), float(b.get("y")), float(b.get("w")), float(b.get("h"))


def _stack_of(stacks, x):
    for j, (l, r) in enumerate(stacks):
        if l <= x < r:
            return j
    return min(range(len(stacks)), key=lambda j: min(abs(x - stacks[j][0]), abs(x - stacks[j][1])))


def features(omr_dir, layout):
    """Per global stack: pickup / repeat / ending; plus meter, key and clef events in time order.

    Returns (per_stack {stack: dict}, events [{'kind': time|key|clef, 'stack', 'value', 'staff_in_system', 'system', 'header': bool}], notes [str])."""
    per, events, notes = {}, [], []
    ending_no = 0
    for pg in layout:
        root = ET.parse(Path(omr_dir) / f"sheet#{pg['page']}" / f"sheet#{pg['page']}.xml").getroot()
        for si, sysm in enumerate(root.iter("system")):
            info = pg["systems"][si]
            stacks = [tuple(x) for x in info["stacks"]]
            first = info["first_stack"]
            for j, st in enumerate(sysm.findall("stack")):
                d = per.setdefault(first + j, {})
                if st.get("special") == "PICKUP":
                    d["pickup"] = True
                if st.get("special") == "CAUTIONARY":
                    d["cautionary"] = True
                if st.get("repeat"):
                    d["repeat"] = st.get("repeat")
            inters = sysm.find("sig/inters")
            if inters is None:
                continue
            staff_ids = [int(s.get("id")) for s in sysm.iter("staff")]
            note_x = {}
            for c in inters:
                if c.tag in HEAD_TAGS:
                    x, _, w, _ = _b(c)
                    j = _stack_of(stacks, x)
                    lo, hi = note_x.get(j, (1e9, -1e9))
                    note_x[j] = (min(lo, x), max(hi, x + w))
            endings = []
            for c in inters:
                if c.tag == "ending" and (c.find("left-leg") is not None or c.find("right-leg") is not None):
                    x, _, w, h = _b(c)
                    if h >= MIN_ENDING_LEG:
                        endings.append((x, x + w, c.find("left-leg") is not None, c.find("right-leg") is not None))
            for x0, x1, left, right in sorted(endings):
                hit = [j for j, (l, r) in enumerate(stacks) if min(r, x1) - max(l, x0) > 0.4 * (r - l)]
                if not hit:
                    continue
                ending_no += 1
                per.setdefault(first + hit[0], {}).setdefault("ending_start", ending_no)
                per.setdefault(first + hit[-1], {})["ending_stop"] = (ending_no, "stop" if right else "discontinue")
                if not right:
                    ending_no = 0          # an open bracket closes the group; the next bracket is a new group's first ending
            for c in inters:
                kind = {"time-pair": "time", "time-whole": "time", "key": "key", "clef": "clef"}.get(c.tag)
                if not kind:
                    continue
                x, _, w, _ = _b(c)
                j = _stack_of(stacks, x)
                lo, hi = note_x.get(j, (1e9, -1e9))
                header = j == 0 and x < lo
                stack = first + j
                if not header and x > hi and hi > 0:       # shown at the end of a bar: it applies from the next one
                    stack += 1
                if kind == "time":
                    value = tuple(int(v) for v in c.get("time-rational").split("/"))
                elif kind == "key":
                    if c.get("fifths") is None:
                        if c.get("shape") != "KEY_CANCEL":
                            continue
                        value = 0                    # naturals cancelling the previous key
                    else:
                        value = int(c.get("fifths"))
                else:
                    value = CLEF_SIGN.get(c.get("shape"))
                    if value is None:
                        notes.append(f"stack {stack}: clef shape {c.get('shape')} not handled")
                        continue
                events.append({"kind": kind, "stack": stack, "value": value, "system": first, "header": header,
                               "staff_id": int(c.get("staff")), "staff_ids": staff_ids})
    return per, events, notes


def to_project(per, events, project, system_roles=None):
    """Proposed project fields: {pickups, barlines, time, key, clef_changes, notes}. Stack numbers become score measure numbers via skip_stacks."""
    skip = sorted(project.get("skip_stacks", []))
    score = lambda s: s - sum(1 for k in skip if k < s)
    out = {"pickups": [], "barlines": {}, "time": [], "key": [], "clef_changes": {}, "notes": []}
    for s in sorted(per):
        if s in skip:
            continue
        d, n = per[s], score(s)
        if d.get("pickup"):
            out["pickups"].append(n)
        bl = out["barlines"].setdefault(str(n), {})
        rep = d.get("repeat")
        if rep in ("LEFT", "BOTH"):
            bl.setdefault("left", {}).update(style="heavy-light", repeat="forward")
        if rep in ("RIGHT", "BOTH"):
            bl.setdefault("right", {}).update(style="light-heavy", repeat="backward")
        if "ending_start" in d:
            bl.setdefault("left", {})["ending"] = [d["ending_start"], "start"]
        if "ending_stop" in d:
            num, typ = d["ending_stop"]
            bl.setdefault("right", {})["ending"] = [num, typ]
        if not bl:
            del out["barlines"][str(n)]
    for kind in ("time", "key"):
        at = {}
        for e in events:
            if e["kind"] == kind:
                at.setdefault(e["stack"], set()).add(e["value"] if kind == "key" else tuple(e["value"]))
        for st, vals in sorted(at.items()):
            if len(vals) > 1:
                out["notes"].append(f"conflicting {kind} signatures at stack {st}: {sorted(vals)}; check by eye")
    for s in sorted(per):
        d = per[s]
        if d.get("ending_stop", (0, ""))[0] == 1 and "ending_start" not in per.get(s + 1, {}):
            out["notes"].append(f"first ending ends at stack {s} but no second ending was detected after it; check the page (Audiveris often misses the second bracket)")
        if d.get("ending_stop", (0, ""))[1] == "discontinue" and d["ending_stop"][0] == 1:
            out["notes"].append(f"ending 1 at stack {s} was read as an open bracket (no closing leg); check the endings by eye")
        if "ending_start" in d and d["ending_start"] > 1 and "ending_stop" not in per.get(s - 1, {}) and s - 1 not in per:
            out["notes"].append(f"ending {d['ending_start']} at stack {s} has no ending before it")
    cur_t = cur_k = None
    for e in sorted((e for e in events if e["kind"] in ("time", "key")), key=lambda e: (e["stack"], not e["header"])):
        if e["stack"] in skip:
            continue
        n = max(1, score(e["stack"]))
        if e["kind"] == "time" and e["value"] != cur_t:
            out["time"].append([n, list(e["value"])])
            cur_t = e["value"]
        if e["kind"] == "key" and e["value"] != cur_k:
            out["key"].append([n, e["value"]])
            cur_k = e["value"]
    staves = project.get("staves", [])
    if system_roles:
        in_force = {s["key"]: s["clef"] for s in staves}
        unmatched = 0
        for e in sorted((e for e in events if e["kind"] == "clef"), key=lambda e: e["stack"]):
            key = system_roles(e["system"], e["staff_ids"], e["staff_id"])
            if key is None:
                unmatched += 1
                continue
            if in_force.get(key) != e["value"]:
                if in_force.get(key) is not None and e["value"] in ("G", "F"):
                    out["clef_changes"].setdefault(key, []).append([score(e["stack"]), e["value"]])
                in_force[key] = e["value"]
    if system_roles and unmatched:
        out["notes"].append(f"{unmatched} clef read(s) could not be matched to a project staff (staff layout differs between systems); check clefs by eye")
    for key, ch in list(out["clef_changes"].items()):
        if len(ch) >= 4:
            out["notes"].append(f"clef on {key} changes {len(ch)} times: Audiveris probably confuses clefs there, not applied; check by eye")
            out["clef_unreliable"] = out.get("clef_unreliable", []) + [key]
    return out


def diff(project, proposal, applied=SAFE_FIELDS):
    """Lines saying where the project differs from the proposal (for printing before applying)."""
    def collapse(pairs):
        out, last = [], None
        for n, v in sorted((tuple(p) for p in pairs), key=lambda p: p[0]):
            if v != last and (v != 0 or out):
                out.append([n, v if not isinstance(v, tuple) else list(v)])
            last = v
        return out
    lines = []
    for k in ("time", "key"):
        cur, new = collapse([(n, tuple(v) if isinstance(v, list) else v) for n, v in project.get(k, [])]), collapse([(n, tuple(v) if isinstance(v, list) else v) for n, v in proposal[k]])
        if new and cur != new and [c[1] for c in cur[:1]] != [c[1] for c in new[:1]] or len(cur) != len(new):
            if new:
                lines.append(f"{k}: project has {cur}; the sheet shows {new}")
    for k in ("pickups", "barlines"):
        if k not in applied and proposal[k] and project.get(k) != proposal[k]:
            lines.append(f"{k}: project has {project.get(k)!r}; the sheet shows {proposal[k]!r}")
    if proposal["clef_changes"]:
        lines.append(f"clef changes the sheet shows (not applied): {proposal['clef_changes']}")
    lines += proposal["notes"]
    return lines


def apply(project, proposal, fields=SAFE_FIELDS):
    """Write the proposal into the project dict. Existing hand-set barlines for a measure are kept; time/key replace the project's maps."""
    for k in fields:
        new = proposal[k]
        if not new:
            continue
        if k == "barlines":
            for n, bl in new.items():
                project.setdefault("barlines", {}).setdefault(n, bl)
        elif k in ("time", "key"):
            project[k] = new
        elif k == "clef_changes":
            for staff, ch in new.items():
                if staff not in proposal.get("clef_unreliable", []):
                    project.setdefault("clef_changes", {}).setdefault(staff, ch)
        else:
            project[k] = sorted(set(project.get(k, [])) | set(new))
    return project


def staff_resolver(project):
    """(system, staff_ids, staff_id) -> project staff key. Vocal staves are bottom-aligned (VOICE, then V2 above); the last staves are the piano."""
    keys = [s["key"] for s in project["staves"]]
    piano = [k for k in keys if k in ("RH", "LH")]
    voc = [k for k in keys if k not in ("RH", "LH")]

    def resolve(system, staff_ids, staff_id):
        if staff_id not in staff_ids:
            return None
        i = staff_ids.index(staff_id)
        nvoc = len(staff_ids) - len(piano)
        if nvoc < 0 or nvoc > len(voc):
            return None
        if i < nvoc:
            return voc[len(voc) - nvoc:][i]
        return piano[i - nvoc] if i - nvoc < len(piano) else None
    return resolve


def propose(omr_dir, layout, project):
    per, events, notes = features(omr_dir, layout)
    out = to_project(per, events, project, staff_resolver(project))
    out["notes"] = notes + out["notes"]
    return out

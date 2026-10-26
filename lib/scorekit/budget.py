"""Per-score work budget for the pdf -> MuseScore pipeline: when a file takes too long it is parked (work kept) and the batch moves on.

status.json in the score's work folder:
  {state: active|parked|skipped|done, started: epoch seconds, rounds: build count, extra_minutes, extra_rounds,
   reason, flagged: {measure: [messages]}, flagged_from: 'check'|'build', parked_at}
Limits (ADR 0008): DEFAULTS. `evaluate` is pure; the CLI calls it at the start of each build/render/deliver.
"""
import json
import time
from pathlib import Path

DEFAULTS = {"minutes": 45, "rounds": 6, "override_frac": 0.25}


def load(w):
    f = Path(w) / "status.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def save(w, st):
    (Path(w) / "status.json").write_text(json.dumps(st, indent=1), encoding="utf-8")


def start(w, now=None, state="active"):
    st = {"state": state, "started": now if now is not None else time.time(), "rounds": 0, "extra_minutes": 0, "extra_rounds": 0,
          "reason": "", "flagged": {}, "flagged_from": ""}
    save(w, st)
    return st


def ensure(w, now=None):
    """Existing work folders without a status start their clock the first time they are touched."""
    return load(w) or start(w, now)


def minutes_used(st, now=None):
    return ((now if now is not None else time.time()) - st["started"]) / 60


def evaluate(st, nmeas, n_override_measures, now=None, limits=DEFAULTS):
    """(exceeded, reason). Time since init, build rounds, and the share of measures that needed an override."""
    used = minutes_used(st, now)
    if used > limits["minutes"] + st.get("extra_minutes", 0):
        return True, f"time budget used: {used:.0f} min of {limits['minutes'] + st.get('extra_minutes', 0)}"
    if st["rounds"] >= limits["rounds"] + st.get("extra_rounds", 0):
        return True, f"build rounds used: {st['rounds']} of {limits['rounds'] + st.get('extra_rounds', 0)}"
    if nmeas and n_override_measures / nmeas > limits["override_frac"]:
        return True, f"{n_override_measures}/{nmeas} measures needed overrides (over {limits['override_frac']:.0%}): hand transcription, not conversion"
    return False, ""


def park(w, st, reason, now=None, state="parked"):
    st.update(state=state, reason=reason, parked_at=now if now is not None else time.time())
    save(w, st)
    flagged = st.get("flagged", {})
    lines = [f"# {'PARKED' if state == 'parked' else 'SKIPPED'}: {reason}", "",
             f"Used {minutes_used(st, st['parked_at']):.0f} min and {st['rounds']} build round(s). The spec, overrides and project are kept as they are.",
             f"Open items from the last {st.get('flagged_from') or 'check'}: {len(flagged)} measure(s).", ""]
    for n in sorted(flagged, key=int):
        lines.append(f"- m{n}: " + "; ".join(flagged[n]))
    lines += ["", "To continue: `p2m.py resume NAME --minutes 30 --rounds 3`; to force a single step: add `--force`. See review.html for the crops."]
    (Path(w) / "PARKED.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def resume(w, st, minutes=30, rounds=3):
    st.update(state="active", reason="", extra_minutes=st.get("extra_minutes", 0) + minutes, extra_rounds=st.get("extra_rounds", 0) + rounds)
    save(w, st)
    p = Path(w) / "PARKED.md"
    if p.exists():
        p.unlink()
    return st


def count_override_measures(text):
    """Distinct measures with a non-comment line in overrides.txt."""
    out = set()
    for line in text.splitlines():
        if line.startswith("m") and " " in line:
            try:
                out.add(int(line.split()[0][1:]))
            except ValueError:
                pass
    return len(out)

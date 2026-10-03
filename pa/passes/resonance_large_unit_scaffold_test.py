"""Large-unit scaffold TEST (4 requests, run before the production large-unit pass): same flow as
resonance_large_unit but with the counted parser and per-unit detail output. Kept so `pa_batch.py
resonance_large_unit_scaffold_test fetch` still works; the experiment is finished.

Status: active (finished experiment)

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
from pa.passes.resonance_large_unit import SCAFFOLD_SPEC, fetch_scaffold_test

SPEC = SCAFFOLD_SPEC


def fetch(spec=SPEC, **kwargs):
    return fetch_scaffold_test(spec, **kwargs)

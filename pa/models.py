"""Claude model IDs used by Personal Archaeology scripts — the one place to change them.

Scripts import these constants instead of writing the ID as a string literal (a test fails if a
literal `claude-…` ID appears in live code outside this file). The values below are exactly what the
scripts used before this file existed; changing one changes the model for every pass that uses it,
which affects output and cost, so do it deliberately (see `docs/CONVENTIONS.md`).

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""

# Every Batch pass (tagging, drafting, scoring, treasure-map triage, Facebook passes, resonance
# small/medium rerun) and ProseClean's process_posts / vlog_redo_proofread.
SONNET = "claude-sonnet-5"

# Resonance large-unit rerun and its scaffold test (Opus chosen for the 50+ card units).
OPUS = "claude-opus-5-5"

# model_selection_test.py's Opus arm of the Sonnet-vs-Opus comparison (2026-09-05).
OPUS_5 = "claude-opus-5"

# NOTE (2026-10-03): newer models exist (e.g. claude-sonnet-5-5, claude-opus-5-5). These constants
# deliberately keep the pinned IDs the finished passes were run with; moving to a newer model is a
# decision about cost and output, not a cleanup.

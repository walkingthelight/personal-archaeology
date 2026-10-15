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
# passes) and ProseClean's process_posts / vlog_redo_proofread. Moved from claude-sonnet-5 to
# claude-sonnet-5-5 on 2026-10-12 at Carlos's direction (Sonnet 5.5 is the baseline from here on;
# list price unchanged, $2 / $10 per million tokens). Finished passes were run with SONNET_5.
SONNET = "claude-sonnet-5-5"

# The pinned Sonnet 5.5 id, kept separate so a run that must be Sonnet 5.5 (the Addendum 12 full run) can assert `models.SONNET == models.SONNET_5_5`
# and stop if the global constant ever moves again.
SONNET_5_5 = "claude-sonnet-5-5"

# The model the finished passes ran with before 2026-10-12 (resonance small/medium rerun, the v3 pilot, ...).
# Kept for reproducing or comparing those runs; do not use for new passes.
SONNET_5 = "claude-sonnet-5"

# Resonance large-unit rerun and its scaffold test (Opus chosen for the 50+ card units).
OPUS = "claude-opus-5-5"

# model_selection_test.py's Opus arm of the Sonnet-vs-Opus comparison (2026-09-05).
OPUS_5 = "claude-opus-5"

# NOTE (2026-10-03, updated 2026-10-12): OPUS and OPUS_5 deliberately keep the pinned IDs the finished passes were
# run with; moving to a newer model is a decision about cost and output, not a cleanup. SONNET moved on 2026-10-12.

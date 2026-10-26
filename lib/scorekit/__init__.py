"""Shared code for the PDF -> MuseScore pipeline: durations, the editable score spec, the MusicXML builder,
the checks, Audiveris/MuseScore wrappers and music-font profiles.

Workflow: Audiveris reads the PDF -> `spec.generate()` turns its MusicXML into a plain-text spec (one line per
measure/staff/voice) -> corrections go in an overrides file in the same format -> `builder.build()` writes MusicXML ->
`checks` verify bars, ties, slurs and (for vector PDFs) every pitch against the PDF's music-font glyphs.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only (pdfplumber for checks.glyphs; Audiveris and MuseScore 4 as external programs, used by omr.py/render.py)
"""

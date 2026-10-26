# 0010: pdf-to-musescore text stage (lyrics and chords)

Date: 2026-10-26. Status: accepted.

## Context
Lyrics and chord symbols were rebuilt by hand per score from the PDF text layer (vector files only), or skipped, and the choice to skip (for example Chandelier) meant repeating work later. Audiveris's MusicXML already carries lyrics, but the spec generator dropped them, and the export loses about a third of the chord symbols that Audiveris did recognise in its sheet data.

## Decision
A text stage with its own switch: `project.json` `"text": {"lyrics": true, "chords": true}`, on by default, changed with `p2m.py text NAME --lyrics on|off --chords on|off` (it regenerates `spec_auto.txt` and the chord marks, and writes `text_report.md`). `init` runs it.
- **Lyrics** ride on spec tokens (`C5/6:worse|flirt`, verses joined by `|`, `x-` / `-x-` / `-x` for syllables, ligatures normalised). Overrides keep a replaced voice's lyrics when its note count is unchanged; otherwise `build` lists the voice so they are re-entered.
- **Chords** come from the sheet's chord-name inters; the slot table turns x into a beat offset. They become `kind: chord` marks on the top staff (the builder now writes a proper MusicXML kind for common suffixes and fixes a crash in the earlier chord-mark code).
- **Checks, not trust:** the report lists words missing from the system dictionary, syllables with junk characters, unparsed chord texts and runs of 3 or more measures with no chord. For vector PDFs `check` also compares the PDF text layer: chord symbols per measure and lyric letters per bar (below the vocal staves only).

## Consequences
- Worse Things (scan): 127 syllables and 32 chords read; the dictionary check flags the real OCR faults (a dropped first word, "hat" for "bat", "gainst", a stray `~`), and the chord-gap check points at the runs where chords are missing.
- Chandelier (vector, switch tried on a copy): the text-layer check shows lyric lines Audiveris missed entirely (letters in the PDF, none in the score); chord mismatches there are partly an extra bare `F` in the PDF text and not yet understood, so that check is advisory.
- Not done: filling the missed lyrics and chords from the PDF text layer automatically (the check finds them; entering them is still by hand), and OCR of text on scans beyond what Audiveris read.

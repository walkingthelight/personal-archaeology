"""Music-font profiles for vector PDFs: which characters are note heads, clefs and accidentals, so noteheads can be read
straight off the page. `heads` are (filled, half, whole) characters; `g_octave` is the octave of the treble clef's bottom
line note (4 = E4; 3 for a tenor 8vb treble clef).

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""

PROFILES = {
    "Doremi": {"font": "Doremi", "heads": ["Ï", "ú", "w"], "clef_g": "G", "clef_f": "F", "g_octave": 4,
               "acc": {"b": "b", "#": "#", "n": "n"}, "acc_min_size": 15},
    "MScore": {"font": "MScore", "heads": ["", "", ""], "clef_g": "", "clef_f": "", "g_octave": 4,
               "acc": None, "acc_min_size": 0},
    "Maestro": {"font": "Maestro", "heads": ["œ", "˙", "w"], "clef_g": "V", "clef_f": "?", "g_octave": 4,
                "acc": {"b": "b", "#": "#", "n": "n", "x": "‹"}, "acc_min_size": 15},
}


def profile(name_or_dict):
    if isinstance(name_or_dict, dict):
        return name_or_dict
    return PROFILES[name_or_dict]


def detect(pdf_path):
    """Name of the first known profile whose font appears in the PDF's first music page, or None (scan / unknown font)."""
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        for pg in pdf.pages[:3]:
            names = {c["fontname"] for c in pg.chars}
            for key, prof in PROFILES.items():
                if any(prof["font"] in n for n in names):
                    return key
    return None

# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/livejournal_export_utilities.py. Not maintained; may reference paths or services that no longer exist.
import json


def save_text_file(name, text):
    with open(name, 'w', encoding='utf-8') as file:
        file.write(text)


def save_json_file(name, data):
    save_text_file(name, json.dumps(data, ensure_ascii=False, indent=2))

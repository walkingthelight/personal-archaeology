#!/usr/bin/python3
# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/livejournal_export_diagnose.py. Not maintained; may reference paths or services that no longer exist.
"""One-off diagnostic: fetch a single month's raw export response and dump it,
without trying to parse it as XML. Run this the same way as export.py."""

from authentication import authenticated_request_params
import requests

response = requests.post(
    'https://www.livejournal.com/export_do.bml',
    **authenticated_request_params(),
    data={
        'what': 'journal',
        'year': '2001',
        'month': '11',
        'format': 'xml',
        'header': 'on',
        'encid': '2',
        'field_itemid': 'on',
        'field_eventtime': 'on',
        'field_logtime': 'on',
        'field_subject': 'on',
        'field_event': 'on',
        'field_security': 'on',
        'field_allowmask': 'on',
        'field_currents': 'on'
    }
)

print(f'Status code: {response.status_code}')
print(f'Content-Type: {response.headers.get("Content-Type")}')
print(f'Content length: {len(response.text)} chars')
print('--- first 1000 chars of body ---')
print(response.text[:1000])

with open('diagnose_output.txt', 'w', encoding='utf-8') as f:
    f.write(f'Status code: {response.status_code}\n')
    f.write(f'Content-Type: {response.headers.get("Content-Type")}\n')
    f.write('--- headers ---\n')
    for k, v in response.headers.items():
        f.write(f'{k}: {v}\n')
    f.write('--- full body ---\n')
    f.write(response.text)

print('\nFull output also saved to diagnose_output.txt')

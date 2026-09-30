#!/usr/bin/python3
# DEPRECATED 2026-09-30 — LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree.
# Moved from: py scripts/livejournal_export_download_posts.py. Not maintained; may reference paths or services that no longer exist.

import os
import time
import requests
from sys import exit as sysexit
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta

from authentication import authenticated_request_params
from utilities import save_json_file, save_text_file

DATE_FORMAT = '%Y-%m'
REQUEST_DELAY_SECONDS = 1.5
RETRY_DELAYS_SECONDS = [5, 15, 30]


def get_months():
    try:
        start_month = datetime.strptime(input('Enter start month in YYYY-MM format: '), DATE_FORMAT)
    except Exception as e:
        print(f'\nError with start month entered. Error: {e}. Exiting...')
        sysexit(1)

    try:
        end_month = datetime.strptime(input('Enter end month in YYYY-MM format: '), DATE_FORMAT)
    except Exception as e:
        print(f'\nError with end month entered. Error: {e}. Exiting...')
        sysexit(1)

    return start_month, end_month


def fetch_month_posts(year, month):
    response = requests.post(
        'https://www.livejournal.com/export_do.bml',
        **authenticated_request_params(),
        data={
            'what': 'journal',
            'year': year,
            'month': f'{month:02d}',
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
    return response.text


max_id = 0


def get_max_id():
    global max_id
    max_id += 1
    return max_id


def xml_to_json(xml):
    def f(field):
        return xml.findtext(field)

    item_id = f('itemid')
    return {
        'id': int(item_id) if item_id is not None else get_max_id(),
        'date': f('logtime') or f('eventtime'),
        'subject': f('subject') or '',
        'body': f('event'),
        'eventtime': f('eventtime'),
        'security': f('security'),
        'allowmask': f('allowmask'),
        'current_music': f('current_music'),
        'current_mood': f('current_mood')
    }


def fetch_month_posts_with_retries(year, month):
    """ Fetch a month's posts, retrying on empty/malformed responses (LJ rate limiting). """
    attempt_delays = [0] + RETRY_DELAYS_SECONDS

    for attempt, delay in enumerate(attempt_delays):
        if delay:
            print(f'  Retrying {year}-{month:02d} in {delay}s (attempt {attempt + 1})...')
            time.sleep(delay)

        xml = fetch_month_posts(year, month)

        try:
            root = ET.fromstring(xml)
            return xml, root
        except ET.ParseError as e:
            print(f'  {year}-{month:02d}: parse error on attempt {attempt + 1} ({e}); '
                  f'response was {len(xml)} chars')

    return None, None


def download_posts():
    os.makedirs('posts-xml', exist_ok=True)
    os.makedirs('posts-json', exist_ok=True)

    start_month, end_month = get_months()

    xml_posts = []
    failed_months = []
    month_cursor = start_month

    while month_cursor <= end_month:
        year = month_cursor.year
        month = month_cursor.month

        xml, root = fetch_month_posts_with_retries(year, month)

        if root is None:
            print(f'  Giving up on {year}-{month:02d} after retries; skipping.')
            failed_months.append(f'{year}-{month:02d}')
        else:
            xml_posts.extend(list(root.iter('entry')))
            save_text_file(f'posts-xml/{year}-{month:02d}.xml', xml)

        time.sleep(REQUEST_DELAY_SECONDS)
        month_cursor = month_cursor + relativedelta(months=1)

    json_posts = list(map(xml_to_json, xml_posts))
    save_json_file('posts-json/all.json', json_posts)

    if failed_months:
        save_text_file('posts-xml/FAILED_MONTHS.txt', '\n'.join(failed_months) + '\n')
        print(f'\n{len(failed_months)} month(s) failed after retries — see posts-xml/FAILED_MONTHS.txt')

    return json_posts


if __name__ == '__main__':
    download_posts()

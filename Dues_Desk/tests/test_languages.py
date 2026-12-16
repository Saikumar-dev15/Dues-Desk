import re
import subprocess
import sys
from pathlib import Path

import pytest  #type: ignore 

SCRIPT = {'te': r'[\u0C00-\u0C7F]', 'ta': r'[\u0B80-\u0BFF]', 'kn': r'[\u0C80-\u0CFF]'}
ROOT = Path(__file__).resolve().parent.parent


def turn(client, sid, lang, text):
    return client.post('/api/turn', json={'sid': sid, 'lang': lang, 'text': text}).json()


def test_translation_files_are_complete_and_placeholders_match():
    r = subprocess.run([sys.executable, str(ROOT / 'tools' / 'build_language_packs.py'), '--check'], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize('lang', ['te', 'ta', 'kn'])
def test_assistant_speaks_and_runs_the_whole_flow_in_the_language(client, lang):
    sid = 'l-' + lang
    v = client.post('/api/start', json={'sid': sid, 'lang': lang}).json()
    assert re.search(SCRIPT[lang], v['say'][0])
    assert all(re.search(SCRIPT[lang], c) for c in v['chips'])
    turn(client, sid, lang, 'Suresh Stores owes me 40000 for cloth')
    v = turn(client, sid, lang, 'Tomorrow')
    assert v['step'] == 'confirm' and re.search(SCRIPT[lang], v['say'][0]) and '40,000' in v['say'][0]
    assert turn(client, sid, lang, 'yes')['step'] == 'ask_rem'
    assert turn(client, sid, lang, 'yes')['step'] == 'ask_phone'        # no number saved for this buyer yet
    assert turn(client, sid, lang, '98765 43210')['step'] == 'ask_send_now'
    assert turn(client, sid, lang, 'yes')['step'] == 'ask_tone'
    v = turn(client, sid, lang, 'firm')
    assert v['step'] == 'ask_send' and re.search(SCRIPT[lang], v['reminder']['text'])
    v = turn(client, sid, lang, 'yes')
    assert v['step'] == 'done' and v['send']['tone'] == 'firm'


@pytest.mark.parametrize('lang', ['te', 'ta', 'kn'])
def test_buttons_work_in_native_script_and_native_digits(client, lang):
    import lang_south as L
    sid = 'b-' + lang
    client.post('/api/start', json={'sid': sid, 'lang': lang})
    assert re.search(SCRIPT[lang], turn(client, sid, lang, L.T[lang]['show_all'])['say'][0])    # the "show all" chip is understood
    client.post('/api/start', json={'sid': sid, 'lang': lang})
    digits = {'te': '౪౦౦౦౦', 'ta': '௪௦௦௦௦', 'kn': '೪೦೦೦೦'}[lang]
    v = turn(client, sid, lang, f'Mahesh Stores owes me {digits} for cloth')
    assert v['step'] == 'ask_date'
    v = turn(client, sid, lang, L.T[lang]['tomorrow'])
    assert '40,000' in v['say'][0]


def test_unknown_language_falls_back_to_hindi(client):
    v = client.post('/api/start', json={'sid': 'x', 'lang': 'xx'}).json()
    assert re.search(r'[\u0900-\u097F]', v['say'][0])


def test_reminder_text_in_every_language(app_module):
    from datetime import datetime
    d = {'buyer': 'Suresh', 'amount': 5000, 'date': datetime(2026, 12, 20, 12)}
    for lang in ['en', 'hi', 'te', 'ta', 'kn']:
        for tone in ['gentle', 'firm', 'final']:
            t = app_module.reminder_text(lang, tone, d)
            assert 'Suresh' in t.replace('சுரேஷ்', 'Suresh') and '5,000' in t

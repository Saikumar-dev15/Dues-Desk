"""Tests for the WhatsApp integration. Run from the Dues_Desk folder:  python -m pytest tests -q
Nothing here talks to Meta: live mode is tested with a fake Graph API."""
import hashlib
import hmac
import json
import time

import pytest #type: ignore
from fastapi.testclient import TestClient    #type: ignore 

import app as dd
import whatsapp as W

PHONE = '98765 43210'          # Ramesh Textiles (sample buyer)
WA_ID = '919876543210'


@pytest.fixture()
def client(monkeypatch):
    for k in ('WHATSAPP_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID', 'WHATSAPP_APP_SECRET', 'WHATSAPP_VERIFY_TOKEN'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('WHATSAPP_DEMO', '1')
    dd.SESSIONS.clear(); W.wa.seen.clear(); W.wa.index.clear(); W.wa.pending.clear(); W.wa.hour.clear(); W.wa.tpl_log.clear()
    with TestClient(dd.app) as c:      # `with` keeps one event loop for the whole test (the database driver needs that)
        yield c


def call(c, method, url, sid='s1', **body):
    if method == 'GET':
        return c.get(url, params={'sid': sid, **body})
    return c.post(url, json={'sid': sid, **body})


def ramesh(c, sid='s1'):
    contacts = call(c, 'GET', '/api/contacts', sid).json()['contacts']
    return next(x for x in contacts if x['name'] == 'Ramesh Textiles')


def invoice_of(c, buyer='Ramesh Textiles', sid='s1'):
    return next(i for i in call(c, 'GET', '/api/invoices', sid).json()['invoices'] if i['buyer'] == buyer)


def inbound(text='Sir, I will pay on Friday', frm=WA_ID, mid=None, **extra):
    msg = {'from': frm, 'id': mid or 'wamid.in' + str(time.time_ns()), 'timestamp': str(int(time.time())), 'type': 'text', 'text': {'body': text}, **extra}
    return {'object': 'whatsapp_business_account', 'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '123'}, 'messages': [msg]}}]}]}


def thread(c, sid='s1'):
    return next(t for t in call(c, 'GET', '/api/messages', sid).json()['threads'] if t['name'] == 'Ramesh Textiles')


# ---------- phone numbers ----------
@pytest.mark.parametrize('raw,want', [('98765 43210', '+91 98765 43210'), ('+91-98765-43210', '+91 98765 43210'), ('098765 43210', '+91 98765 43210'),
                                      ('0091 9876543210', '+91 98765 43210'), ('+1 415 555 2671', '+14155552671'), ('', ''), ('12345', None), ('5876543210', None)])
def test_normalize(raw, want):
    assert W.normalize(raw) == want


def test_contact_phone_is_saved_tidy_and_bad_ones_refused(client):
    r = ramesh(client)
    ok = call(client, 'POST', '/api/contacts/update', id=r['id'], type='person', phone=PHONE, upi='')
    assert ok.status_code == 200 and ramesh(client)['phone'] == '+91 98765 43210' and ramesh(client)['wa'] is True
    assert call(client, 'POST', '/api/contacts/update', id=r['id'], type='person', phone='12345', upi='').status_code == 400


# ---------- sending ----------
def test_reminder_without_phone_stays_in_chat(client):
    r = call(client, 'POST', '/api/invoices/remind', id=invoice_of(client)['id'], lang='en').json()
    assert r['via'] == 'no_phone'
    assert 'wa' not in (thread(client)['messages'][-1])


def test_reminder_with_phone_goes_to_whatsapp_with_template_text(client):
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    call(client, 'POST', '/api/settings/profile', name='Sai', shop='Sai Traders', email='', phone='99999 11111', location='')
    r = call(client, 'POST', '/api/invoices/remind', id=invoice_of(client)['id'], lang='en').json()
    assert r['via'] == 'demo'
    m = thread(client)['messages'][-1]
    assert m['kind'] == 'reminder' and m['wa']['status'] == 'sent' and m['wa']['template'] == 'dd_reminder_firm_en'
    assert 'Sai Traders' in m['text'] and '+91 99999 11111' in m['text'] and '₹25,000' in m['text'] and 'demo@upi' not in m['text']
    W.wa._status(m['wa']['id'], 'delivered'); W.wa._status(m['wa']['id'], 'read'); W.wa._status(m['wa']['id'], 'delivered')   # never goes backwards
    assert thread(client)['messages'][-1]['wa']['status'] == 'read'


def test_daily_reminder_limit(client):
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    iid = invoice_of(client)['id']
    codes = [call(client, 'POST', '/api/invoices/remind', id=iid, lang='en').status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_free_text_needs_the_24h_window_and_a_reply_opens_it(client):
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    t = thread(client)
    assert t['wa']['linked'] and not t['wa']['open']
    assert call(client, 'POST', '/api/messages/send', thread=t['id'], text='hello').status_code == 409
    assert client.post('/webhook/whatsapp', json=inbound()).status_code == 200      # buyer writes first
    t = thread(client)
    assert t['wa']['open'] and t['messages'][-1]['from'] == 'them' and t['unread'] >= 1
    ok = call(client, 'POST', '/api/messages/send', thread=t['id'], text='Thank you, I will wait')
    assert ok.status_code == 200 and ok.json()['thread']['messages'][-1]['wa']['status'] == 'sent'


# ---------- receiving ----------
def test_quick_reply_button_notifies_owner_and_duplicates_are_ignored(client):
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    p = inbound('Already paid', mid='wamid.dup', type='button', button={'text': 'Already paid', 'payload': 'ALREADY_PAID'})
    del p['entry'][0]['changes'][0]['value']['messages'][0]['text']
    for _ in range(2):
        client.post('/webhook/whatsapp', json=p)
    msgs = thread(client)['messages']
    assert [m['text'] for m in msgs if m['from'] == 'them' and m.get('wa')] == ['Already paid']
    notes = next(t for t in call(client, 'GET', '/api/messages').json()['threads'] if t['system'])['messages']
    assert any(n.get('key') == 'note_wa_paid' for n in notes)


def test_unknown_number_is_ignored(client):
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    client.post('/webhook/whatsapp', json=inbound(frm='919000000000'))
    assert all(not (m['from'] == 'them' and m.get('wa')) for m in thread(client)['messages'])


def test_pulse_moves_when_a_reply_arrives(client):
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    before = call(client, 'GET', '/api/messages/pulse').json()['v']
    client.post('/webhook/whatsapp', json=inbound())
    assert call(client, 'GET', '/api/messages/pulse').json()['v'] > before


def test_two_shops_same_buyer_reply_goes_to_the_one_you_wrote_last(client):
    for sid in ('a', 'b'):
        call(client, 'POST', '/api/contacts/update', sid=sid, id=ramesh(client, sid)['id'], type='person', phone=PHONE, upi='')
    call(client, 'POST', '/api/invoices/remind', sid='a', id=invoice_of(client, sid='a')['id'], lang='en')
    time.sleep(1.1)
    call(client, 'POST', '/api/invoices/remind', sid='b', id=invoice_of(client, sid='b')['id'], lang='en')
    client.post('/webhook/whatsapp', json=inbound('for b'))
    assert thread(client, 'b')['messages'][-1]['text'] == 'for b'
    assert all(not (m['from'] == 'them' and m.get('wa')) for m in thread(client, 'a')['messages'])


# ---------- live mode against a fake Graph API ----------
@pytest.fixture()
def live(client, monkeypatch):
    monkeypatch.delenv('WHATSAPP_DEMO', raising=False)
    monkeypatch.setenv('WHATSAPP_TOKEN', 't'); monkeypatch.setenv('WHATSAPP_PHONE_NUMBER_ID', '123')
    monkeypatch.setenv('WHATSAPP_APP_SECRET', 'shh'); monkeypatch.setenv('WHATSAPP_VERIFY_TOKEN', 'verify-me')
    sent = []

    async def fake(method, path, **kw):
        sent.append((method, path, kw))
        return {'messages': [{'id': f'wamid.out{len(sent)}'}]}
    monkeypatch.setattr(W.wa, '_graph', fake)
    call(client, 'POST', '/api/contacts/update', id=ramesh(client)['id'], type='person', phone=PHONE, upi='')
    return client, sent


def sign(body):
    return 'sha256=' + hmac.new(b'shh', body, hashlib.sha256).hexdigest()


def test_webhook_handshake(live):
    c, _ = live
    assert c.get('/webhook/whatsapp', params={'hub.mode': 'subscribe', 'hub.verify_token': 'verify-me', 'hub.challenge': '777'}).text == '777'
    assert c.get('/webhook/whatsapp', params={'hub.mode': 'subscribe', 'hub.verify_token': 'nope', 'hub.challenge': '777'}).status_code == 403


def test_webhook_requires_valid_signature(live):
    c, _ = live
    body = json.dumps(inbound()).encode()
    assert c.post('/webhook/whatsapp', content=body).status_code == 403
    assert c.post('/webhook/whatsapp', content=body, headers={'x-hub-signature-256': 'sha256=bad'}).status_code == 403
    assert c.post('/webhook/whatsapp', content=body, headers={'x-hub-signature-256': sign(body)}).status_code == 200
    assert thread(c)['messages'][-1]['from'] == 'them'


def test_template_payload_and_ticks(live):
    c, sent = live
    call(c, 'POST', '/api/invoices/remind', id=invoice_of(c)['id'], lang='hi')
    method, path, kw = sent[-1]
    pl = kw['json']
    assert path == '123/messages' and pl['to'] == WA_ID and pl['type'] == 'template' and pl['template']['name'] == 'dd_reminder_firm_hi'
    comps = pl['template']['components']
    assert len(comps[0]['parameters']) == 7 and [x['parameters'][0]['payload'] for x in comps[1:]] == list(W.PAYLOADS)
    assert all('\n' not in p['text'] for p in comps[0]['parameters'])
    wamid = thread(c)['messages'][-1]['wa']['id']
    for st in ('delivered', 'read'):
        body = json.dumps({'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '123'}, 'statuses': [{'id': wamid, 'status': st, 'recipient_id': WA_ID}]}}]}]}).encode()
        assert c.post('/webhook/whatsapp', content=body, headers={'x-hub-signature-256': sign(body)}).status_code == 200
    assert thread(c)['messages'][-1]['wa']['status'] == 'read'


def test_failed_tick_is_shown_and_owner_notified(live):
    c, _ = live
    call(c, 'POST', '/api/invoices/remind', id=invoice_of(c)['id'], lang='en')
    wamid = thread(c)['messages'][-1]['wa']['id']
    body = json.dumps({'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '123'}, 'statuses': [
        {'id': wamid, 'status': 'failed', 'errors': [{'code': 131026, 'title': 'Message undeliverable'}]}]}}]}]}).encode()
    c.post('/webhook/whatsapp', content=body, headers={'x-hub-signature-256': sign(body)})
    m = thread(c)['messages'][-1]['wa']
    assert m['status'] == 'failed' and m['err']['kind'] == 'not_on_whatsapp'


def test_bsuid_only_reply_is_matched_after_we_learned_it(live):
    c, _ = live
    call(c, 'POST', '/api/invoices/remind', id=invoice_of(c)['id'], lang='en')
    wamid = thread(c)['messages'][-1]['wa']['id']
    st = json.dumps({'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '123'}, 'statuses': [
        {'id': wamid, 'status': 'delivered', 'recipient_id': WA_ID, 'recipient_user_id': 'IN.123456'}]}}]}]}).encode()
    c.post('/webhook/whatsapp', content=st, headers={'x-hub-signature-256': sign(st)})
    p = inbound('hello from a username user', frm='')
    p['entry'][0]['changes'][0]['value']['messages'][0].update({'from_user_id': 'IN.123456'})
    body = json.dumps(p).encode()
    c.post('/webhook/whatsapp', content=body, headers={'x-hub-signature-256': sign(body)})
    assert thread(c)['messages'][-1]['text'] == 'hello from a username user'


def test_graph_error_is_reported_and_nothing_is_saved(live, monkeypatch):
    c, _ = live

    async def boom(*a, **k):
        raise W.WAError('template_missing', 'not approved yet', 132001)
    monkeypatch.setattr(W.wa, '_graph', boom)
    r = call(c, 'POST', '/api/invoices/remind', id=invoice_of(c)['id'], lang='en')
    assert r.status_code == 502 and r.json()['error'] == 'template_missing'
    assert all(m['kind'] != 'reminder' for m in thread(c)['messages'])


def test_template_files_match_what_is_sent():
    defs = W.template_defs()
    assert len(defs) == 15 and {d['language'] for d in defs} == {'en', 'hi', 'te', 'ta', 'kn'}   # 3 tones x 5 languages
    for d in defs:
        body = d['components'][0]
        assert body['text'].count('{{') == 7 and not body['text'].startswith('{{') and not body['text'].rstrip().endswith('}}')
        assert len(body['example']['body_text'][0]) == 7
        assert all(len(b['text']) <= 25 for b in d['components'][2]['buttons'])


# ---------- the Connect WhatsApp page ----------
@pytest.fixture()
def connect(client, monkeypatch, tmp_path):
    saved = {k: v for k, v in __import__('os').environ.items() if k.startswith('WHATSAPP_')}
    for k in list(saved):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / '.env'
    env.write_bytes(b'SARVAM_API_KEY=abc\r\n# note\r\nWHATSAPP_DEMO=1\r\nWHATSAPP_TOKEN=   # paste here\r\n')
    monkeypatch.setattr(W, 'ENV_PATH', env)
    yield client, env
    import os
    for k in [k for k in os.environ if k.startswith('WHATSAPP_')]:
        del os.environ[k]
    os.environ.update(saved)


TOKEN = 'EAAG' + 'x' * 40


def test_connect_saves_keys_into_env_and_goes_live(connect):
    c, env = connect
    assert c.get('/api/whatsapp/config').json()['mode'] == 'off'
    r = c.post('/api/whatsapp/config', json={'token': TOKEN, 'phoneId': '1234567890', 'wabaId': '9876543210', 'secret': 'a' * 32})
    cfg = r.json()
    assert r.status_code == 200 and cfg['mode'] == 'live' and cfg['tokenSet'] and cfg['secretSet'] and len(cfg['verifyToken']) >= 20
    assert TOKEN not in r.text and 'a' * 32 not in r.text                    # secrets are never sent back
    raw = env.read_bytes().decode()
    assert '\r\n' in raw and 'SARVAM_API_KEY=abc' in raw and '# note' in raw     # other lines and Windows line endings survive
    assert f'WHATSAPP_TOKEN={TOKEN}' in raw and 'WHATSAPP_DEMO=\r\n' in raw and raw.count('WHATSAPP_TOKEN') == 1


def test_connect_rejects_bad_input_and_remote_callers(connect, monkeypatch):
    c, env = connect
    for body in ({'token': 'short', 'phoneId': '1234567890', 'wabaId': '9876543210'}, {'token': TOKEN, 'phoneId': 'abc', 'wabaId': '9876543210'},
                 {'token': '', 'phoneId': '1234567890', 'wabaId': '9876543210'}):
        assert c.post('/api/whatsapp/config', json=body).status_code == 400
    monkeypatch.setattr(W, '_local', lambda request: False)
    assert c.post('/api/whatsapp/config', json={'token': TOKEN, 'phoneId': '1234567890', 'wabaId': '9876543210'}).status_code == 403
    assert c.post('/api/whatsapp/templates').status_code == 403
    assert b'WHATSAPP_TOKEN=   #' in env.read_bytes()                            # nothing was written


def test_connect_test_button_reports_who_you_are_or_why_not(connect, monkeypatch):
    c, _ = connect
    assert c.get('/api/whatsapp/test').json() == {'ok': False, 'reason': 'not_connected'}
    c.post('/api/whatsapp/config', json={'token': TOKEN, 'phoneId': '1234567890', 'wabaId': '9876543210'})

    async def good(method, path, **kw):
        return {'display_phone_number': '+1 555 000 1111', 'verified_name': 'Test Number', 'name_status': 'APPROVED', 'quality_rating': 'GREEN'}
    monkeypatch.setattr(W.wa, '_graph', good)
    r = c.get('/api/whatsapp/test').json()
    assert r['ok'] and r['number'] == '+1 555 000 1111' and r['name'] == 'Test Number'

    async def expired(*a, **k):
        raise W.WAError('bad_token', 'expired', 190)
    monkeypatch.setattr(W.wa, '_graph', expired)
    assert c.get('/api/whatsapp/test').json()['reason'] == 'bad_token'

    async def wrong_id(*a, **k):
        raise W.WAError('wa_error', 'Unsupported get request', 100)
    monkeypatch.setattr(W.wa, '_graph', wrong_id)
    assert c.get('/api/whatsapp/test').json()['reason'] == 'bad_id'


def test_connect_templates_list_and_submit_only_the_missing_ones(connect, monkeypatch):
    c, _ = connect
    c.post('/api/whatsapp/config', json={'token': TOKEN, 'phoneId': '1234567890', 'wabaId': '9876543210'})
    posted = []

    async def graph(method, path, **kw):
        if method == 'GET':
            return {'data': [{'name': 'dd_reminder_gentle_en', 'language': 'en', 'status': 'APPROVED'}] + [{'name': n, 'language': l, 'status': 'PENDING'} for n, l in posted]}
        posted.append((kw['json']['name'], kw['json']['language']))
        return {'id': '1'}
    monkeypatch.setattr(W.wa, '_graph', graph)
    before = c.get('/api/whatsapp/templates').json()['templates']
    assert [t['status'] for t in before].count('NOT_SUBMITTED') == 14 and before[0]['status'] == 'APPROVED'
    r = c.post('/api/whatsapp/templates').json()
    assert len(posted) == 14 and ('dd_reminder_gentle_en', 'en') not in posted
    assert sorted(x['result'] for x in r['results']).count('submitted') == 14 and all(t['status'] != 'NOT_SUBMITTED' for t in r['templates'])


def test_webhook_handshake_and_calls_are_remembered_for_the_page(connect):
    c, _ = connect
    c.post('/api/whatsapp/config', json={'token': TOKEN, 'phoneId': '1234567890', 'wabaId': '9876543210', 'secret': 'b' * 32})
    vt = c.get('/api/whatsapp/config').json()['verifyToken']
    assert c.get('/webhook/whatsapp', params={'hub.mode': 'subscribe', 'hub.verify_token': vt, 'hub.challenge': '42'}).text == '42'
    body = b'{"entry": []}'
    sig = 'sha256=' + hmac.new(b'b' * 32, body, hashlib.sha256).hexdigest()
    assert c.post('/webhook/whatsapp', content=body, headers={'x-hub-signature-256': sig}).status_code == 200
    cfg = c.get('/api/whatsapp/config').json()
    assert cfg['lastVerify'] and cfg['lastWebhook']


def test_connect_page_is_served(client):
    assert client.get('/whatsapp').status_code == 200 and 'whatsapp-connect.js' in client.get('/whatsapp').text


def test_test_mode_switch_wins_over_saved_keys_and_saving_again_goes_live(connect):
    c, _ = connect
    body = {'token': TOKEN, 'phoneId': '1234567890', 'wabaId': '9876543210'}
    assert c.post('/api/whatsapp/config', json=body).json()['mode'] == 'live'
    assert c.post('/api/whatsapp/config', json={'demo': True}).json()['mode'] == 'demo'
    assert c.post('/api/whatsapp/config', json={**body, 'token': ''}).json()['mode'] == 'live'      # token kept, test mode off


def test_setup_page_is_hidden_from_everyone_but_the_owner(client, monkeypatch):
    monkeypatch.setattr(W, '_local', lambda request: False)
    assert client.get('/whatsapp').status_code == 404


def test_messages_page_never_links_to_setup_or_wa_me(client):
    js = client.get('/static/dashboard/js/messages.js').text
    assert '/whatsapp' not in js and 'wa.me' not in js and 'Connect' not in js

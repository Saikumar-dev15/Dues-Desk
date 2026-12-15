"""WhatsApp + the database: a logged-in shopkeeper's chats must survive restarts and be reachable from the webhook,
which Meta calls with no login, no cookie and no browser session."""
import time

from db import engine
import pytest      #type: ignore 
from fastapi.testclient import TestClient    #type: ignore 

import whatsapp as W
from conftest import login

_n = [0]


def fresh_buyer_phone():
    """A buyer number no other test uses (the database is shared between tests, and replies go to whoever wrote to a number last)."""
    _n[0] += 1
    d = '98%08d' % ((__import__('os').getpid() * 100 + _n[0]) % 10**8)
    return d, '91' + d


@pytest.fixture()
def wa_client(app_module, monkeypatch):
    for k in ('WHATSAPP_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID', 'WHATSAPP_APP_SECRET', 'WHATSAPP_VERIFY_TOKEN'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('WHATSAPP_DEMO', '1')
    app_module.SESSIONS.clear(); W.wa.seen.clear(); W.wa.index.clear(); W.wa.pending.clear(); W.wa.hour.clear(); W.wa.tpl_log.clear()
    with TestClient(app_module.app) as c:
        yield c


def forget_everything(app_module):
    """What a restart (or a different worker) looks like: no session in memory, no wamid index, no 'seen' list."""
    app_module.SESSIONS.clear(); W.wa.seen.clear(); W.wa.index.clear(); W.wa.pending.clear(); W.wa.hour.clear(); W.wa.tpl_log.clear()


def inbound(frm, text='Sir, I will pay on Friday', mid=None, **extra):
    msg = {'from': frm, 'id': mid or 'wamid.in' + str(time.time_ns()), 'timestamp': str(int(time.time())), 'type': 'text', 'text': {'body': text}, **extra}
    return {'object': 'whatsapp_business_account', 'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '123'}, 'messages': [msg]}}]}]}


def status(wamid, st, wa_id):
    return {'object': 'whatsapp_business_account', 'entry': [{'changes': [{'field': 'messages', 'value': {'metadata': {'phone_number_id': '123'},
            'statuses': [{'id': wamid, 'status': st, 'recipient_id': wa_id}]}}]}]}


def setup_buyer(c, sid='s', phone=None):
    """A real (logged-in) shopkeeper with one buyer who has a phone number and an invoice. Returns the sid."""
    login(c)
    c.post('/api/contacts', json={'sid': sid, 'name': 'Ramesh Textiles', 'type': 'business', 'phone': phone or fresh_buyer_phone()[0], 'upi': ''})
    c.post('/api/invoices/new', json={'sid': sid, 'buyer': 'Ramesh Textiles', 'amount': 25000, 'reason': 'cloth', 'due': '2026-12-01'})
    return sid


def thread(c, sid='s'):
    return next(t for t in c.get('/api/messages', params={'sid': sid}).json()['threads'] if t['name'] == 'Ramesh Textiles')


def test_buyer_reply_reaches_a_logged_in_shopkeeper_after_a_restart(wa_client, app_module):
    ph, wa_id = fresh_buyer_phone()
    c, sid = wa_client, setup_buyer(wa_client, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    assert c.post('/api/invoices/remind', json={'sid': sid, 'id': iid, 'lang': 'en'}).json()['via'] == 'demo'
    forget_everything(app_module)
    assert c.post('/webhook/whatsapp', content=__import__('json').dumps(inbound(wa_id, 'I will pay on Friday')), headers={'content-type': 'application/json'}).text == 'ok'
    msgs = thread(c, sid)['messages']
    assert [m['text'] for m in msgs if m['from'] == 'them'] == ['I will pay on Friday']
    assert thread(c, sid)['unread'] == 1


def test_delivery_ticks_find_the_right_message_after_a_restart(wa_client, app_module):
    ph, wa_id = fresh_buyer_phone()
    c, sid = wa_client, setup_buyer(wa_client, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    c.post('/api/invoices/remind', json={'sid': sid, 'id': iid, 'lang': 'en'})
    wamid = thread(c, sid)['messages'][-1]['wa']['id']
    forget_everything(app_module)
    import json
    for st in ('sent', 'delivered', 'read'):
        c.post('/webhook/whatsapp', content=json.dumps(status(wamid, st, wa_id)), headers={'content-type': 'application/json'})
    assert thread(c, sid)['messages'][-1]['wa']['status'] == 'read'


def test_a_reply_from_an_unknown_number_is_ignored_and_does_not_break(wa_client, app_module):
    import json
    c, sid = wa_client, setup_buyer(wa_client)
    forget_everything(app_module)
    assert c.post('/webhook/whatsapp', content=json.dumps(inbound('919000000009')), headers={'content-type': 'application/json'}).text == 'ok'
    assert [m for m in thread(c, sid)['messages'] if m['from'] == 'them'] == []


def test_two_shopkeepers_with_the_same_buyer_number_the_latest_sender_gets_the_reply(wa_client, app_module):
    import json
    ph, wa_id = fresh_buyer_phone()
    c = wa_client
    sid = setup_buyer(c, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    c.post('/api/invoices/remind', json={'sid': sid, 'id': iid, 'lang': 'en'})            # shopkeeper A sends first
    c.cookies.clear()
    setup_buyer(c, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    time.sleep(1.1)   # "who wrote to this number last" is compared to the second
    c.post('/api/invoices/remind', json={'sid': sid, 'id': iid, 'lang': 'en'})            # shopkeeper B sends later
    forget_everything(app_module)
    c.post('/webhook/whatsapp', content=json.dumps(inbound(wa_id, 'hello')), headers={'content-type': 'application/json'})
    assert [m['text'] for m in thread(c, sid)['messages'] if m['from'] == 'them'] == ['hello']   # B is logged in now: B got it


def test_duplicate_webhook_delivery_is_stored_once(wa_client, app_module):
    import json
    ph, wa_id = fresh_buyer_phone()
    c, sid = wa_client, setup_buyer(wa_client, phone=ph)
    body = json.dumps(inbound(wa_id, 'only once', mid='wamid.same' + wa_id))
    forget_everything(app_module)
    for _ in range(3):
        c.post('/webhook/whatsapp', content=body, headers={'content-type': 'application/json'})
        forget_everything(app_module)
    assert [m['text'] for m in thread(c, sid)['messages'] if m['from'] == 'them'] == ['only once']


def test_a_tick_that_beats_the_save_is_claimed_when_the_message_is_saved(wa_client, app_module):
    import json
    from sqlalchemy import select     #type: ignore 
    from db import whatsapp_store as ws
    from db.models import WaEvent
    ph, wa_id = fresh_buyer_phone()
    c = wa_client
    user = login(c)
    wamid = 'wamid.early' + wa_id
    c.post('/webhook/whatsapp', content=json.dumps(status(wamid, 'delivered', wa_id)), headers={'content-type': 'application/json'})

    async def event():
        async with engine.session() as db:
            return (await db.execute(select(WaEvent.user_id).where(WaEvent.wamid == wamid))).scalars().all()

    async def save_the_message():
        import uuid
        async with engine.session() as db:
            async with db.begin():
                await ws.index_sent(db, uuid.UUID(user['id']), [{'wamid': wamid, 'thread': 't', 'template': False, 'phone': wa_id}])
    assert c.portal.call(event) == [None]          # waiting, nobody owns it yet
    c.portal.call(save_the_message)
    assert [str(x) for x in c.portal.call(event)] == [user['id']]   # claimed by the shopkeeper whose message it is


def test_webhook_asks_meta_to_retry_when_the_database_is_down(wa_client, app_module, monkeypatch):
    import json
    from sqlalchemy.exc import OperationalError       #type: ignore 
    from db import whatsapp_store as ws
    ph, wa_id = fresh_buyer_phone()
    c = wa_client
    setup_buyer(c, phone=ph)

    async def boom(*a, **k):
        raise OperationalError('select 1', {}, Exception('connection refused'))
    monkeypatch.setattr(ws, 'owner_of_phone', boom)
    r = c.post('/webhook/whatsapp', content=json.dumps(inbound(wa_id, 'please retry me')), headers={'content-type': 'application/json'})
    assert r.status_code == 503          # not 200: a 200 would make Meta drop the message for good


def test_sending_limit_holds_after_a_restart(wa_client, app_module, monkeypatch):
    monkeypatch.setenv('WHATSAPP_MAX_REMINDERS_PER_DAY', '2')
    ph, wa_id = fresh_buyer_phone()
    c, sid = wa_client, setup_buyer(wa_client, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    codes = []
    for _ in range(3):
        codes.append(c.post('/api/invoices/remind', json={'sid': sid, 'id': iid, 'lang': 'en'}).status_code)
        forget_everything(app_module)          # restart between every send: an in-memory counter would forget
    assert codes == [200, 200, 429]


def test_the_limit_cannot_be_dodged_by_changing_the_browser_sid(wa_client, app_module, monkeypatch):
    monkeypatch.setenv('WHATSAPP_MAX_REMINDERS_PER_DAY', '1')
    ph, wa_id = fresh_buyer_phone()
    c, sid = wa_client, setup_buyer(wa_client, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    assert c.post('/api/invoices/remind', json={'sid': 'sid-one', 'id': iid, 'lang': 'en'}).status_code == 200
    assert c.post('/api/invoices/remind', json={'sid': 'sid-two', 'id': iid, 'lang': 'en'}).status_code == 429


def test_status_ticks_for_the_logged_out_demo_still_work_in_memory(wa_client, app_module):
    """The demo (no login) must behave exactly as before this change."""
    import json
    c = wa_client
    c.cookies.clear()
    r = c.get('/api/contacts', params={'sid': 'guest'}).json()['contacts']
    rid = next(x['id'] for x in r if x['name'] == 'Ramesh Textiles')
    c.post('/api/contacts/update', json={'sid': 'guest', 'id': rid, 'type': 'person', 'phone': '98765 43210', 'upi': ''})
    iid = next(i for i in c.get('/api/invoices', params={'sid': 'guest'}).json()['invoices'] if i['buyer'] == 'Ramesh Textiles')['id']
    c.post('/api/invoices/remind', json={'sid': 'guest', 'id': iid, 'lang': 'en'})
    wamid = next(t for t in c.get('/api/messages', params={'sid': 'guest'}).json()['threads'] if t['name'] == 'Ramesh Textiles')['messages'][-1]['wa']['id']
    c.post('/webhook/whatsapp', content=json.dumps(status(wamid, 'read', '919876543210')), headers={'content-type': 'application/json'})
    th = next(t for t in c.get('/api/messages', params={'sid': 'guest'}).json()['threads'] if t['name'] == 'Ramesh Textiles')
    assert th['messages'][-1]['wa']['status'] == 'read'


@pytest.mark.parametrize('lang', ['en', 'hi', 'te', 'ta', 'kn'])
def test_reminder_goes_out_in_every_language(wa_client, lang):
    """Used to crash for te / ta / kn: the WhatsApp reminder templates only existed in English and Hindi."""
    import re
    script = {'en': r'Hello|reminder|pending', 'hi': r'[\u0900-\u097F]', 'te': r'[\u0C00-\u0C7F]', 'ta': r'[\u0B80-\u0BFF]', 'kn': r'[\u0C80-\u0CFF]'}[lang]
    ph, wa_id = fresh_buyer_phone()
    c, sid = wa_client, setup_buyer(wa_client, phone=ph)
    iid = c.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['id']
    r = c.post('/api/invoices/remind', json={'sid': sid, 'id': iid, 'lang': lang})
    assert r.status_code == 200 and r.json()['via'] == 'demo'
    last = thread(c, sid)['messages'][-1]
    assert last['from'] == 'me' and re.search(script, last['text'])


def test_template_language_codes_are_the_ones_meta_uses():
    import whatsapp as W
    assert {d['language'] for d in W.template_defs()} == {'en', 'hi', 'te', 'ta', 'kn'}
    assert all(len(b) <= 25 for l in W.LANGS for b in W.BUTTONS[l])       # Meta's limit for a quick-reply button
    assert all(W.template_name(l, t) == f'dd_reminder_{t}_{l}' for l in W.LANGS for t in W.TONES)

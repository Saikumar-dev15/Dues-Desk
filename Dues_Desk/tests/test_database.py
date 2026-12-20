from conftest import login


def say(client, sid, text, lang='en'):
    return client.post('/api/turn', json={'sid': sid, 'lang': lang, 'text': text}).json()


def test_phone_numbers_are_normalised():
    from db.auth import normalize_phone as n
    assert n('98765 43210') == '+919876543210'
    assert n('+91 98765-43210') == '+919876543210'
    assert n('09876543210') == '+919876543210'
    assert n('12345') is None and n('5876543210') is None


def test_otp_rules(client):
    assert client.post('/api/auth/otp/request', json={'phone': '123', 'purpose': 'signup'}).status_code == 400
    code = client.post('/api/auth/otp/request', json={'phone': '9000000001', 'purpose': 'signup'}).json()['devCode']
    form = {'name': 'Asha', 'shopName': 'Asha Stores', 'phone': '9000000001', 'username': 'asha_store', 'password': 'secret123', 'agree': True, 'languages': ['kn']}
    bad = client.post('/api/auth/signup', json={**form, 'code': '000000' if code != '000000' else '111111'})
    assert bad.status_code == 400 and bad.json()['error'] == 'wrong_code'
    ok = client.post('/api/auth/signup', json={**form, 'code': code})
    assert ok.status_code == 200 and ok.json()['user']['language'] == 'kn' and ok.json()['new'] is True
    assert 'dd_auth' in ok.headers['set-cookie'] and 'HttpOnly' in ok.headers['set-cookie']
    client.post('/api/auth/logout')
    # a code works once: the same number cannot sign up again, and the used code cannot sign in
    assert client.post('/api/auth/signup', json={**form, 'code': code}).json()['error'] == 'phone_taken'
    assert client.post('/api/auth/otp/verify', json={'phone': '9000000001', 'code': code}).json()['error'] == 'code_expired'


def test_otp_request_rate_limit(client):
    codes = [client.post('/api/auth/otp/request', json={'phone': '9000000002', 'purpose': 'signup'}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_logged_in_data_survives_a_restart_and_stays_private(client, app_module):
    login(client)
    client.post('/api/start', json={'sid': 'a', 'lang': 'en'})
    for t in ['Ramesh Traders owes me 40000', 'cloth', '20 December', 'yes', 'no']:
        say(client, 'a', t)
    rows = client.get('/api/dashboard', params={'sid': 'a'}).json()['rows']
    assert [(r['buyer'], r['amount']) for r in rows] == [('Ramesh Traders', 40000)]
    app_module.SESSIONS.clear()  # server memory wiped, as after a restart or a different worker
    rows = client.get('/api/dashboard', params={'sid': 'whatever'}).json()['rows']
    assert [(r['buyer'], r['amount']) for r in rows] == [('Ramesh Traders', 40000)]
    client.cookies.clear()   # a second person logs in on the same browser
    login(client)
    assert client.get('/api/dashboard', params={'sid': 'a'}).json()['rows'] == []


def test_new_real_user_starts_empty_but_guest_sees_demo(client):
    assert len(client.get('/api/dashboard', params={'sid': 'guest-1'}).json()['rows']) > 0   # demo data for visitors
    login(client)
    assert client.get('/api/dashboard', params={'sid': 'guest-1'}).json()['rows'] == []      # real users never see demo data


def test_voice_conversation_can_continue_on_another_worker(client, app_module):
    login(client)
    client.post('/api/start', json={'sid': 'w', 'lang': 'en'})
    say(client, 'w', 'Suresh Stores owes me 5000')
    for step in ['cloth', '20 December']:
        app_module.SESSIONS.clear()   # every message lands on a "different worker"
        v = say(client, 'w', step)
    app_module.SESSIONS.clear()
    assert say(client, 'w', 'yes')['say'][0] == 'Saved.'


def test_paid_invoice_attachment_calendar_and_goals_persist(client, app_module):
    login(client)
    sid = 's'
    client.post('/api/invoices/new', json={'sid': sid, 'buyer': 'Kumar Auto', 'amount': 12500, 'due': '2026-12-30'})
    inv = client.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]
    assert client.post('/api/invoices/paid', json={'sid': sid, 'id': inv['id']}).status_code == 200
    client.post('/api/goals', json={'sid': sid, 'name': 'Fridge', 'target': 50000})
    th = [t for t in client.get('/api/messages', params={'sid': sid}).json()['threads'] if not t.get('system')][0]['id']
    up = client.post('/api/messages/file', data={'sid': sid, 'thread': th}, files={'file': ('n.txt', b'hello bytes', 'text/plain')})
    assert up.status_code == 200
    app_module.SESSIONS.clear()
    assert client.get('/api/invoices', params={'sid': sid}).json()['invoices'][0]['status'] == 'paid'
    assert [g['name'] for g in client.get('/api/goals', params={'sid': sid}).json()['goals']] == ['Fridge']
    msgs = [m for t in client.get('/api/messages', params={'sid': sid}).json()['threads'] for m in t['messages'] if m.get('kind') == 'file']
    assert client.get('/api/messages/file', params={'sid': sid, 'id': msgs[0]['file']['id']}).content == b'hello bytes'


def test_language_is_saved_on_the_account(client):
    login(client)
    client.patch('/api/auth/me', json={'language': 'ta', 'shopName': 'Asha Stores'})
    me = client.get('/api/auth/me').json()['user']
    assert me['language'] == 'ta' and me['shopName'] == 'Asha Stores'
    assert client.patch('/api/auth/me', json={'language': 'xx'}).status_code == 400


def test_logout_ends_the_session(client):
    login(client)
    client.post('/api/auth/logout')
    assert client.get('/api/auth/me').json()['user'] is None


def test_healthz(client):
    assert client.get('/healthz').json()['ok'] is True  # (plus 'redis': up/down when REDIS_URL is set)

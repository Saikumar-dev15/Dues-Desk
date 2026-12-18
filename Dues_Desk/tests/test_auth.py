"""Sign-up, password sign-in, mobile code, forgot password, guest mode and the login gate."""
from db import auth as A


def _ip(n):
    return {'x-forwarded-for': f'10.9.9.{n}'}


def _code(client, phone, purpose, ip):
    return client.post('/api/auth/otp/request', json={'phone': phone, 'purpose': purpose}, headers=ip).json().get('devCode')


def test_sign_up_then_sign_in_by_username_or_number_and_wrong_password_offers_a_code(client):
    ip, phone = _ip(1), '9111111111'
    code = _code(client, phone, 'signup', ip)
    r = client.post('/api/auth/signup', json={'name': 'Ravi', 'shopName': 'Ravi Traders', 'phone': phone, 'code': code,
                                              'username': 'ravi_traders', 'password': 'goodpass1', 'agree': True}, headers=ip)
    assert r.status_code == 200 and r.json()['new'] is True and r.json()['user']['username'] == 'ravi_traders'
    client.post('/api/auth/logout')
    bad = client.post('/api/auth/signin', json={'identifier': 'ravi_traders', 'password': 'nope'}, headers=ip)
    assert bad.status_code == 401 and bad.json()['error'] == 'wrong_password' and bad.json()['canUseOtp'] is True
    assert client.post('/api/auth/signin', json={'identifier': phone, 'password': 'goodpass1'}, headers=ip).status_code == 200
    client.post('/api/auth/logout')
    assert client.post('/api/auth/signin', json={'identifier': 'RAVI_TRADERS', 'password': 'goodpass1'}, headers=ip).status_code == 200


def test_sign_up_refuses_bad_or_taken_details(client):
    ip = _ip(2)
    base = {'name': 'Meena', 'shopName': 'Meena Stores', 'phone': '9122222222', 'username': 'meena_s', 'password': 'goodpass1', 'agree': True}
    assert client.post('/api/auth/signup', json={**base, 'username': '1bad'}, headers=ip).json()['error'] == 'bad_username'
    assert client.post('/api/auth/signup', json={**base, 'password': 'short'}, headers=ip).json()['error'] == 'weak_password'
    assert client.post('/api/auth/signup', json={**base, 'agree': False}, headers=ip).json()['error'] == 'must_agree'
    assert client.post('/api/auth/otp/request', json={'phone': '9122222222', 'purpose': 'login'}, headers=ip).json()['error'] == 'no_account'


def test_forgot_password_sends_a_code_and_the_reset_link_works_once(client):
    ip, phone = _ip(3), '9133333333'
    code = _code(client, phone, 'signup', ip)
    client.post('/api/auth/signup', json={'name': 'Kumar', 'shopName': 'Kumar Auto', 'phone': phone, 'code': code,
                                          'username': 'kumar_auto', 'password': 'oldpass12', 'agree': True}, headers=ip)
    client.post('/api/auth/logout')
    login_code = _code(client, phone, 'login', ip)  # a code sent for signing in ...
    cross = client.post('/api/auth/otp/verify', json={'identifier': 'kumar_auto', 'code': login_code, 'purpose': 'reset'}, headers=ip)
    assert cross.status_code == 400 and cross.json()['error'] == 'code_expired'  # ... cannot be used to reset a password
    fg = client.post('/api/auth/password/forgot', json={'identifier': 'kumar_auto'}, headers=ip)
    assert fg.status_code == 200 and fg.json()['maskedPhone'].endswith('3333')
    tok = client.post('/api/auth/otp/verify', json={'identifier': 'kumar_auto', 'code': fg.json()['devCode'], 'purpose': 'reset'}, headers=ip).json()['resetToken']
    done = client.post('/api/auth/password/reset', json={'resetToken': tok, 'password': 'newpass123', 'username': 'kumar_new'}, headers=ip)
    assert done.status_code == 200 and done.json()['user']['username'] == 'kumar_new'
    assert client.post('/api/auth/password/reset', json={'resetToken': tok, 'password': 'another99'}, headers=ip).json()['error'] == 'reset_expired'
    client.post('/api/auth/logout')
    assert client.post('/api/auth/signin', json={'identifier': 'kumar_new', 'password': 'newpass123'}, headers=ip).status_code == 200
    assert client.post('/api/auth/signin', json={'identifier': 'kumar_auto', 'password': 'oldpass12'}, headers=ip).status_code == 401


def test_pages_need_a_login_unless_guest(client, monkeypatch):
    monkeypatch.setattr(A, 'MODE', 'required')
    client.cookies.clear()
    r = client.get('/', follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers['location'] == '/login'
    assert client.get('/login').status_code == 200
    assert client.get('/api/dashboard', params={'sid': 'x'}).status_code == 401
    assert client.get('/api/auth/me').json()['guestAllowed'] is True
    assert client.post('/api/auth/guest').status_code == 200
    assert client.get('/', follow_redirects=False).status_code == 200
    client.cookies.clear()


def test_social_sign_in_is_off_until_its_keys_are_set(client, monkeypatch):
    monkeypatch.delenv('GOOGLE_CLIENT_ID', raising=False)
    r = client.get('/api/auth/social/google/start', follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers['location'].startswith('/login?social=off')


def test_unknown_number_is_told_to_sign_up(client):
    r = client.post('/api/auth/otp/request', json={'phone': '9144444444', 'purpose': 'login'}, headers=_ip(4))
    assert r.status_code == 404 and r.json()['error'] == 'no_account'


def test_pick_one_or_two_languages_and_switch_only_between_them(client):
    from conftest import login
    login(client)  # a new account has not picked languages yet
    assert client.get('/api/auth/me').json()['user']['needsLanguage'] is True
    assert client.post('/api/auth/languages', json={'languages': ['hi', 'ta', 'kn']}).json()['error'] == 'pick_one_or_two'
    assert client.post('/api/auth/languages', json={'languages': []}).json()['error'] == 'pick_one_or_two'
    assert client.post('/api/auth/languages', json={'languages': ['xx']}).json()['error'] == 'pick_one_or_two'
    ok = client.post('/api/auth/languages', json={'languages': ['ta', 'hi']})
    assert ok.status_code == 200 and ok.json()['user']['languages'] == ['ta', 'hi'] and ok.json()['user']['language'] == 'ta'
    assert client.patch('/api/auth/me', json={'language': 'kn'}).json()['error'] == 'bad_language'   # not picked
    assert client.patch('/api/auth/me', json={'language': 'hi'}).status_code == 200                  # picked: fine


def test_signed_in_without_picks_goes_to_the_picker_first(client):
    from conftest import login
    login(client)
    r = client.get('/', follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers['location'] == '/choose-language'
    client.post('/api/auth/languages', json={'languages': ['en']})
    assert client.get('/', follow_redirects=False).status_code == 200


def test_languages_picked_during_sign_up_are_kept(client):
    ip = _ip(9)
    phone = '9155555555'
    code = _code(client, phone, 'signup', ip)
    bad = client.post('/api/auth/signup', json={'name': 'Lakshmi', 'shopName': 'Lakshmi Stores', 'phone': phone, 'code': code,
                                                'username': 'lakshmi_s', 'password': 'goodpass1', 'agree': True,
                                                'languages': ['ta', 'te', 'kn']}, headers=ip)
    assert bad.status_code == 400 and bad.json()['error'] == 'pick_one_or_two'
    ok = client.post('/api/auth/signup', json={'name': 'Lakshmi', 'shopName': 'Lakshmi Stores', 'phone': phone, 'code': code,
                                               'username': 'lakshmi_s', 'password': 'goodpass1', 'agree': True,
                                               'languages': ['ta', 'te']}, headers=ip)
    assert ok.status_code == 200 and ok.json()['user']['languages'] == ['ta', 'te'] and ok.json()['user']['language'] == 'ta'
    assert ok.json()['user']['needsLanguage'] is False

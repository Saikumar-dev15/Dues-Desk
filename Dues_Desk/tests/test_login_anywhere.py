"""Sign in from any device with the username OR the mobile number, however a phone keyboard typed it. And: the database is the same file
whichever folder the app is started from (the cause of 'I made an account on my laptop and the phone says wrong username or password')."""
import os
import sqlite3

import pytest  # type: ignore

from db import engine

_n = [0]
PASSWORD = 'MyPass@123'


@pytest.fixture()
def account(client):
    """A fresh account made on 'the laptop'. Returns (username, 10-digit mobile)."""
    _n[0] += 1
    k = os.getpid() * 100 + _n[0]
    phone, username = f'9{k % 10**9:09d}', f'sai_kumar{k}'
    ip = {'x-forwarded-for': f'10.31.{k % 250}.{_n[0] % 250}'}
    code = client.post('/api/auth/otp/request', json={'phone': phone, 'purpose': 'signup'}, headers=ip).json()['devCode']
    r = client.post('/api/auth/signup', json={'name': 'Sai Kumar', 'shopName': 'Sai Textiles', 'phone': phone, 'code': code, 'username': username,
                                              'password': PASSWORD, 'agree': True, 'languages': ['en']}, headers=ip)
    assert r.status_code == 200, r.text
    client.post('/api/auth/logout')
    client.cookies.clear()
    return username, phone


def signin(client, ident, password=PASSWORD):
    client.cookies.clear()   # a different device has none of the laptop's cookies
    return client.post('/api/auth/signin', json={'identifier': ident, 'password': password})


def test_the_phone_signs_in_with_username_or_number_and_the_laptop_stays_signed_in(client, account):
    username, phone = account
    laptop = signin(client, username)
    assert laptop.status_code == 200
    laptop_cookies = dict(client.cookies)
    phone_by_number = signin(client, phone)
    assert phone_by_number.status_code == 200 and phone_by_number.json()['user']['username'] == username
    assert client.get('/api/auth/me').json()['user']['username'] == username          # the phone's own session works
    client.cookies.clear()
    client.cookies.update(laptop_cookies)
    assert client.get('/api/auth/me').json()['user']['username'] == username          # and the laptop was not signed out


def username_variants(u):
    return [u.upper(), f'  {u}  ', f'@{u}', u.replace('s', '\uff53'), u + '\u200b', '\u200b' + u, u.title()]    # Caps, spaces, @, full-width s, zero-width space


def number_variants(p):
    dev = p.translate(str.maketrans('0123456789', '०१२३४५६७८९'))
    tel = p.translate(str.maketrans('0123456789', '౦౧౨౩౪౫౬౭౮౯'))
    return [f'{p[:5]} {p[5:]}', f'+91 {p[:5]}-{p[5:]}', f'+91{p}', f'91{p}', f'0{p}', f'0 {p[:5]} {p[5:]}', f'({p[:5]}) {p[5:]}', f'{p} ', dev, tel]


def test_username_typed_the_way_phone_keyboards_type_it(client, account):
    username, _ = account
    for ident in username_variants(username):
        r = signin(client, ident)
        assert r.status_code == 200, (ident, r.text)


def test_number_typed_with_spaces_prefix_or_native_digits(client, account):
    _, phone = account
    for ident in number_variants(phone):
        r = signin(client, ident)
        assert r.status_code == 200, (ident, r.text)


def test_a_space_the_keyboard_added_to_the_password_is_forgiven_but_case_is_not(client, account):
    username, _ = account
    assert signin(client, username, PASSWORD + ' ').status_code == 200
    assert signin(client, username, ' ' + PASSWORD).status_code == 200
    assert signin(client, username, PASSWORD.replace('M', '\uff2d')).status_code == 200      # full-width M
    wrong = signin(client, username, PASSWORD.lower())
    assert wrong.status_code == 401 and wrong.json()['error'] == 'wrong_password'


def test_a_password_set_on_the_phone_with_a_keyboard_added_space_works_on_the_laptop(client):
    _n[0] += 1
    k = os.getpid() * 100 + 50 + _n[0]
    phone, ip = f'8{k % 10**9:09d}', {'x-forwarded-for': f'10.32.{k % 250}.9'}
    code = client.post('/api/auth/otp/request', json={'phone': phone, 'purpose': 'signup'}, headers=ip).json()['devCode']
    assert client.post('/api/auth/signup', json={'name': 'Space Pw', 'shopName': 'Space Stores', 'phone': phone, 'code': code, 'username': f'spacepw{k}',
                                                 'password': 'has a space ', 'agree': True, 'languages': ['en']}, headers=ip).status_code == 200   # keyboard added the end space
    assert signin(client, f'spacepw{k}', 'has a space').status_code == 200       # laptop: typed without it
    assert signin(client, f'spacepw{k}', 'has a space ').status_code == 200      # phone: typed with it again


def test_an_older_password_that_really_has_an_end_space_still_works_exactly_as_typed():
    import asyncio

    from db import auth as A
    stored = A.hash_password('old pw with space ')
    assert asyncio.run(A.password_ok('old pw with space ', stored)) is True
    assert asyncio.run(A.password_ok('old pw with space', stored)) is False       # we never invent a space, only drop an extra one
    assert A.new_password('  abc12345 \u200b') == 'abc12345'


def test_guessing_still_locks_after_five_and_the_forgiving_checks_do_not_count_extra(client, account):
    username, _ = account
    left = [signin(client, username, f'wrong{i} ').json().get('attemptsLeft') for i in range(5)]
    assert left == [4, 3, 2, 1, 0]                                   # one try used per attempt, even though the check tried a few spellings
    locked = signin(client, username)                                 # the RIGHT password, but the account is locked for a while
    assert locked.status_code == 429 and locked.json()['error'] == 'too_many_attempts' and locked.json()['canUseOtp'] is True


def test_an_account_that_is_not_on_this_server_answers_bad_credentials(client):
    r = signin(client, 'nobody_here_at_all')
    assert r.status_code == 401 and r.json()['error'] == 'bad_credentials'      # the page words this as "no account on THIS server ({host})"
    assert signin(client, '9000000099').json()['error'] == 'bad_credentials'


# ---- where the database lives --------------------------------------------------------------------------------------------------------------

def test_the_default_database_file_is_the_same_wherever_the_app_is_started(monkeypatch, tmp_path):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.chdir(tmp_path)
    a = engine._settings()[0].database
    other = tmp_path / 'some other folder'
    other.mkdir()
    monkeypatch.chdir(other)
    b = engine._settings()[0].database
    assert a == b == str(engine.BASE / 'dues_desk.db') and os.path.isabs(a)


def test_another_database_file_with_accounts_is_found_and_reported(monkeypatch, tmp_path):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    stray = tmp_path / 'dues_desk.db'
    con = sqlite3.connect(stray)
    con.execute('create table users (id integer, username text)')
    con.execute("insert into users values (1, 'sai_kumar')")
    con.commit()
    con.close()
    monkeypatch.chdir(tmp_path)
    found = engine.stray_databases()
    assert [(str(p), n) for p, n in found] == [(str(stray.resolve()), 1)]
    empty = tmp_path / 'sub'
    empty.mkdir()
    monkeypatch.chdir(empty)
    assert engine.stray_databases() == []                              # nothing to warn about in a folder without a database


def test_describe_never_shows_a_password(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql://dues:SuperSecret@db.example.com:5432/dues_desk')
    d = engine.describe()
    assert 'SuperSecret' not in d and 'db.example.com:5432/dues_desk' in d

"""Redis one-time-code store (db/otp_store.py). Needs a Redis: TEST_REDIS_URL (default redis://127.0.0.1:6379/15, a throw-away database
that is emptied before every test). Without a reachable Redis these tests are skipped, so the rest of the suite still runs on a laptop.

    docker run -d -p 6379:6379 redis:7-alpine      then      pytest tests/test_otp_store.py
"""
import asyncio
import os
import time

import pytest  # type: ignore

from db import otp_store as O

URL = os.getenv('TEST_REDIS_URL') or 'redis://127.0.0.1:6379/15'


def _redis_up():
    import redis  # type: ignore
    try:
        return redis.Redis.from_url(URL, socket_connect_timeout=1).ping()
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _redis_up(), reason=f'no Redis at {URL}')


@pytest.fixture(autouse=True)
def fresh_redis(monkeypatch):
    import redis  # type: ignore
    monkeypatch.setenv('REDIS_URL', URL)
    monkeypatch.setattr(O, 'PREFIX', 'ddtest')
    r = redis.Redis.from_url(URL)
    r.flushdb()
    yield r
    r.flushdb()


def run(coro_fn):
    """One event loop per test; the module's Redis client belongs to that loop, so close it before the loop ends."""
    async def wrapper():
        try:
            return await coro_fn()
        finally:
            await O.close()
    return asyncio.run(wrapper())


PHONE = '+919876543210'


async def _issue(phone=PHONE, purpose='login', ip='1.2.3.4', h='hash-a', ttl=600):
    await O.issue(phone, purpose, ip, h, ttl)


def test_right_code_works_once_and_replay_is_refused():
    async def go():
        await _issue()
        first = await O.verify(PHONE, 'login', 'hash-a', 5)
        again = await O.verify(PHONE, 'login', 'hash-a', 5)
        return first, again
    first, again = run(go)
    assert first == (None, 0) and again == ('code_expired', 0)


def test_wrong_guesses_count_down_and_five_lock_the_code_even_for_the_right_one():
    async def go():
        await _issue()
        wrong = [await O.verify(PHONE, 'login', f'bad{i}', 5) for i in range(6)]
        right = await O.verify(PHONE, 'login', 'hash-a', 5)
        return wrong, right
    wrong, right = run(go)
    assert wrong[:5] == [('wrong_code', 4), ('wrong_code', 3), ('wrong_code', 2), ('wrong_code', 1), ('wrong_code', 0)]
    assert wrong[5] == ('too_many_attempts', 0) and right == ('too_many_attempts', 0)


def test_twenty_simultaneous_verifies_of_the_right_code_let_exactly_one_through():
    async def go():
        await _issue()
        return await asyncio.gather(*[O.verify(PHONE, 'login', 'hash-a', 5) for _ in range(20)])
    out = run(go)
    assert sum(1 for e, _ in out if e is None) == 1
    assert all(e in (None, 'code_expired') for e, _ in out)


def test_twenty_simultaneous_wrong_guesses_are_counted_exactly_five_times():
    async def go():
        await _issue()
        return await asyncio.gather(*[O.verify(PHONE, 'login', f'bad{i}', 5) for i in range(20)])
    out = run(go)
    assert sum(1 for e, _ in out if e == 'wrong_code') == 5
    assert sum(1 for e, _ in out if e == 'too_many_attempts') == 15


def test_ten_simultaneous_requests_for_one_phone_send_exactly_three():
    async def go():
        res = await asyncio.gather(*[O.issue(PHONE, 'login', f'9.9.9.{i}', f'h{i}', 600) for i in range(10)], return_exceptions=True)
        return res
    res = run(go)
    limited = [r for r in res if isinstance(r, O.RateLimited)]
    assert sum(1 for r in res if r is None) == 3 and len(limited) == 7
    assert all(1 <= r.retry_after <= 600 and r.which == 'phone' for r in limited)


def test_twenty_five_simultaneous_requests_from_one_ip_send_exactly_twenty():
    async def go():
        return await asyncio.gather(*[O.issue(f'+9198000{i:05d}', 'signup', '7.7.7.7', f'h{i}', 600) for i in range(25)], return_exceptions=True)
    res = run(go)
    assert sum(1 for r in res if r is None) == 20
    assert all(r.which == 'ip' for r in res if isinstance(r, O.RateLimited))


def test_a_blocked_request_does_not_use_up_the_other_limits():
    """The IP limit refuses the 21st request; that refusal must not have been counted against the phone either."""
    async def go():
        for i in range(20):
            await O.issue(f'+9197000{i:05d}', 'signup', '8.8.8.8', 'h', 600)
        with pytest.raises(O.RateLimited):
            await O.issue(PHONE, 'login', '8.8.8.8', 'h', 600)
        for i in range(3):  # the phone still has its whole allowance from another IP
            await O.issue(PHONE, 'login', f'5.5.5.{i}', 'h', 600)
    run(go)


def test_a_new_code_kills_the_old_one_and_purposes_do_not_mix():
    async def go():
        await O.issue(PHONE, 'login', '1.1.1.1', 'old', 600)
        await O.issue(PHONE, 'login', '1.1.1.1', 'new', 600)
        await O.issue(PHONE, 'reset', '1.1.1.1', 'rst', 600)
        return (await O.verify(PHONE, 'login', 'old', 5), await O.verify(PHONE, 'signup', 'new', 5),
                await O.verify(PHONE, 'login', 'rst', 5), await O.verify(PHONE, 'login', 'new', 5), await O.verify(PHONE, 'reset', 'rst', 5))
    old, wrong_purpose, cross, good, reset = run(go)
    assert old == ('wrong_code', 4) and wrong_purpose == ('code_expired', 0) and cross == ('wrong_code', 3)
    assert good == (None, 0) and reset == (None, 0)


def test_a_code_expires_by_itself():
    async def go():
        await _issue(ttl=1)
        await asyncio.sleep(1.3)
        return await O.verify(PHONE, 'login', 'hash-a', 5)
    assert run(go) == ('code_expired', 0)


def test_the_rate_limit_window_slides(monkeypatch):
    monkeypatch.setattr(O, 'SHORT_WINDOW', 2)

    async def go():
        for i in range(3):
            await O.issue(PHONE, 'login', f'4.4.4.{i}', 'h', 600)
        with pytest.raises(O.RateLimited) as e:
            await O.issue(PHONE, 'login', '4.4.4.9', 'h', 600)
        await asyncio.sleep(2.2)
        await O.issue(PHONE, 'login', '4.4.4.9', 'h', 600)  # allowed again
        return e.value.retry_after
    assert 1 <= run(go) <= 2


def test_every_key_expires_and_no_plain_code_is_stored(fresh_redis):
    async def go():
        await O.issue(PHONE, 'login', '3.3.3.3', 'only-a-hash', 600)
    run(go)
    keys = fresh_redis.keys('ddtest:*')
    assert len(keys) == 3
    assert all(fresh_redis.ttl(k) > 0 for k in keys)
    assert fresh_redis.hget('ddtest:otp:login:' + PHONE, 'h') == b'only-a-hash'


def test_redis_down_raises_otp_unavailable_quickly(monkeypatch):
    monkeypatch.setenv('REDIS_URL', 'redis://127.0.0.1:1/0')

    async def go():
        t = time.perf_counter()
        with pytest.raises(O.OtpUnavailable):
            await O.issue(PHONE, 'login', '1.1.1.1', 'h', 600)
        with pytest.raises(O.OtpUnavailable):
            await O.verify(PHONE, 'login', 'h', 5)
        assert await O.start() is False  # start-up never raises
        return time.perf_counter() - t
    assert run(go) < 8


# ---- through the real HTTP routes -------------------------------------------------------------------------------------------------------

@pytest.fixture()
def redis_client(app_module, monkeypatch, fresh_redis):
    from fastapi.testclient import TestClient  # type: ignore
    monkeypatch.setenv('REDIS_URL', URL)
    with TestClient(app_module.app) as c:
        yield c


def test_sign_up_log_in_and_wrong_codes_over_http_with_redis(redis_client):
    from conftest import login
    c = redis_client
    user = login(c)  # sign-up with a Redis code
    c.post('/api/auth/logout')
    phone = user['phone']
    ip = {'x-forwarded-for': '10.77.0.1'}
    code = c.post('/api/auth/otp/request', json={'phone': phone, 'purpose': 'login'}, headers=ip).json()['devCode']
    bad = c.post('/api/auth/otp/verify', json={'phone': phone, 'code': f'{(int(code) + 1) % 10**6:06d}'}, headers=ip)
    assert bad.status_code == 400 and bad.json() == {'error': 'wrong_code', 'attemptsLeft': 4}
    ok = c.post('/api/auth/otp/verify', json={'phone': phone, 'code': code}, headers=ip)
    assert ok.status_code == 200 and ok.json()['user']['id'] == user['id']
    assert c.get('/api/auth/me').json()['user']['id'] == user['id']
    again = c.post('/api/auth/otp/verify', json={'phone': phone, 'code': code}, headers=ip)
    assert again.status_code == 400 and again.json()['error'] == 'code_expired'


def test_over_the_limit_answers_429_with_retry_after_and_redis_outage_answers_503(redis_client, monkeypatch):
    c, ip = redis_client, {'x-forwarded-for': '10.77.0.2'}
    codes = [c.post('/api/auth/otp/request', json={'phone': '9199990001', 'purpose': 'signup'}, headers=ip) for _ in range(4)]
    assert [r.status_code for r in codes] == [200, 200, 200, 429]
    assert codes[3].json()['error'] == 'too_many_requests' and 1 <= codes[3].json()['retryAfter'] <= 600
    monkeypatch.setenv('REDIS_URL', 'redis://127.0.0.1:1/0')  # Redis "goes away"
    asyncio.run(O.close())
    down = c.post('/api/auth/otp/request', json={'phone': '9199990002', 'purpose': 'signup'}, headers={'x-forwarded-for': '10.77.0.3'})
    assert down.status_code == 503 and down.json()['error'] == 'otp_unavailable'
    assert c.get('/api/auth/me').status_code == 200  # the rest of the app is untouched
    h = c.get('/healthz').json()
    assert h['ok'] is True and h['redis'] == 'down'

#!/usr/bin/env python3
"""20-agent OTP login test for Dues Desk. Runs against a LIVE server (so every uvicorn worker is really in play).

    # terminal 1: the app, several workers, codes echoed in the response (development only!)
    DEV_OTP_ECHO=1 APP_ENV=development AUTH_MODE=required TRUST_PROXY=1 uvicorn app:app --port 3000 --workers 4
    # terminal 2:
    python scripts/load_test_otp.py --base http://127.0.0.1:3000 --agents 20

Each "agent" is an independent client with its own cookie jar, phone number and IP (sent as X-Forwarded-For, so the server
needs TRUST_PROXY=1). The tests are:

  T1  20 agents sign up with an OTP, then ALL log in with an OTP at the same moment; each must land in its OWN account
  T2  one code, 20 simultaneous verify calls            -> exactly 1 may succeed (a code is single-use)
  T3  20 simultaneous wrong guesses on one code         -> at most 5 guesses may be counted, then the right code is locked out
  T4  10 simultaneous code requests for one phone       -> at most 3 may be sent (limit: 3 per 10 minutes)
  T5  25 simultaneous code requests from ONE IP         -> at most 20 may be sent (limit: 20 per hour)
  T6  two wrong codes, then the right one               -> login works, attemptsLeft counts down 4, 3
  T7  the used code is sent again                       -> refused
  T8  login code used for a password reset              -> refused (a code only works for the purpose it was sent for)

Exit code 0 = everything passed, 1 = something failed.
"""
import argparse
import asyncio
import collections
import json
import random
import statistics
import sys
import time

import httpx  # type: ignore

RUN = random.randint(1, 240)
_used_phones = set()


def new_phone():
    while True:
        ph = f'{random.choice("6789")}{random.randint(0, 999_999_999):09d}'
        if ph not in _used_phones:
            _used_phones.add(ph)
            return ph


class Agent:
    def __init__(self, base, name, ip=None):
        self.name = name
        self.phone = new_phone()
        self.ip = ip or f'10.{RUN}.{random.randint(0, 250)}.{random.randint(1, 250)}'
        self.http = httpx.AsyncClient(base_url=base, timeout=30, headers={'x-forwarded-for': self.ip})
        self.user_id = None
        self.password = 'loadtest-pass-1'
        self.username = 'lt_' + self.phone[-7:] + str(random.randint(10, 99))
        self.lat = {}

    async def call(self, label, method, url, **kw):
        t = time.perf_counter()
        try:
            r = await self.http.request(method, url, **kw)
        except Exception as e:  # network errors count as a failed call, not a crash
            self.lat.setdefault(label, []).append((time.perf_counter() - t) * 1000)
            return httpx.Response(599, json={'error': f'client_exception:{type(e).__name__}'})
        self.lat.setdefault(label, []).append((time.perf_counter() - t) * 1000)
        return r

    def request_otp(self, purpose='login', phone=None):
        return self.call('otp_request', 'POST', '/api/auth/otp/request', json={'phone': phone or self.phone, 'purpose': purpose})

    def verify(self, code, phone=None, purpose='login', ident=None):
        body = {'code': code, 'purpose': purpose}
        body['identifier' if ident else 'phone'] = ident or phone or self.phone
        return self.call('otp_verify', 'POST', '/api/auth/otp/verify', json=body)

    async def sign_up(self):
        r = await self.request_otp('signup')
        code = r.json().get('devCode')
        if r.status_code != 200 or not code:
            return False, f'otp_request {r.status_code} {r.text[:120]}'
        r = await self.call('signup', 'POST', '/api/auth/signup', json={
            'name': f'Agent {self.name}', 'shopName': 'Load Test Stores', 'phone': self.phone, 'code': code, 'username': self.username,
            'password': self.password, 'agree': True, 'languages': ['en']})
        if r.status_code != 200:
            return False, f'signup {r.status_code} {r.text[:120]}'
        self.user_id = r.json()['user']['id']
        return True, ''

    async def close(self):
        await self.http.aclose()


async def gate_all(coros):
    """Start every coroutine at (almost) the same instant."""
    go = asyncio.Event()

    async def wrapped(c):
        await go.wait()
        return await c

    tasks = [asyncio.create_task(wrapped(c)) for c in coros]
    await asyncio.sleep(0.2)
    go.set()
    return await asyncio.gather(*tasks)


def tally(responses):
    """{'200': 3, '429 too_many_requests': 7}: what the server really answered."""
    c = collections.Counter(f"{r.status_code} {r.json().get('error', '') if r.headers.get('content-type', '').startswith('application/json') else ''}".strip() for r in responses)
    return dict(c)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else 0.0


RESULTS = []


def record(name, ok, detail):
    RESULTS.append({'test': name, 'passed': bool(ok), 'detail': detail})
    print(f'  [{"PASS" if ok else "FAIL"}] {name}: {detail}', flush=True)


async def main(a):
    base = a.base.rstrip('/')
    async with httpx.AsyncClient(base_url=base, timeout=10) as c:
        h = await c.get('/healthz')
        if h.status_code != 200:
            sys.exit(f'server not healthy: {h.status_code} {h.text}')

    n = a.agents
    agents = [Agent(base, f'{i:02d}') for i in range(n)]
    lab = [Agent(base, f'lab{i}') for i in range(5)]  # extra accounts for the contention tests (each keeps its own 3-per-10-min allowance)
    everyone = agents + lab
    try:
        print(f'\n== setup: {len(everyone)} accounts created with an OTP (sign-up) ==', flush=True)
        t = time.perf_counter()
        res = await gate_all([x.sign_up() for x in everyone])
        bad = [(x.name, why) for x, (ok, why) in zip(everyone, res) if not ok]
        print(f'  {len(everyone) - len(bad)}/{len(everyone)} signed up in {time.perf_counter() - t:.2f}s', flush=True)
        if bad:
            print('  setup problems:', bad[:5], flush=True)
        for x in everyone:
            x.http.cookies.clear()

        print('\n== T1: all agents log in with an OTP at the same moment ==', flush=True)

        async def login_flow(x):
            r1 = await x.request_otp('login')
            code = r1.json().get('devCode')
            if r1.status_code != 200 or not code:
                return False, f'request {r1.status_code} {r1.json().get("error")}'
            r2 = await x.verify(code)
            if r2.status_code != 200:
                return False, f'verify {r2.status_code} {r2.json().get("error")}'
            r3 = await x.call('me', 'GET', '/api/auth/me')
            got = (r3.json().get('user') or {}).get('id')
            if got != x.user_id:
                return False, f'logged into the WRONG account ({got} != {x.user_id})'
            return True, ''

        t = time.perf_counter()
        res = await gate_all([login_flow(x) for x in agents])
        wall = time.perf_counter() - t
        okn = sum(1 for ok, _ in res if ok)
        why = sorted({w for ok, w in res if not ok})
        lat_req = [v for x in agents for v in x.lat.get('otp_request', [])[-1:]]
        lat_ver = [v for x in agents for v in x.lat.get('otp_verify', [])[-1:]]
        record(f'T1 {n} concurrent OTP logins', okn == n,
               f'{okn}/{n} logged in, wall {wall:.2f}s, request p50/p95 {pct(lat_req, .5):.0f}/{pct(lat_req, .95):.0f} ms, '
               f'verify p50/p95 {pct(lat_ver, .5):.0f}/{pct(lat_ver, .95):.0f} ms' + (f', problems: {why[:3]}' if why else ''))

        # ---- T2 single use under a race
        lab0 = lab[0]
        r = await lab0.request_otp('login')
        code = r.json().get('devCode')
        racers = [Agent(base, f'r{i}') for i in range(20)]
        out = await gate_all([x.verify(code, phone=lab0.phone) for x in racers])
        wins = sum(1 for r in out if r.status_code == 200)
        record('T2 one code, 20 simultaneous verifies -> exactly 1 login', wins == 1, f'{wins} of 20 verifies succeeded')
        await asyncio.gather(*[x.close() for x in racers])

        # ---- T3 brute force
        lab1 = lab[1]
        r = await lab1.request_otp('login')
        code = r.json().get('devCode')
        guesses = [f'{(int(code) + k + 1) % 10**6:06d}' for k in range(20)]
        racers = [Agent(base, f'g{i}') for i in range(20)]
        out = await gate_all([x.verify(g, phone=lab1.phone) for x, g in zip(racers, guesses)])
        counted = sum(1 for r in out if r.json().get('error') == 'wrong_code')
        late = await lab1.verify(code)  # the RIGHT code, after the guessing: must be locked out
        record('T3 20 simultaneous wrong guesses -> <=5 counted, then locked', counted <= 5 and late.status_code != 200,
               f'{counted} guesses were counted as wrong_code (limit 5); right code afterwards -> HTTP {late.status_code} {late.json().get("error")}')
        await asyncio.gather(*[x.close() for x in racers])

        # ---- T4 per-phone request limit
        racer = Agent(base, 'p4', ip=None)
        target = new_phone()
        racers = [Agent(base, f'q{i}') for i in range(10)]
        out = await gate_all([x.request_otp('signup', phone=target) for x in racers])
        sent = sum(1 for r in out if r.status_code == 200)
        record('T4 10 simultaneous requests for one phone -> <=3 sent', 1 <= sent <= 3, f'{sent} codes were sent (limit 3 per 10 min); answers: {tally(out)}')
        await asyncio.gather(*[x.close() for x in racers], racer.close())

        # ---- T5 per-IP request limit
        same_ip = f'10.{RUN}.250.250'
        racers = [Agent(base, f'i{i}', ip=same_ip) for i in range(25)]
        out = await gate_all([x.request_otp('signup') for x in racers])
        sent = sum(1 for r in out if r.status_code == 200)
        record('T5 25 simultaneous requests from one IP -> <=20 sent', 1 <= sent <= 20, f'{sent} codes were sent (limit 20 per hour per IP); answers: {tally(out)}')
        await asyncio.gather(*[x.close() for x in racers])

        # ---- T6 + T7 wrong, wrong, right, replay
        lab2 = lab[2]
        lab2.http.cookies.clear()
        r = await lab2.request_otp('login')
        code = r.json().get('devCode')
        w1 = await lab2.verify(f'{(int(code) + 1) % 10**6:06d}')
        w2 = await lab2.verify(f'{(int(code) + 2) % 10**6:06d}')
        good = await lab2.verify(code)
        left = (w1.json().get('attemptsLeft'), w2.json().get('attemptsLeft'))
        record('T6 two wrong codes then the right one', good.status_code == 200 and left == (4, 3),
               f'attemptsLeft after each wrong guess = {left}, right code -> HTTP {good.status_code}')
        lab2.http.cookies.clear()
        again = await lab2.verify(code)
        record('T7 used code sent again is refused', again.status_code == 400 and again.json().get('error') == 'code_expired',
               f'HTTP {again.status_code} {again.json().get("error")}')

        # ---- T8 purpose binding
        lab3 = lab[3]
        r = await lab3.request_otp('login')
        code = r.json().get('devCode')
        cross = await lab3.verify(code, purpose='reset', ident=lab3.username)
        record('T8 login code cannot reset a password', cross.status_code != 200, f'HTTP {cross.status_code} {cross.json().get("error")}')
    finally:
        await asyncio.gather(*[x.close() for x in everyone])

    allp = [v for x in everyone for v in x.lat.get('otp_request', [])]
    print(f'\n  all OTP requests: n={len(allp)} p50={pct(allp, .5):.0f} ms  p95={pct(allp, .95):.0f} ms  max={max(allp):.0f} ms')
    failed = [r for r in RESULTS if not r['passed']]
    print(f'\nRESULT: {len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed', '\n')
    if a.report:
        with open(a.report, 'w') as f:
            json.dump({'base': base, 'agents': n, 'results': RESULTS}, f, indent=2)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:3000')
    ap.add_argument('--agents', type=int, default=20)
    ap.add_argument('--report', default='')
    asyncio.run(main(ap.parse_args()))

"""Activity, Manage, Program, Account and Reports pages for the Dues Desk dashboard.

register(app, get_session) adds /api/settings, /api/activity, /api/program, /api/account and /api/reports.
Like dashboard_extras.py everything is derived from (or stored next to) the dues in the in-memory session, so nothing here
invents numbers: an empty account shows zeros, a new paid invoice shows up in Activity, Program points and Reports at once.

  Activity - one row per invoice (issued or paid) and one per reminder you sent
  Manage   - where buyers pay (UPI id, bank accounts), reminder switches, monthly collection target
  Program  - points earned from what you really do (add dues, send reminders, collect), tiers and challenges
  Account  - profile, bank accounts, safety switches, this device, usage limits
  Reports  - billed vs collected over a week / month / year, outstanding by buyer, printable statements
"""
import base64
import re
import uuid
from datetime import date, datetime, timedelta

from fastapi import File, Form, Request, UploadFile           #type: ignore 
from fastapi.responses import Response
from fastapi.responses import JSONResponse      #type: ignore 

import dashboard_extras as dx
from whatsapp import normalize as wa_normalize, wa    

TIERS = (('silver', 0, 1), ('gold', 500, 2), ('platinum', 1500, 3))   # name, points needed, challenges you can run at once
POINTS = {'added': 5, 'reminder': 10, 'ontime': 100, 'recovered': 150}
CHALLENGES = {                       # goal = how many, reward = points, days = time allowed (None = no end)
    'remind5': {'counter': 'reminder', 'goal': 5, 'reward': 100, 'days': 7},
    'recover': {'counter': 'recovered', 'goal': 1, 'reward': 150, 'days': 30},
    'add3': {'counter': 'added', 'goal': 3, 'reward': 60, 'days': None},
}
LIVE_CHANNELS = {'chat', 'alerts'}   # the others only store your preference until a provider (WhatsApp, SMS...) is connected
MAX_BANKS = 6


def _fail(code, status=400):
    return JSONResponse({'error': code}, status_code=status)


def _iso(dt):
    return dt.isoformat(timespec='seconds')


def _records(s):
    w = dx._prepare(s)
    return list(s['dues']) + list(w['paid'])


def _reminders(s):
    """Every reminder you sent: (iso time, buyer name, message)."""
    out = [(m['at'], c['name'], m) for c in dx._ws(s)['chats'].values() for m in c['messages'] if m.get('kind') == 'reminder']
    return sorted(out, key=lambda x: x[0])


def _pct(now, before):
    return round((now - before) / before * 100) if before else None   # no invented growth: None when there is nothing to compare with


# ---------- settings (Manage + Account) ----------
def _bank_view(b):
    return {'id': b['id'], 'bank': b['bank'], 'holder': b['holder'], 'last4': b['number'][-4:], 'ifsc': b['ifsc'], 'primary': b['primary']}


def _collected_month(s):
    m = date.today().isoformat()[:7]
    return round(sum(d['amount'] for d in dx._ws(s)['paid'] if d['paid_at'].isoformat()[:7] == m), 2)


def _settings_view(s):
    st = dx._settings(s)
    return {'profile': st['profile'], 'upi': st['upi'], 'qr': (st.get('qr') or {}).get('v', ''), 'banks': [_bank_view(b) for b in st['banks']], 'paused': st['paused'],
            'target': st['target'], 'controls': st['controls'], 'channels': st['channels'], 'safety': st['safety'],
            'live': sorted(LIVE_CHANNELS | ({'whatsapp'} if wa.enabled else set())), 'whatsappMode': wa.mode, 'collectedMonth': _collected_month(s)}


def payments(s):
    """The 'where buyers pay you' block of the dashboard (dashboard.build(payments=...))."""
    st = dx._settings(s)
    primary = next((b for b in st['banks'] if b['primary']), None)
    upi = {'status': 'active', 'id': st['upi']} if st['upi'] else {'status': 'missing'}
    bank = {'status': 'active', 'id': f"{primary['bank']} ••{primary['number'][-4:]}"} if primary else {'status': 'missing'}
    qr = {'status': 'active', 'id': 'PhonePe / UPI'} if st.get('qr') else {'status': 'missing'}
    return {'upi': upi, 'bank': bank, 'qr': qr, 'ready': sum(1 for x in (upi, bank, qr) if x['status'] == 'active')}


def _clean(v, n):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


# ---------- activity ----------
def _activity(s):
    today, rows = date.today(), []
    for d in _records(s):
        paid_at, due = d.get('paid_at'), d['date'].date()
        rows.append({'id': d['inv'], 'kind': 'payment' if paid_at else 'invoice', 'buyer': d['buyer'], 'amount': round(d['amount'], 2),
                     'status': 'paid' if paid_at else 'overdue' if due < today else 'pending',
                     'at': _iso(paid_at or d['created']), 'sample': bool(d.get('sample')), 'invoice': d['id'], 'thread': dx._thread_id(d['buyer'])})
    for n, (at, name, m) in enumerate(_reminders(s), 1):
        rows.append({'id': f'RMD-{n:03d}', 'kind': 'reminder', 'buyer': name, 'amount': m.get('amount'), 'status': 'done', 'at': at,
                     'sample': False, 'invoice': m.get('invoice'), 'thread': dx._thread_id(name)})
    rows.sort(key=lambda r: r['at'], reverse=True)
    month, prev = today.isoformat()[:7], (today.replace(day=1) - timedelta(days=1)).isoformat()[:7]
    count = lambda m: sum(1 for r in rows if r['at'][:7] == m and not r['sample'])   # sample dues have made-up dates: never used for a trend
    got = lambda m: round(sum(r['amount'] for r in rows if r['kind'] == 'payment' and r['at'][:7] == m), 2)
    open_ = [r for r in rows if r['kind'] == 'invoice']
    late = [r for r in open_ if r['status'] == 'overdue']
    stats = {'count': {'value': len(rows), 'month': count(month), 'change': _pct(count(month), count(prev))},
             'collected': {'value': got(month), 'change': _pct(got(month), got(prev))},
             'overdue': {'value': round(sum(r['amount'] for r in late), 2), 'count': len(late)},
             'awaiting': {'count': len(open_), 'value': round(sum(r['amount'] for r in open_), 2)}}
    return {'today': today.isoformat(), 'rows': rows, 'stats': stats, 'feed': rows[:8]}


# ---------- program ----------
def _program(s):
    w, now = dx._prepare(s), datetime.now()
    prog = w.setdefault('prog', {})
    ev = []                                                    # (iso time, kind, buyer, points)
    for d in _records(s):
        if not d.get('sample'):
            ev.append((_iso(d['created']), 'added', d['buyer'], POINTS['added']))
        if d.get('paid_at'):
            late = d['paid_at'].date() > d['date'].date()
            ev.append((_iso(d['paid_at']), 'recovered' if late else 'ontime', d['buyer'], POINTS['recovered' if late else 'ontime']))
    ev += [(at, 'reminder', name, POINTS['reminder']) for at, name, _ in _reminders(s)]

    challenges, bonus = [], []
    for cid, spec in CHALLENGES.items():
        p, state, done, end = prog.get(cid), 'idle', 0, None
        if p:
            start = datetime.fromisoformat(p['at'])
            end = start + timedelta(days=spec['days']) if spec['days'] else None
            done = sum(1 for e in ev if e[1] == spec['counter'] and e[0] >= p['at'])
            if p.get('done_at'):
                state = 'done'
            elif done >= spec['goal']:
                p['done_at'] = _iso(now); state = 'done'
            elif end and now > end:
                state = 'expired'
            else:
                state = 'active'
            if state == 'done':
                bonus.append((p['done_at'], 'challenge', cid, spec['reward']))
        challenges.append({'id': cid, 'state': state, 'progress': min(done, spec['goal']), 'goal': spec['goal'], 'reward': spec['reward'], 'days': spec['days'],
                           'ends': _iso(end).split('T')[0] if end else None})

    total = sum(e[3] for e in ev) + sum(b[3] for b in bonus)
    tier = max((t for t in TIERS if total >= t[1]), key=lambda t: t[1])
    nxt = next((t for t in TIERS if t[1] > total), None)
    history = sorted(ev + bonus, key=lambda e: e[0], reverse=True)[:10]
    return {'points': total, 'tier': tier[0], 'slots': tier[2], 'used': sum(1 for c in challenges if c['state'] == 'active'),
            'next': {'tier': nxt[0], 'at': nxt[1], 'left': nxt[1] - total} if nxt else None,
            'tiers': [{'id': t[0], 'at': t[1], 'slots': t[2]} for t in TIERS], 'since': w['since'], 'challenges': challenges,
            'rules': POINTS, 'history': [{'at': e[0], 'kind': e[1], 'who': e[2], 'points': e[3]} for e in history]}


# ---------- account ----------
def _device(ua):
    ua = ua or ''
    browser = 'Edge' if 'Edg/' in ua else 'Chrome' if 'Chrome/' in ua else 'Firefox' if 'Firefox/' in ua else 'Safari' if 'Safari/' in ua else 'Browser'
    system = ('iPhone' if 'iPhone' in ua else 'iPad' if 'iPad' in ua else 'Android' if 'Android' in ua else 'Windows' if 'Windows' in ua
              else 'Mac' if 'Mac OS' in ua else 'Linux' if 'Linux' in ua else '')
    return {'browser': browser, 'system': system}


def _account(s, ua):
    w = dx._ws(s)
    pr = _program(s)
    return {'settings': _settings_view(s), 'tier': pr['tier'], 'points': pr['points'], 'since': w['since'], 'device': _device(ua),
            'usage': {'events': {'used': len(w['events']), 'max': dx.MAX_EVENTS}, 'files': {'used': len(w['files']), 'max': dx.MAX_FILES},
                      'bytes': {'used': sum(len(f['data']) for f in w['files'].values()), 'max': dx.MAX_FILES * dx.MAX_FILE}}}


# ---------- reports ----------
def _issued(d):
    return min(d['created'], d['date']).date()


def _span(rng, today):
    if rng == 'week':
        a = today - timedelta(days=6); return a, today, a - timedelta(days=7), a - timedelta(days=1)
    if rng == 'year':
        return date(today.year, 1, 1), date(today.year, 12, 31), date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    a = today.replace(day=1)
    nxt = (a + timedelta(days=32)).replace(day=1)
    pb = a - timedelta(days=1)
    return a, nxt - timedelta(days=1), pb.replace(day=1), pb


def _reports(s, rng):
    recs, today = _records(s), date.today()
    rng = rng if rng in ('week', 'month', 'year') else 'month'
    a, b, pa, pb = _span(rng, today)
    billed = lambda x, y, real=False: round(sum(d['amount'] for d in recs if x <= _issued(d) <= y and not (real and d.get('sample'))), 2)
    got = lambda x, y: round(sum(d['amount'] for d in recs if d.get('paid_at') and x <= d['paid_at'].date() <= y), 2)

    if rng == 'year':
        keys = [f'{a.year}-{m:02d}' for m in range(1, 13)]
        of = lambda dt: dt.isoformat()[:7]
    else:
        keys = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
        of = lambda dt: dt.isoformat()
    series = {k: {'key': k, 'billed': 0.0, 'collected': 0.0} for k in keys}
    for d in recs:
        if a <= _issued(d) <= b: series[of(_issued(d))]['billed'] += d['amount']
        if d.get('paid_at') and a <= d['paid_at'].date() <= b: series[of(d['paid_at'].date())]['collected'] += d['amount']

    issued_in = [d for d in recs if a <= _issued(d) <= b]
    paid_share = sum(d['amount'] for d in issued_in if d.get('paid_at'))
    total_issued = sum(d['amount'] for d in issued_in)
    out = list(s['dues'])
    by = {}
    for d in out: by[d['buyer']] = by.get(d['buyer'], 0) + d['amount']
    top = sorted(by.items(), key=lambda kv: -kv[1])
    parts = [{'buyer': k, 'amount': round(v, 2)} for k, v in top[:4]]
    if len(top) > 4: parts.append({'buyer': None, 'amount': round(sum(v for _, v in top[4:]), 2)})   # None = "Others"
    owed = round(sum(by.values()), 2)
    for p in parts: p['share'] = round(p['amount'] / owed * 100) if owed else 0

    inv = lambda d: dx._invoice(d, today)
    months = sorted({_issued(d).isoformat()[:7] for d in recs}, reverse=True)[:2]
    stmts = [{'id': 'm-' + m, 'kind': 'month', 'month': m, 'rows': [_row(inv(d)) for d in sorted(recs, key=lambda d: d['inv']) if _issued(d).isoformat()[:7] == m]} for m in months]
    stmts.append({'id': 'ledger', 'kind': 'ledger', 'rows': [_row(inv(d)) for d in sorted(out, key=lambda d: d['date'])]})
    tax_rows = {}
    for d in recs:
        if d.get('paid_at') and d['paid_at'].year == today.year:
            i = inv(d); m = d['paid_at'].isoformat()[:7]; r = tax_rows.setdefault(m, {'month': m, 'count': 0, 'tax': 0.0, 'total': 0.0})
            r['count'] += 1; r['tax'] += i['tax']; r['total'] += i['total']
    stmts.append({'id': 'tax', 'kind': 'tax', 'year': today.year, 'rows': [{**r, 'tax': round(r['tax'], 2), 'total': round(r['total'], 2)} for _, r in sorted(tax_rows.items())]})
    for st in stmts: st['count'] = len(st['rows']); st['total'] = round(sum(r.get('total', 0) for r in st['rows']), 2)

    return {'today': today.isoformat(), 'range': rng, 'from': a.isoformat(), 'to': b.isoformat(),
            'stats': {'billed': {'value': billed(a, b), 'change': _pct(billed(a, b, True), billed(pa, pb, True))},   # trend from real dues only
                      'collected': {'value': got(a, b), 'change': _pct(got(a, b), got(pa, pb))},
                      'outstanding': {'value': owed, 'count': len(out)},
                      'rate': round(paid_share / total_issued * 100, 1) if total_issued else None},
            'series': [{**v, 'billed': round(v['billed'], 2), 'collected': round(v['collected'], 2)} for v in series.values()],
            'owed': {'total': owed, 'parts': parts}, 'statements': stmts}


def _row(i):
    return {'number': i['number'], 'buyer': i['buyer'], 'issued': i['issued'], 'due': i['due'], 'total': i['total'], 'tax': i['tax'], 'status': i['status']}


# ---------- routes ----------
MAX_QR = 800_000


def register(app, get_session):
    def session(sid):
        return get_session(sid) if isinstance(sid, str) and 0 < len(sid) <= 80 else None

    def with_session(sid, fn):
        s = session(sid)
        return fn(s) if s else _fail('bad_sid')

    @app.get('/api/settings')
    def settings_get(sid: str):
        return with_session(sid, _settings_view)

    @app.post('/api/settings/profile')
    def settings_profile(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        email, phone = _clean(j.get('email'), 80), _clean(j.get('phone'), 20)
        if email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email) or phone and not re.fullmatch(r'\+?[\d ()-]{7,20}', phone):
            return _fail('bad_input')
        phone = wa_normalize(phone)            # your own number, saved as +91 98765 43210; shown to buyers inside reminders
        if phone is None:
            return _fail('bad_input')
        dx._settings(s)['profile'] = {'name': _clean(j.get('name'), 60), 'shop': _clean(j.get('shop'), 60), 'email': email, 'phone': phone, 'location': _clean(j.get('location'), 60)}
        return _settings_view(s)

    @app.post('/api/settings/qr')
    async def settings_qr_upload(sid: str = Form(...), file: UploadFile = File(...)):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        data = await file.read(MAX_QR + 1)
        mime = 'image/png' if data.startswith(b'\x89PNG') else 'image/jpeg' if data.startswith(b'\xff\xd8\xff') else None
        if not mime or len(data) > MAX_QR:
            return _fail('bad_file')
        dx._settings(s)['qr'] = {'mime': mime, 'data': base64.b64encode(data).decode(), 'v': uuid.uuid4().hex[:8]}
        return _settings_view(s)

    @app.get('/api/settings/qr')
    def settings_qr(sid: str):
        s = session(sid)
        qr = dx._settings(s).get('qr') if s else None
        if not qr:
            return _fail('not_found', 404)
        return Response(base64.b64decode(qr['data']), media_type=qr['mime'], headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store'})

    @app.delete('/api/settings/qr')
    def settings_qr_remove(sid: str):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        dx._settings(s).pop('qr', None)
        return _settings_view(s)

    @app.post('/api/settings/payment')
    def settings_payment(j: dict):
        """UPI id and/or one bank account. Empty UPI clears it. The bank part is only used when any of its fields is filled."""
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        st = dx._settings(s)
        upi = _clean(j.get('upi'), 60)
        if upi and not re.fullmatch(r'[A-Za-z0-9._-]{2,50}@[A-Za-z]{2,30}', upi):
            return _fail('bad_upi')
        bank = j.get('bank') or {}
        name, holder, ifsc = _clean(bank.get('bank'), 40), _clean(bank.get('holder'), 60), _clean(bank.get('ifsc'), 11).upper()
        number = re.sub(r'[\s-]', '', str(bank.get('number') or ''))
        if any((name, holder, ifsc, number)):
            if len(name) < 2 or len(holder) < 2 or not re.fullmatch(r'\d{9,18}', number):
                return _fail('bad_bank')
            if not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', ifsc):
                return _fail('bad_ifsc')
            if any(b['number'] == number for b in st['banks']):
                return _fail('exists', 409)
            if len(st['banks']) >= MAX_BANKS:
                return _fail('too_many', 409)
            st['banks'].append({'id': 'k' + uuid.uuid4().hex[:8], 'bank': name, 'holder': holder, 'number': number, 'ifsc': ifsc, 'primary': not st['banks']})
        st['upi'] = upi
        return _settings_view(s)

    @app.post('/api/settings/bank/primary')
    def bank_primary(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        banks = dx._settings(s)['banks']
        if not any(b['id'] == j.get('id') for b in banks):
            return _fail('not_found', 404)
        for b in banks: b['primary'] = b['id'] == j.get('id')
        return _settings_view(s)

    @app.delete('/api/settings/bank/{bid}')
    def bank_delete(bid: str, sid: str):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        st = dx._settings(s)
        if not any(b['id'] == bid for b in st['banks']):
            return _fail('not_found', 404)
        st['banks'] = [b for b in st['banks'] if b['id'] != bid]
        if st['banks'] and not any(b['primary'] for b in st['banks']):
            st['banks'][0]['primary'] = True
        return _settings_view(s)

    @app.get('/api/settings/bank/{bid}/reveal')
    def bank_reveal(bid: str, sid: str):
        s = session(sid)
        b = next((b for b in dx._settings(s)['banks'] if b['id'] == bid), None) if s else None
        return {'number': b['number']} if b else _fail('not_found', 404)

    @app.post('/api/settings/set')
    def settings_set(j: dict):
        """One switch or number: {group: controls|channels|safety, key, value:bool} or {key: paused, value:bool} or {key: target, value:int}."""
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        st, group, key, val = dx._settings(s), j.get('group'), j.get('key'), j.get('value')
        if group in ('controls', 'channels', 'safety') and key in st[group] and isinstance(val, bool):
            st[group][key] = val
        elif group is None and key == 'paused' and isinstance(val, bool):
            st['paused'] = val
        elif group is None and key == 'target' and isinstance(val, (int, float)) and not isinstance(val, bool) and 10000 <= val <= 10_000_000:
            st['target'] = int(val)
        else:
            return _fail('bad_input')
        return _settings_view(s)

    @app.get('/api/activity')
    def activity_get(sid: str):
        return with_session(sid, _activity)

    @app.get('/api/program')
    def program_get(sid: str):
        return with_session(sid, _program)

    @app.post('/api/program/challenge')
    def program_challenge(j: dict):
        s = session(j.get('sid'))
        if not s or j.get('id') not in CHALLENGES:
            return _fail('bad_sid' if not s else 'not_found', 400 if not s else 404)
        pr = _program(s)                       # also marks challenges that are finished
        c = next(c for c in pr['challenges'] if c['id'] == j['id'])
        prog = dx._ws(s)['prog']
        if j.get('active') is False:
            if c['state'] == 'active':
                prog.pop(c['id'], None)
        elif c['state'] in ('idle', 'expired'):
            if pr['used'] >= pr['slots']:
                return _fail('no_slot', 409)   # your tier allows only so many challenges at once
            prog[c['id']] = {'at': _iso(datetime.now()), 'done_at': None}
        return _program(s)

    @app.get('/api/account')
    def account_get(sid: str, request: Request):
        return with_session(sid, lambda s: _account(s, request.headers.get('user-agent')))

    @app.get('/api/reports')
    def reports_get(sid: str, range: str = 'month'):
        return with_session(sid, lambda s: _reports(s, range))

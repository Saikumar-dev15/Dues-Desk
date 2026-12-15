"""Contacts and Goals for the Dues Desk dashboard.

register(app, get_session) adds /api/contacts/* and /api/goals/*.
Like the rest of the dashboard everything lives in the in-memory session (session['ws']): restarting the server resets it.

  Contacts - every buyer you have a due with, plus people / businesses you add yourself.
             The phone number is the buyer's WhatsApp number: it is saved as +91 98765 43210 and is where reminders and chats
             are delivered (see whatsapp.py).
             Request = creates a normal due for that contact (it shows up on the dashboard, Invoices and Calendar).
             Send    = writes "I paid this contact" as an outgoing transfer on your Calendar.
             Dues Desk never moves real money: UPI / bank apps do that. Both actions only keep your records.
  Goals    - personal things you are saving for (laptop, trip, emergency fund ...).
             Add money by hand, or let three auto-save rules fill your goals from invoices you mark as paid
             (a share of each payment, round-ups) and from a small weekly amount.
             Auto-save is worked out when a goals page is opened, from the paid invoices, so nothing runs in the background.
"""
import math
import re
import uuid
from datetime import date, datetime, timedelta

from fastapi.responses import JSONResponse      #type: ignore 

import dashboard_extras as dx
from whatsapp import digits as wa_digits, normalize as wa_normalize, wa

MAX_PEOPLE = 60
MAX_GOALS = 12
ICONS = ('laptop', 'trip', 'shield', 'car', 'gift', 'home', 'phone', 'study', 'other')
COLLECT_CHOICES = (5, 10, 15, 20)
WEEKLY_CHOICES = (200, 500, 1000, 2000)
MAX_WEEKS = 26                     # a weekly rule catches up at most this many missed Mondays


def _fail(code, status=400):
    return JSONResponse({'error': code}, status_code=status)


def _iso(dt):
    return dt.isoformat(timespec='seconds')


def _clean(v, n):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


# =====================================================================================================================
# contacts
# =====================================================================================================================
def _people(s):
    return dx._ws(s).setdefault('people', {})     # thread id -> {name, type, phone, upi, fav, manual}


def _contacts(s):
    w, people = dx._prepare(s), _people(s)
    names, last, owed, count, late, sample = {}, {}, {}, {}, set(), set()
    today = date.today()

    def see(tid, at, kind, amount):
        if tid not in last or at > last[tid]['at']:
            last[tid] = {'kind': kind, 'amount': round(amount, 2), 'at': at}

    for d in s['dues']:
        tid = dx._thread_id(d['buyer'])
        names.setdefault(tid, d['buyer'])
        owed[tid] = owed.get(tid, 0) + d['amount']
        count[tid] = count.get(tid, 0) + 1
        if d['date'].date() < today:
            late.add(tid)
        if d.get('sample'):
            sample.add(tid)
        see(tid, _iso(d['created']), 'request', d['amount'])
    for d in w['paid']:
        tid = dx._thread_id(d['buyer'])
        names.setdefault(tid, d['buyer'])
        see(tid, _iso(d['paid_at']), 'paid', d['amount'])
    for e in w['events']:
        if e.get('contact'):
            see(e['contact'], e.get('at') or f"{e['date']}T23:59:59", 'sent', e['amount'] or 0)
    for tid, p in people.items():
        names.setdefault(tid, p['name'])

    out = []
    for tid, name in names.items():
        p = people.get(tid, {})
        w['chats'].setdefault(tid, {'id': tid, 'name': name, 'system': False, 'unread': 0, 'sample': False, 'messages': []})
        out.append({'id': tid, 'name': name, 'type': p.get('type', 'person'), 'phone': p.get('phone', ''), 'upi': p.get('upi', ''),
                    'fav': bool(p.get('fav')), 'manual': bool(p.get('manual')), 'owed': round(owed.get(tid, 0), 2),
                    'wa': bool(wa.enabled and wa_digits(p.get('phone'))), 'dues': count.get(tid, 0), 'late': tid in late, 'sample': tid in sample and not p.get('manual'),
                    'last': last.get(tid)})
    out.sort(key=lambda c: (not c['fav'], c['name'].casefold()))
    return {'today': today.isoformat(), 'contacts': out}


def _meta(s, tid, name):
    """The stored record of a contact (created on first change for contacts that only exist because of a due)."""
    return _people(s).setdefault(tid, {'name': name, 'type': 'person', 'phone': '', 'upi': '', 'fav': False, 'manual': False})


def _name_of(s, tid):
    for c in _contacts(s)['contacts']:
        if c['id'] == tid:
            return c['name']
    return None


def _check_contact(j):
    """Shared checks for add / update. Returns (clean fields, error code)."""
    kind = j.get('type') if j.get('type') in ('person', 'business') else 'person'
    phone, upi = _clean(j.get('phone'), 20), _clean(j.get('upi'), 60)
    if phone and not re.fullmatch(r'\+?[\d ()-]{7,20}', phone):
        return None, 'bad_phone'
    phone = wa_normalize(phone)                          # '98765 43210' -> '+91 98765 43210'; None = not a real number
    if phone is None:
        return None, 'bad_phone'
    if upi and not re.fullmatch(r'[A-Za-z0-9._-]{2,50}@[A-Za-z]{2,30}', upi):
        return None, 'bad_upi'
    return {'type': kind, 'phone': phone, 'upi': upi}, None


# =====================================================================================================================
# goals
# =====================================================================================================================
def _g(s):
    w = dx._ws(s)
    g = w.get('goals')
    if g is None:
        g = w['goals'] = {'items': [], 'log': [], 'seen': {},
                          'rules': {'collect': {'on': True, 'pct': 10, 'since': _iso(datetime.now())},
                                    'roundup': {'on': False, 'since': _iso(datetime.now())},
                                    'weekly': {'on': False, 'amount': 500, 'last': date.today().isoformat()}}}
    return g


def _room(goal):
    return max(0.0, round(goal['target'] - goal['saved'], 2))


def _put(g, amount, kind, ref=None, when=None):
    """Spread an amount over the goals in order, filling each up to its target. Returns [(goal id, amount)] really saved."""
    parts, left = [], round(amount, 2)
    for goal in g['items']:
        if left <= 0:
            break
        take = min(left, _room(goal))
        if take > 0:
            goal['saved'] = round(goal['saved'] + take, 2)
            g['log'].append({'id': 'l' + uuid.uuid4().hex[:8], 'at': when or _iso(datetime.now()), 'goal': goal['id'], 'amount': round(take, 2), 'kind': kind, 'ref': ref})
            parts.append((goal['id'], round(take, 2)))
            left = round(left - take, 2)
    return parts


def _take_back(g, ref):
    """An invoice was set back to unpaid: remove what its auto-save added."""
    for entry in [e for e in g['log'] if e.get('ref') == ref]:
        goal = next((x for x in g['items'] if x['id'] == entry['goal']), None)
        if goal:
            goal['saved'] = max(0.0, round(goal['saved'] - entry['amount'], 2))
        g['log'].remove(entry)


def _sync(s):
    """Apply the auto-save rules to what happened since the last visit."""
    g, w = _g(s), dx._prepare(s)
    paid = {d['id']: d for d in w['paid']}
    for iid in [i for i in g['seen'] if i not in paid]:      # undone in Invoices
        _take_back(g, iid)
        del g['seen'][iid]
    r = g['rules']
    for iid, d in paid.items():
        if iid in g['seen']:
            continue
        g['seen'][iid] = True
        at = _iso(d['paid_at'])
        amount = d['amount']
        if r['collect']['on'] and at >= r['collect']['since']:
            _put(g, amount * r['collect']['pct'] / 100, 'collect', iid, at)
        if r['roundup']['on'] and at >= r['roundup']['since']:
            extra = math.ceil(amount / 100) * 100 - amount
            if extra > 0:
                _put(g, extra, 'roundup', iid, at)
    wk = r['weekly']
    today = date.today()
    last = date.fromisoformat(wk['last'])
    if wk['on'] and today > last:
        day, n = last + timedelta(days=1), 0
        while day <= today and n < MAX_WEEKS:
            if day.weekday() == 0:                           # Monday
                _put(g, wk['amount'], 'weekly', None, f'{day.isoformat()}T08:00:00')
                n += 1
            day += timedelta(days=1)
    if today > last:
        wk['last'] = today.isoformat()


def _goal_view(x):
    pct = min(100, int(x['saved'] / x['target'] * 100)) if x['target'] else 0
    return {'id': x['id'], 'name': x['name'], 'target': x['target'], 'saved': x['saved'], 'pct': pct, 'left': _room(x),
            'deadline': x['deadline'], 'icon': x['icon'], 'done': x['saved'] >= x['target']}


def _month_back(today, n):
    y, m = today.year, today.month - n
    while m < 1:
        m += 12
        y -= 1
    return f'{y}-{m:02d}'


def _goals_view(s):
    _sync(s)
    g, today = _g(s), date.today()
    months = [_month_back(today, n) for n in range(5, -1, -1)]
    sums = {m: 0.0 for m in months}
    for e in g['log']:
        if e['at'][:7] in sums:
            sums[e['at'][:7]] += e['amount']
    cur, prev = sum(sums[m] for m in months[3:]), sum(sums[m] for m in months[:3])
    total = round(sum(x['saved'] for x in g['items']), 2)
    target = round(sum(x['target'] for x in g['items']), 2)
    r = g['rules']
    return {'today': today.isoformat(), 'goals': [_goal_view(x) for x in g['items']],
            'total': total, 'target': target, 'pct': int(total / target * 100) if target else 0,
            'change': round((cur - prev) / prev * 100) if prev else None,            # only when the 3 months before have data
            'months': [{'key': m, 'amount': round(sums[m], 2)} for m in months],
            'rules': {'collect': {'on': r['collect']['on'], 'pct': r['collect']['pct']}, 'roundup': {'on': r['roundup']['on']},
                      'weekly': {'on': r['weekly']['on'], 'amount': r['weekly']['amount']}},
            'choices': {'collect': COLLECT_CHOICES, 'weekly': WEEKLY_CHOICES}, 'max': MAX_GOALS}


def _valid_month(v):
    if v in (None, ''):
        return None
    return str(v) if re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(v)) else False


def _target(v):
    try:
        x = float(str(v).replace(',', '').replace('₹', '').strip())
    except ValueError:
        return None
    return round(x, 2) if 100 <= x <= 100_000_000 else None


# =====================================================================================================================
# routes
# =====================================================================================================================
def register(app, get_session):
    def session(sid):
        return get_session(sid) if isinstance(sid, str) and 0 < len(sid) <= 80 else None

    # ---------- contacts ----------
    @app.get('/api/contacts')
    def contacts_get(sid: str):
        s = session(sid)
        return _contacts(s) if s else _fail('bad_sid')

    @app.post('/api/contacts')
    def contacts_add(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        name = _clean(j.get('name'), 60)
        fields, err = _check_contact(j)
        if len(name) < 2 or err:
            return _fail(err or 'bad_input')
        tid = dx._thread_id(name)
        if any(c['id'] == tid for c in _contacts(s)['contacts']):
            return _fail('exists', 409)
        if sum(1 for p in _people(s).values() if p.get('manual')) >= MAX_PEOPLE:
            return _fail('too_many', 409)
        _people(s)[tid] = {'name': name, 'fav': False, 'manual': True, **fields}
        out = _contacts(s)
        out['created'] = tid
        return out

    @app.post('/api/contacts/update')
    def contacts_update(j: dict):
        s = session(j.get('sid'))
        name = _name_of(s, j.get('id')) if s else None
        if not name:
            return _fail('bad_sid' if not s else 'not_found', 400 if not s else 404)
        fields, err = _check_contact(j)
        if err:
            return _fail(err)
        _meta(s, j['id'], name).update(fields)
        return _contacts(s)

    @app.post('/api/contacts/fav')
    def contacts_fav(j: dict):
        s = session(j.get('sid'))
        name = _name_of(s, j.get('id')) if s else None
        if not name or not isinstance(j.get('value'), bool):
            return _fail('bad_sid' if not s else 'not_found', 400 if not s else 404)
        _meta(s, j['id'], name)['fav'] = j['value']
        return _contacts(s)

    @app.delete('/api/contacts/{tid}')
    def contacts_delete(tid: str, sid: str):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        c = next((c for c in _contacts(s)['contacts'] if c['id'] == tid), None)
        if not c:
            return _fail('not_found', 404)
        if not c['manual'] or c['dues'] or c['last']:
            return _fail('in_use', 409)                  # buyers with invoices stay, so their records are never orphaned
        _people(s).pop(tid, None)
        chat = dx._ws(s)['chats'].get(tid)
        if chat and not chat['messages']:
            del dx._ws(s)['chats'][tid]
        return _contacts(s)

    @app.post('/api/contacts/request')
    def contacts_request(j: dict):
        """Ask a contact to pay you: a normal due, so it appears everywhere a due does."""
        s = session(j.get('sid'))
        name = _name_of(s, j.get('id')) if s else None
        if not name:
            return _fail('bad_sid' if not s else 'not_found', 400 if not s else 404)
        try:
            amount = dx._amount(j.get('amount'))
        except ValueError:
            return _fail('bad_amount')
        day, reason = dx._valid_date(j.get('due')), _clean(j.get('reason'), 60)
        if amount is None or not day:
            return _fail('bad_input')
        s['dues'].insert(0, {'buyer': name, 'amount': amount, 'reason': reason or None, 'date': datetime.combine(day, datetime.min.time()),
                             'new_promise': None, 'replied': False, 'created': datetime.now()})
        dx._prepare(s)
        out = _contacts(s)
        out['number'] = s['dues'][0]['inv']
        return out

    @app.post('/api/contacts/send')
    def contacts_send(j: dict):
        """Note that you paid a contact: an outgoing transfer on your Calendar (nothing is transferred for real)."""
        s = session(j.get('sid'))
        name = _name_of(s, j.get('id')) if s else None
        if not name:
            return _fail('bad_sid' if not s else 'not_found', 400 if not s else 404)
        try:
            amount = dx._amount(j.get('amount'))
        except ValueError:
            return _fail('bad_amount')
        if amount is None:
            return _fail('bad_input')
        w = dx._prepare(s)
        if len(w['events']) >= dx.MAX_EVENTS:
            return _fail('too_many', 409)
        now = datetime.now()
        # no time of day on purpose: an event with a time would pop up as a "Reminder" notification, and this one is already done
        w['events'].append({'id': dx._id('e'), 'date': now.date().isoformat(), 'time': '', 'type': 'transfer',
                            'title': name, 'amount': amount, 'contact': j['id'], 'at': _iso(now)})
        return _contacts(s)

    # ---------- goals ----------
    @app.get('/api/goals')
    def goals_get(sid: str):
        s = session(sid)
        return _goals_view(s) if s else _fail('bad_sid')

    @app.post('/api/goals')
    def goals_add(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        _sync(s)
        g, name, target, month = _g(s), _clean(j.get('name'), 40), _target(j.get('target')), _valid_month(j.get('deadline'))
        icon = j.get('icon') if j.get('icon') in ICONS else 'other'
        if len(name) < 2 or target is None or month is False:
            return _fail('bad_input')
        if len(g['items']) >= MAX_GOALS:
            return _fail('too_many', 409)
        g['items'].append({'id': 'g' + uuid.uuid4().hex[:8], 'name': name, 'target': target, 'saved': 0.0, 'deadline': month, 'icon': icon})
        return _goals_view(s)

    @app.post('/api/goals/update')
    def goals_update(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        _sync(s)
        goal = next((x for x in _g(s)['items'] if x['id'] == j.get('id')), None)
        if not goal:
            return _fail('not_found', 404)
        name, target, month = _clean(j.get('name'), 40), _target(j.get('target')), _valid_month(j.get('deadline'))
        icon = j.get('icon') if j.get('icon') in ICONS else goal['icon']
        if len(name) < 2 or target is None or month is False or target < goal['saved']:
            return _fail('bad_input')                    # the target can not be lower than what is already saved
        goal.update(name=name, target=target, deadline=month, icon=icon)
        return _goals_view(s)

    @app.post('/api/goals/add')
    def goals_add_money(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        _sync(s)
        g = _g(s)
        goal = next((x for x in g['items'] if x['id'] == j.get('id')), None)
        if not goal:
            return _fail('not_found', 404)
        try:
            amount = dx._amount(j.get('amount'))
        except ValueError:
            return _fail('bad_amount')
        if amount is None:
            return _fail('bad_input')
        if amount > _room(goal):
            return _fail('too_much', 409)
        goal['saved'] = round(goal['saved'] + amount, 2)
        g['log'].append({'id': 'l' + uuid.uuid4().hex[:8], 'at': _iso(datetime.now()), 'goal': goal['id'], 'amount': amount, 'kind': 'manual', 'ref': None})
        return _goals_view(s)

    @app.delete('/api/goals/{gid}')
    def goals_delete(gid: str, sid: str):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        _sync(s)
        g = _g(s)
        if not any(x['id'] == gid for x in g['items']):
            return _fail('not_found', 404)
        g['items'] = [x for x in g['items'] if x['id'] != gid]
        g['log'] = [e for e in g['log'] if e['goal'] != gid]
        return _goals_view(s)

    @app.post('/api/goals/rule')
    def goals_rule(j: dict):
        """{key: collect|roundup|weekly, on: bool, value?: pct or weekly amount}"""
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        _sync(s)
        r, key = _g(s)['rules'], j.get('key')
        if key not in r:
            return _fail('bad_input')
        rule = r[key]
        if 'on' in j:
            if not isinstance(j['on'], bool):
                return _fail('bad_input')
            if j['on'] and not rule['on']:               # a rule only counts what happens AFTER it was switched on
                if key == 'weekly':
                    rule['last'] = date.today().isoformat()
                else:
                    rule['since'] = _iso(datetime.now())
            rule['on'] = j['on']
        if 'value' in j:
            ok = {'collect': COLLECT_CHOICES, 'weekly': WEEKLY_CHOICES}.get(key, ())
            if j['value'] not in ok:
                return _fail('bad_input')
            rule['pct' if key == 'collect' else 'amount'] = j['value']
        return _goals_view(s)

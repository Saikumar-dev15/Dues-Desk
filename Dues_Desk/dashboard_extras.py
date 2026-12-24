"""Calendar, Messages and Invoices for the Dues Desk dashboard.

register(app, get_session, reminder_text) adds the /api/calendar, /api/messages and /api/invoices routes.
Everything is kept inside the same in-memory session as the dues (session['ws']), exactly like the rest of the app:
restarting the server resets it.

How the three sections connect to your dues:
  * Calendar  - every unpaid due appears on the date the buyer promised to pay. You can add your own reminders and bills.
  * Messages  - one chat per buyer. A reminder sent from Invoices lands in that buyer's chat.
  * Invoices  - one invoice per due. "Mark as paid" moves the due out of session['dues'] (into ws['paid']), so the
                dashboard totals, the voice assistant and the calendar stop counting it at once. "Undo" brings it back.

Invoice amounts: the due amount is the TOTAL the buyer owes (tax included), so an invoice always equals its due.
Subtotal and tax are worked out from it with TAX_RATE.

WhatsApp: when a buyer has a phone number (Contacts page) and the WhatsApp channel is on, messages and reminders are also
delivered to the buyer's WhatsApp by whatsapp.py, and the buyer's replies and delivery ticks come back into the same chat.
Without a WhatsApp connection (no keys in .env) everything behaves as before: chats stay inside Dues Desk.
"""
import base64
import hashlib
import re
import uuid
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import File, Form, UploadFile     #type: ignore 
from fastapi.responses import JSONResponse, Response #type: ignore 

from whatsapp import WAError, render as wa_render, reminder_params, touch, wa

TAX_RATE = 0.05                  # shown as "Tax (5%)" on every invoice
MAX_FILE = 1_500_000             # bytes per chat attachment
MAX_FILES = 20                   # attachments kept per session
MAX_EVENTS = 500                 # calendar entries per session
SUPPORT = 'dues-desk'            # id of the notifications chat
TYPES = ('bill', 'income', 'transfer', 'subscription', 'reminder', 'travel')
OUTGOING = {'bill', 'subscription', 'transfer', 'travel'}   # money going out: shown and counted as negative

# Demo chats for the sample buyers only (same idea as the sample dues). key -> translated on the page.
SAMPLE_CHATS = {'Ramesh Textiles': ('sample_ramesh', timedelta(minutes=90), 1),
                'Kumar Auto Parts': ('sample_kumar', timedelta(days=1), 0)}


# ---------- small helpers ----------
def _id(prefix):
    return prefix + uuid.uuid4().hex[:8]


def _iso(dt):
    return dt.isoformat(timespec='seconds')


def _fail(code, status=400):
    return JSONResponse({'error': code}, status_code=status)


def _thread_id(name):
    return 'b-' + hashlib.md5(name.casefold().encode('utf-8')).hexdigest()[:8]   # works for Hindi names too


def _ws(s):
    w = s.get('ws')
    if w is None:
        w = s['ws'] = {'events': [], 'chats': {}, 'paid': [], 'files': {}, 'seq': 0, 'since': _iso(datetime.now())}
    return w


def _settings(s):
    """Profile, payment details, switches and target (Manage + Account pages). Defaults are filled in on first use."""
    w = _ws(s)
    st = w.get('settings')
    if st is None:
        st = w['settings'] = {
            'profile': {'name': '', 'shop': '', 'email': '', 'phone': '', 'location': ''},
            'upi': '', 'banks': [], 'paused': False, 'target': 100000,
            'controls': {'remindDue': True, 'includeUpi': True, 'smartTone': True},
            'channels': {'whatsapp': wa.enabled, 'sms': False, 'voice': False, 'email': False, 'chat': True, 'alerts': True},
            'safety': {'confirmPaid': False, 'confirmRemind': False, 'maskNumbers': True}}
    return st


def seed_profile(s, user):
    """Copy the sign-up details into the profile once. Anything already filled in stays."""
    st = _settings(s)
    if st.get('seeded'):
        return
    from whatsapp import normalize
    phone = (user.phone and normalize(user.phone)) or user.phone
    for key, value in (('name', user.name), ('shop', user.shop_name), ('phone', phone)):
        st['profile'][key] = st['profile'].get(key) or (value or '')[:60]
    st['seeded'] = True


def _prepare(s):
    """Give every due an id, a creation time and an invoice number (numbered oldest promise first)."""
    w, now = _ws(s), datetime.now()
    for d in s['dues']:
        d.setdefault('id', _id('d'))
    for d in sorted((d for d in s['dues'] if 'inv' not in d), key=lambda d: d['date']):
        w['seq'] += 1
        d.setdefault('created', d['date'] - timedelta(days=14) if d.get('sample') else now)
        d['inv'] = f"INV-{min(d['created'], d['date']).year}-{w['seq']:03d}"
    _threads(s)
    return w


# ---------- invoices ----------
def _invoice(d, today):
    total = round(float(d['amount']), 2)
    subtotal = round(total / (1 + TAX_RATE), 2)
    due, issued, paid_at = d['date'].date(), min(d['created'], d['date']).date(), d.get('paid_at')
    status = 'paid' if paid_at else 'overdue' if due < today else 'pending'
    return {'id': d['id'], 'number': d['inv'], 'buyer': d['buyer'], 'reason': d.get('reason') or '', 'sample': bool(d.get('sample')),
            'total': total, 'subtotal': subtotal, 'tax': round(total - subtotal, 2), 'taxRate': round(TAX_RATE * 100),
            'issued': issued.isoformat(), 'due': due.isoformat(), 'status': status,
            'late': max(0, (today - due).days) if status == 'overdue' else 0,
            'paidAt': paid_at.date().isoformat() if paid_at else None, 'thread': _thread_id(d['buyer'])}


def _invoices(s):
    w, today = _prepare(s), date.today()
    rows = [_invoice(d, today) for d in s['dues']] + [_invoice(d, today) for d in w['paid']]
    rows.sort(key=lambda r: int(r['number'].rsplit('-', 1)[1]), reverse=True)   # newest invoice first
    part = lambda st: [r for r in rows if r['status'] in st]
    amount = lambda rs: round(sum(r['total'] for r in rs), 2)
    this_month = sum(r['total'] for r in rows if r['paidAt'] and r['paidAt'][:7] == today.isoformat()[:7])
    last = (today.replace(day=1) - timedelta(days=1)).isoformat()[:7]
    last_month = sum(r['total'] for r in rows if r['paidAt'] and r['paidAt'][:7] == last)
    return {'today': today.isoformat(), 'invoices': rows, 'summary': {
        'outstanding': {'amount': amount(part(('pending', 'overdue'))), 'count': len(part(('pending', 'overdue')))},
        'paid': {'amount': amount(part(('paid',))), 'count': len(part(('paid',))),
                 'change': round((this_month - last_month) / last_month * 100) if last_month else None},   # only when last month has data
        'overdue': {'amount': amount(part(('overdue',))), 'count': len(part(('overdue',)))}}}


# ---------- chats ----------
def _note(w, key, **p):
    c = w['chats'][SUPPORT]
    c['messages'].append({'id': _id('m'), 'from': 'system', 'kind': 'text', 'key': key, 'p': p, 'at': _iso(datetime.now())})
    c['unread'] += 1


def _threads(s):
    w, now = _ws(s), datetime.now()
    chats = w['chats']
    if SUPPORT not in chats:
        chats[SUPPORT] = {'id': SUPPORT, 'name': 'Dues Desk', 'system': True, 'unread': 0, 'sample': False, 'messages': [
            {'id': _id('m'), 'from': 'system', 'kind': 'text', 'key': 'sys_hi', 'p': {}, 'at': _iso(now)},
            {'id': _id('m'), 'from': 'system', 'kind': 'text', 'key': 'sys_tip', 'p': {}, 'at': _iso(now)}]}
    seen = {}
    for d in s['dues'] + w['paid']:
        seen.setdefault(d['buyer'], d)
    for name, d in seen.items():
        tid = _thread_id(name)
        if tid in chats:
            continue
        c = chats[tid] = {'id': tid, 'name': name, 'system': False, 'unread': 0, 'sample': bool(d.get('sample')), 'messages': []}
        if d.get('sample') and name in SAMPLE_CHATS:
            key, ago, unread = SAMPLE_CHATS[name]
            c['messages'].append({'id': _id('m'), 'from': 'them', 'kind': 'text', 'key': key, 'p': {}, 'at': _iso(now - ago)})
            c['unread'] = unread


def _thread_view(c, s, full):
    today = date.today()
    mine = [d for d in s['dues'] if _thread_id(d['buyer']) == c['id']]
    mine.sort(key=lambda d: d['date'])
    late = max([(today - d['date'].date()).days for d in mine] + [0])
    v = {'id': c['id'], 'name': c['name'], 'system': c['system'], 'unread': c['unread'], 'sample': c['sample'],
         'owed': round(sum(d['amount'] for d in mine), 2), 'late': max(0, late), 'invoice': mine[0]['id'] if mine else None,
         'last': c['messages'][-1] if c['messages'] else None, 'wa': wa.thread_info(s, c)}
    if full:
        v['messages'] = c['messages']
    return v


def _all_threads(s):
    _prepare(s)
    chats = _ws(s)['chats'].values()
    views = [_thread_view(c, s, True) for c in chats]
    views.sort(key=lambda v: (v['last'] is None, '' if v['last'] is None else _neg(v['last']['at']), v['name'].casefold()))
    return views


def _neg(iso):   # sort newest first without parsing: compare inverted characters
    return ''.join(chr(255 - ord(ch)) for ch in iso)


def _tone(late):
    return 'final' if late >= 7 else 'firm' if late >= 3 else 'gentle'


# ---------- calendar ----------
def _calendar(s):
    w, today = _prepare(s), date.today()
    items = [{'id': e['id'], 'source': 'manual', 'date': e['date'], 'time': e['time'], 'type': e['type'], 'title': e['title'],
              'amount': (None if e['amount'] is None else -e['amount'] if e['type'] in OUTGOING else e['amount']), 'late': False}
             for e in w['events']]
    for d in s['dues']:
        due = d['date'].date()
        items.append({'id': 'due-' + d['id'], 'source': 'due', 'date': due.isoformat(), 'time': None, 'type': 'income', 'title': d['buyer'],
                      'amount': d['amount'], 'late': due < today, 'invoice': d['id']})
        # one entry per due, on the date the owner entered: a buyer's reply never adds a second date
    items.sort(key=lambda i: (i['date'], i['time'] or '00:00'))
    return {'today': today.isoformat(), 'items': items}


def _valid_date(v):
    try:
        return datetime.strptime(str(v), '%Y-%m-%d').date()
    except ValueError:
        return None


def _amount(v):
    """'1,200.50' / 1200 / '' -> float or None. Raises ValueError for junk or non-positive numbers."""
    if v in (None, ''):
        return None
    x = float(str(v).replace(',', '').replace('₹', '').strip())
    if not 0 < x <= 1e9:
        raise ValueError
    return round(x, 2)


# ---------- routes ----------
def register(app, get_session, reminder_text):
    def session(sid):
        return get_session(sid) if isinstance(sid, str) and 0 < len(sid) <= 80 else None

    # ----- calendar -----
    @app.get('/api/calendar')
    def calendar_list(sid: str):
        s = session(sid)
        return _calendar(s) if s else _fail('bad_sid')

    @app.post('/api/calendar')
    def calendar_add(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        w, title = _prepare(s), re.sub(r'\s+', ' ', str(j.get('title') or '')).strip()[:80]
        day, kind = _valid_date(j.get('date')), j.get('type')
        time_ = str(j.get('time') or '09:00')
        try:
            amount = _amount(j.get('amount'))
        except ValueError:
            return _fail('bad_amount')
        if not title or not day or kind not in TYPES or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', time_):
            return _fail('bad_input')
        if len(w['events']) >= MAX_EVENTS:
            return _fail('too_many', 409)
        w['events'].append({'id': _id('e'), 'date': day.isoformat(), 'time': time_, 'type': kind, 'title': title, 'amount': amount})
        return _calendar(s)

    @app.delete('/api/calendar/{eid}')
    def calendar_delete(eid: str, sid: str):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        w = _prepare(s)
        before = len(w['events'])
        w['events'] = [e for e in w['events'] if e['id'] != eid]   # only your own entries; dues are removed by marking them paid
        return _calendar(s) if len(w['events']) < before else _fail('not_found', 404)

    # ----- messages -----
    @app.get('/api/messages')
    def messages_list(sid: str):
        s = session(sid)
        return {'threads': _all_threads(s)} if s else _fail('bad_sid')

    @app.get('/api/messages/pulse')
    def messages_pulse(sid: str):
        """A number that changes whenever any chat changes (new reply, new tick). The Messages page asks every few seconds."""
        s = session(sid)
        return {'v': _ws(s).get('v', 0)} if s else _fail('bad_sid')

    @app.post('/api/messages/read')
    async def messages_read(j: dict):
        s = session(j.get('sid'))
        c = _ws(s)['chats'].get(j.get('thread')) if s and _prepare(s) is not None else None
        if not c:
            return _fail('not_found', 404)
        c['unread'] = 0
        await wa.mark_read(c)
        return {'ok': True}

    @app.post('/api/messages/send')
    async def messages_send(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        w = _prepare(s)
        c = w['chats'].get(j.get('thread'))
        text = str(j.get('text') or '').strip()[:1000]
        if not c:
            return _fail('not_found', 404)
        if c['system']:
            return _fail('read_only', 403)   # the Dues Desk chat only carries notifications
        if not text:
            return _fail('empty')
        msg = {'id': _id('m'), 'from': 'me', 'kind': 'text', 'text': text, 'at': _iso(datetime.now())}
        info = wa.thread_info(s, c)
        if info and info['linked']:
            try:
                await wa.send_text(j['sid'], s, c, msg)      # delivered to the buyer's WhatsApp, then saved in this chat
            except WAError as e:
                return _fail(e.code, e.http)
        else:
            c['messages'].append(msg)
            touch(w)
        return {'thread': _thread_view(c, s, True)}

    @app.post('/api/messages/file')
    async def messages_file(sid: str = Form(...), thread: str = Form(...), file: UploadFile = File(...)):
        s = session(sid)
        if not s:
            return _fail('bad_sid')
        w = _prepare(s)
        c = w['chats'].get(thread)
        if not c or c['system']:
            return _fail('not_found', 404)
        data = await file.read(MAX_FILE + 1)
        if not data:
            return _fail('empty')
        if len(data) > MAX_FILE:
            return _fail('too_big', 413)
        if len(w['files']) >= MAX_FILES:
            return _fail('too_many', 409)
        name = re.sub(r'[\x00-\x1f\\/]+', '_', (file.filename or 'file')).strip()[-80:] or 'file'
        fid = _id('f')
        msg = {'id': _id('m'), 'from': 'me', 'kind': 'file', 'file': {'id': fid, 'name': name, 'size': len(data)}, 'at': _iso(datetime.now())}
        info = wa.thread_info(s, c)
        if info and info['linked']:
            try:
                await wa.send_file(sid, s, c, msg, name, data)
            except WAError as e:
                return _fail(e.code, e.http)
        else:
            c['messages'].append(msg)
            touch(w)
        w['files'][fid] = {'name': name, 'data': data}
        return {'thread': _thread_view(c, s, True)}

    @app.get('/api/messages/file')
    def messages_file_get(sid: str, id: str):
        s = session(sid)
        f = _ws(s)['files'].get(id) if s else None
        if not f:
            return _fail('not_found', 404)
        # always a download, never rendered by the browser, so an uploaded .html file cannot run on this site
        return Response(f['data'], media_type='application/octet-stream',
                        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(f['name'])}", 'X-Content-Type-Options': 'nosniff'})

    # ----- invoices -----
    @app.get('/api/invoices')
    def invoices_list(sid: str):
        s = session(sid)
        return _invoices(s) if s else _fail('bad_sid')

    @app.post('/api/invoices/new')
    def invoices_new(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        _prepare(s)
        buyer, reason = re.sub(r'\s+', ' ', str(j.get('buyer') or '')).strip()[:60], re.sub(r'\s+', ' ', str(j.get('reason') or '')).strip()[:60]
        day = _valid_date(j.get('due'))
        try:
            amount = _amount(j.get('amount'))
        except ValueError:
            return _fail('bad_amount')
        if not buyer or not day or amount is None:
            return _fail('bad_input')
        buyer = next((d['buyer'] for d in s['dues'] + s['ws']['paid'] if d['buyer'].casefold() == buyer.casefold()), buyer)   # reuse the spelling you already have
        s['dues'].insert(0, {'buyer': buyer, 'amount': amount, 'reason': reason or None, 'date': datetime.combine(day, datetime.min.time()),
                             'new_promise': None, 'replied': False, 'created': datetime.now()})
        out = _invoices(s)
        out['created'] = s['dues'][0]['id']
        return out

    @app.post('/api/invoices/paid')
    def invoices_paid(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        w = _prepare(s)
        d = next((d for d in s['dues'] if d['id'] == j.get('id')), None)
        if d is None:
            return _invoices(s) if any(p['id'] == j.get('id') for p in w['paid']) else _fail('not_found', 404)   # already paid: nothing to do
        s['dues'].remove(d)
        if s.get('last') is d:
            s['last'] = None
        d['paid_at'] = datetime.now()
        w['paid'].insert(0, d)
        _note(w, 'note_paid', number=d['inv'], buyer=d['buyer'], amount=d['amount'])
        return _invoices(s)

    @app.post('/api/invoices/undo')
    def invoices_undo(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        w = _prepare(s)
        d = next((d for d in w['paid'] if d['id'] == j.get('id')), None)
        if d is None:
            return _fail('not_found', 404)
        w['paid'].remove(d)
        d.pop('paid_at', None)
        s['dues'].insert(0, d)
        return _invoices(s)

    @app.post('/api/invoices/remind')
    async def invoices_remind(j: dict):
        s = session(j.get('sid'))
        if not s:
            return _fail('bad_sid')
        w = _prepare(s)
        d = next((d for d in s['dues'] if d['id'] == j.get('id')), None)
        if d is None:
            return _fail('not_found', 404)   # paid invoices need no reminder
        st = _settings(s)
        if st['paused']:
            return _fail('paused', 409)            # "Pause reminders" on the Manage page
        c = w['chats'][_thread_id(d['buyer'])]
        want_wa = bool(st['channels'].get('whatsapp')) and wa.enabled
        linked = want_wa and bool(wa.thread_info(s, c)['linked'])
        if not st['channels'].get('chat', True) and not want_wa:
            return _fail('no_channel', 409)        # both the In-app chat and the WhatsApp channel are switched off
        if want_wa and not linked and not st['channels'].get('chat', True):
            return _fail('no_phone', 409)          # WhatsApp is the only channel but this buyer has no phone number yet
        lang = j.get('lang') if j.get('lang') in ('hi', 'en', 'te', 'ta', 'kn') else 'hi'   # was ('hi', 'en'): Telugu / Tamil / Kannada reminders were quietly sent in Hindi
        late = max(0, (date.today() - d['date'].date()).days)
        tone = j.get('tone') if j.get('tone') in ('gentle', 'firm', 'final') else (_tone(late) if st['controls']['smartTone'] else 'gentle')  # Sage sends the tone the owner chose
        msg = {'id': _id('m'), 'from': 'me', 'kind': 'reminder', 'at': _iso(datetime.now()), 'amount': d['amount'], 'invoice': d['id'], 'number': d['inv']}
        result = 'chat'
        if linked:
            params = reminder_params(lang, d, st)      # the buyer gets the approved template; the chat shows the very same words
            msg['text'] = wa_render(lang, tone, params)
            try:
                await wa.send_reminder(j['sid'], s, c, msg, lang, tone, params)
            except WAError as e:
                return _fail(e.code, e.http)
            qr = st.get('qr')
            if qr and st['controls']['includeUpi']:   # WhatsApp only accepts a picture if the buyer wrote recently
                pic = {'id': _id('m'), 'from': 'me', 'kind': 'text', 'text': '📷 UPI scanner', 'qr': True, 'at': _iso(datetime.now())}
                try:
                    ext = 'png' if qr['mime'] == 'image/png' else 'jpg'
                    await wa.send_file(j['sid'], s, c, pic, 'scanner.' + ext, base64.b64decode(qr['data']))
                except WAError:
                    pass
            result = 'whatsapp' if wa.mode == 'live' else 'demo'
        else:
            text = reminder_text(lang, tone, d)
            if st['controls']['includeUpi']:
                if st['upi']:
                    text += '\nUPI: ' + st['upi']
                if st.get('qr'):
                    msg['qr'] = True    # the chat draws the scanner under the UPI ID
            msg['text'] = text
            c['messages'].append(msg)
            touch(w)
            result = 'no_phone' if want_wa else 'chat'
        d['reminded_at'] = datetime.now()
        _note(w, 'note_reminded', number=d['inv'], buyer=d['buyer'])
        return {'thread': c['id'], 'buyer': d['buyer'], 'via': result}

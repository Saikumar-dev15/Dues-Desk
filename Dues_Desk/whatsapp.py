"""WhatsApp delivery for Dues Desk (Meta WhatsApp Business Cloud API).

What this module does
  * Sends a payment reminder from the Dues Desk WhatsApp Business number to the buyer's phone, using an approved
    TEMPLATE message (WhatsApp only allows templates when YOU start the conversation).
  * Sends normal free-text messages and files while the 24-hour window is open (the buyer wrote to you in the last 24 h).
  * Receives the buyer's replies and the delivery ticks (sent / delivered / read / failed) on  POST /webhook/whatsapp
    and writes them into the same chat that the Messages page shows.

What the buyer sees
  The sender is the Dues Desk business profile: display name "Dues Desk" and the Dues Desk logo (set once in Meta
  WhatsApp Manager, or with scripts/whatsapp_setup.py). The text names your shop and your phone number, so the buyer knows
  who the reminder is from.

Modes (decided by the .env file, see .env.example)
  demo  WHATSAPP_DEMO=1: nothing leaves the server; delivery ticks are simulated. For trying the screens. It wins over live.
  live  WHATSAPP_TOKEN + WHATSAPP_PHONE_NUMBER_ID are set (and WHATSAPP_DEMO is empty): real messages go out through Meta.
  off   neither: chats stay inside Dues Desk, exactly like before.

Like the rest of the app, chats live in the in-memory session (session['ws']). Restarting the server clears them, and so
clears the link between a buyer's phone number and your chat. Move sessions to a database before real customers use it.
"""
import asyncio
import hmac
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import time
import uuid
from collections import OrderedDict, deque
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, PlainTextResponse

log = logging.getLogger('dues-desk.whatsapp')

ENV_PATH = Path(__file__).resolve().parent / '.env'   # the connect page writes your keys here
SUPPORT = 'dues-desk'                 # id of the notifications chat (same as dashboard_extras.SUPPORT)
WINDOW = timedelta(hours=24)          # free-text replies are allowed this long after the buyer's last message
RANK = {'queued': 0, 'sent': 1, 'delivered': 2, 'read': 3}
TONES = ('gentle', 'firm', 'final')
PAYLOADS = ('PAY_TODAY', 'NEED_TIME', 'ALREADY_PAID')   # the three quick-reply buttons under every reminder
DOC_MIME = {'application/pdf', 'application/msword', 'application/vnd.ms-excel', 'application/vnd.ms-powerpoint', 'text/plain',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'application/vnd.openxmlformats-officedocument.presentationml.presentation'}
IMG_MIME = {'image/jpeg', 'image/png'}

# Meta error code -> short code the browser understands (translated on the page as wa_err_<code>)
GRAPH_ERRORS = {131047: 'window_closed', 131026: 'not_on_whatsapp', 131030: 'recipient_not_allowed', 131056: 'throttled',
                130429: 'throttled', 131048: 'throttled', 131042: 'billing', 190: 'bad_token', 132001: 'template_missing',
                132000: 'template_params', 132005: 'template_params', 132012: 'template_params', 132007: 'template_blocked',
                132015: 'template_paused', 132016: 'template_paused', 131051: 'file_type', 131052: 'file_type', 131053: 'file_type'}
HTTP_FOR = {'window_closed': 409, 'rate_limited': 429, 'no_phone': 409, 'not_on_whatsapp': 422, 'recipient_not_allowed': 422, 'file_type': 415}


class WAError(Exception):
    """Something the browser can show: .code is a short word, .http the status to answer with."""
    def __init__(self, code, detail='', graph_code=None):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code, self.detail, self.graph_code = code, detail, graph_code
        self.http = HTTP_FOR.get(code, 502)


def _env(key, default=''):
    return (os.getenv(key) or default).strip()


def _id(prefix):
    return prefix + uuid.uuid4().hex[:8]


def _iso(dt):
    return dt.isoformat(timespec='seconds')


def touch(w):
    """Tell the Messages page something changed (it polls /api/messages/pulse and reloads when this number moves)."""
    w['v'] = w.get('v', 0) + 1


# =====================================================================================================================
# phone numbers
# =====================================================================================================================
def digits(raw):
    """'+91 98765-43210' / '098765 43210' / '9876543210' -> '919876543210' (E.164 digits, no +). None when it is not a real number."""
    raw = str(raw or '').strip()
    if not raw:
        return None
    plus = raw.startswith('+') or raw.startswith('00')
    d = re.sub(r'\D', '', raw)
    if raw.startswith('00'):
        d = d[2:]
    cc = re.sub(r'\D', '', _env('WHATSAPP_DEFAULT_COUNTRY', '91')) or '91'
    if not plus:
        if len(d) == 10:
            d = cc + d
        elif len(d) == 11 and d[0] == '0':
            d = cc + d[1:]
        elif not (d.startswith(cc) and 11 <= len(d) <= 15):
            return None
    if not 8 <= len(d) <= 15 or d[0] == '0':
        return None
    if d.startswith('91') and not re.fullmatch(r'91[6-9]\d{9}', d):   # Indian mobile numbers: 10 digits starting 6-9
        return None
    return d


def normalize(raw):
    """What gets stored for a contact: '' (no number), None (invalid) or a tidy '+91 98765 43210'."""
    if not str(raw or '').strip():
        return ''
    d = digits(raw)
    return pretty(d) if d else None


def pretty(d):
    if not d:
        return ''
    return f'+91 {d[2:7]} {d[7:]}' if d.startswith('91') and len(d) == 12 else '+' + d


def _last4(d):
    return '…' + str(d or '')[-4:]


# =====================================================================================================================
# the reminder templates (the SAME text must be approved by Meta: scripts/whatsapp_setup.py submits these)
# =====================================================================================================================
# Variables: {{1}} buyer  {{2}} amount  {{3}} invoice no.  {{4}} due date  {{5}} your shop  {{6}} how to pay  {{7}} how to reach you
BODY = {
    'en': {
        'gentle': 'Hello {{1}}, a gentle reminder from {{5}}: ₹{{2}} for invoice {{3}} was due on {{4}}. When convenient, please pay {{6}} or reply to this message. For help, contact {{7}}. Thank you!',
        'firm': 'Hello {{1}}, your payment of ₹{{2}} for invoice {{3}} to {{5}} is still pending. It was due on {{4}}. Please pay today {{6}}, or reply to this message and tell us when you can. For help, contact {{7}}.',
        'final': 'Hello {{1}}, this is the final reminder from {{5}} for ₹{{2}} (invoice {{3}}, due {{4}}). Please pay today {{6}}, or reply to this message to confirm a date. For help, contact {{7}}.',
    },
    'hi': {
        'gentle': 'नमस्ते {{1}} जी, {{5}} की ओर से एक याद दिलाना: चालान {{3}} के ₹{{2}} का भुगतान {{4}} को होना था। जब सुविधा हो, {{6}} भुगतान कर दीजिए या इस संदेश का जवाब दीजिए। सहायता के लिए {{7}} पर संपर्क करें। धन्यवाद!',
        'firm': 'नमस्ते {{1}} जी, {{5}} को चालान {{3}} के ₹{{2}} का भुगतान अभी बाकी है, जो {{4}} तक होना था। कृपया आज ही {{6}} भुगतान करें, या इस संदेश का जवाब देकर बताएँ कि कब कर पाएँगे। सहायता के लिए {{7}} पर संपर्क करें।',
        'final': 'नमस्ते {{1}} जी, यह {{5}} की ओर से चालान {{3}} के ₹{{2}} का आखिरी रिमाइंडर है (देय तिथि {{4}})। कृपया आज ही {{6}} भुगतान करें या इस संदेश का जवाब देकर तारीख बताएँ। सहायता के लिए {{7}} पर संपर्क करें।',
    },
}
FOOTER = {'en': 'Sent via Dues Desk', 'hi': 'Dues Desk के ज़रिए भेजा गया'}
BUTTONS = {'en': ["I'll pay today", 'Need more time', 'Already paid'], 'hi': ['आज भेजता हूँ', 'थोड़ा समय चाहिए', 'भुगतान हो चुका']}
EXAMPLE = {'en': ['Ramesh Textiles', '25,000', 'INV-2026-001', '19 Dec 2026', 'Sai Traders', 'to UPI ID saitraders@upi', '+91 98765 43210'],
           'hi': ['रमेश टेक्सटाइल्स', '25,000', 'INV-2026-001', '19 दिसंबर 2026', 'साई ट्रेडर्स', 'UPI ID saitraders@upi पर', '+91 98765 43210']}
MONTHS_HI = ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर']


def template_name(lang, tone):
    return f"{_env('WHATSAPP_TEMPLATE_PREFIX', 'dd_reminder')}_{tone}_{lang}"


def template_defs():
    """Every template Dues Desk uses, in the shape Meta's template API wants (used by scripts/whatsapp_setup.py)."""
    out = []
    for lang in ('en', 'hi'):
        for tone in TONES:
            out.append({'name': template_name(lang, tone), 'language': lang, 'category': 'UTILITY', 'components': [
                {'type': 'BODY', 'text': BODY[lang][tone], 'example': {'body_text': [EXAMPLE[lang]]}},
                {'type': 'FOOTER', 'text': FOOTER[lang]},
                {'type': 'BUTTONS', 'buttons': [{'type': 'QUICK_REPLY', 'text': b} for b in BUTTONS[lang]]}]})
    return out


def render(lang, tone, params):
    """The exact text the buyer reads (also what is saved in your chat)."""
    text = BODY[lang][tone]
    for i, v in enumerate(params, 1):
        text = text.replace('{{%d}}' % i, v)
    return text


def _param(v):
    """Template variables may not hold line breaks, tabs or long runs of spaces."""
    return re.sub(r'\s+', ' ', str(v)).strip()[:200] or '-'


def _inr(n):
    n = round(float(n), 2)
    whole, frac = divmod(round(n * 100), 100)
    s = str(int(whole))
    head, tail = s[:-3], s[-3:]
    head = re.sub(r'(\d)(?=(\d\d)+$)', r'\1,', head)
    out = (head + ',' + tail) if head else tail
    return out + (f'.{int(frac):02d}' if frac else '')


def _date(d, lang):
    d = d.date() if hasattr(d, 'date') else d
    return f'{d.day} {MONTHS_HI[d.month - 1]} {d.year}' if lang == 'hi' else f"{d.day} {d.strftime('%b')} {d.year}"


def reminder_params(lang, due, settings):
    """The 7 template variables for one due. Never invents a UPI id: without a saved one the text says 'as usual'."""
    prof, ctl = settings.get('profile') or {}, settings.get('controls') or {}
    shop = prof.get('shop') or prof.get('name') or ('हमारी दुकान' if lang == 'hi' else 'our shop')
    upi = settings.get('upi') if ctl.get('includeUpi', True) else ''
    if upi:
        pay = f'UPI ID {upi} पर' if lang == 'hi' else f'to UPI ID {upi}'
    else:
        pay = 'हमेशा की तरह' if lang == 'hi' else 'us as usual'
    mine = digits(prof.get('phone'))
    contact = pretty(mine) if mine else ('इसी चैट' if lang == 'hi' else 'us here')
    return [_param(x) for x in (due['buyer'], _inr(due['amount']), due.get('inv') or '-', _date(due['date'], lang), shop, pay, contact)]


# =====================================================================================================================
# the client
# =====================================================================================================================
class WhatsApp:
    def __init__(self):
        self.sessions = lambda: {}            # set by register(): returns {sid: session}
        self.http = None
        self.seen = OrderedDict()             # webhook message ids already handled (Meta retries)
        self.index = OrderedDict()            # wamid -> (sid, chat id): which chat a delivery tick belongs to
        self.pending = OrderedDict()          # ticks that arrived before we saved the message
        self.hour = {}                        # sid -> send times (rate limit)
        self.tpl_log = {}                     # phone -> reminder times (rate limit)
        self.tasks = set()
        self.last_webhook = None              # when Meta last called POST /webhook/whatsapp (signed)
        self.last_verify = None               # when Meta last completed the webhook handshake

    # ----- config (read on every use, so editing .env + restart is enough) -----
    token = property(lambda self: _env('WHATSAPP_TOKEN'))
    phone_id = property(lambda self: _env('WHATSAPP_PHONE_NUMBER_ID'))
    waba_id = property(lambda self: _env('WHATSAPP_WABA_ID'))
    verify = property(lambda self: _env('WHATSAPP_VERIFY_TOKEN'))
    secret = property(lambda self: _env('WHATSAPP_APP_SECRET'))
    version = property(lambda self: _env('WHATSAPP_API_VERSION', 'v25.0'))

    @property
    def mode(self):
        if _env('WHATSAPP_DEMO').lower() in ('1', 'true', 'yes'):
            return 'demo'                   # the test-mode switch wins, even when keys are saved: nothing leaves the server
        return 'live' if self.token and self.phone_id else 'off'

    enabled = property(lambda self: self.mode != 'off')

    # ----- chat facts for the browser -----
    @staticmethod
    def phone_of(s, tid):
        p = (((s.get('ws') or {}).get('people')) or {}).get(tid) or {}
        return digits(p.get('phone'))

    def thread_info(self, s, c):
        """Shown in the chat header and decides if the composer can type: {mode, linked, phone, open, until}."""
        if c.get('system'):
            return None
        d, last = self.phone_of(s, c['id']), (c.get('wa') or {}).get('last_in')
        until = None
        if last:
            end = datetime.fromisoformat(last) + WINDOW
            until = _iso(end) if end > datetime.now() else None
        return {'mode': self.mode, 'linked': bool(d and self.enabled), 'phone': pretty(d), 'open': until is not None, 'until': until}

    # ----- limits -----
    def _rate(self, sid, d, template):
        now = time.time()
        if len(self.hour) > 5000:
            self.hour.clear(); self.tpl_log.clear()
        q = self.hour.setdefault(sid, deque())
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= int(_env('WHATSAPP_MAX_PER_HOUR', '40')):
            raise WAError('rate_limited', 'too many messages this hour')
        if template:
            t = self.tpl_log.setdefault(d, deque())
            while t and now - t[0] > 86400:
                t.popleft()
            if len(t) >= int(_env('WHATSAPP_MAX_REMINDERS_PER_DAY', '3')):
                raise WAError('rate_limited', 'this buyer already got the daily maximum of reminders')
            t.append(now)
        q.append(now)

    # ----- Graph API -----
    async def _graph(self, method, path, **kw):
        if self.http is None:
            self.http = httpx.AsyncClient(timeout=20)
        url = f'https://graph.facebook.com/{self.version}/{path}'
        try:
            r = await self.http.request(method, url, headers={'Authorization': f'Bearer {self.token}'}, **kw)
        except httpx.HTTPError as e:
            raise WAError('network', str(e)[:120])
        try:
            j = r.json()
        except ValueError:
            j = {}
        if r.status_code >= 400:
            e = j.get('error') or {}
            gc = e.get('code')
            detail = ((e.get('error_data') or {}).get('details') or e.get('message') or r.text)[:200]
            log.warning('WhatsApp API %s %s -> %s %s', method, path.split('/')[-1], r.status_code, detail)
            raise WAError(GRAPH_ERRORS.get(gc, 'wa_error'), detail, gc)
        return j

    async def _post(self, payload):
        j = await self._graph('POST', f'{self.phone_id}/messages', json={'messaging_product': 'whatsapp', 'recipient_type': 'individual', **payload})
        return j['messages'][0]['id']

    async def _upload(self, name, data, mime):
        j = await self._graph('POST', f'{self.phone_id}/media', data={'messaging_product': 'whatsapp', 'type': mime}, files={'file': (name, data, mime)})
        return j['id']

    # ----- sending (each one saves the message in the chat itself, so a tick can never arrive before the message) -----
    def _target(self, s, c):
        d = self.phone_of(s, c['id'])
        if not d:
            raise WAError('no_phone')
        if not self.enabled:
            raise WAError('off')
        return d

    def _saved(self, sid, c, msg, wamid, channel, extra=None):
        now = datetime.now()
        msg['wa'] = {'id': wamid, 'status': 'sent', 'channel': channel, **(extra or {})}
        c['messages'].append(msg)
        c.setdefault('wa', {})['last_out'] = _iso(now)
        self.index[wamid] = (sid, c['id'])
        while len(self.index) > 20000:
            self.index.popitem(last=False)
        w = self.sessions().get(sid, {}).get('ws')
        if w is not None:
            touch(w)
        if wamid.startswith('demo.'):
            t = asyncio.get_running_loop().create_task(self._demo_ticks(wamid))
            self.tasks.add(t); t.add_done_callback(self.tasks.discard)
        elif wamid in self.pending:
            st, err = self.pending.pop(wamid)
            self._status(wamid, st, err)

    async def _demo_ticks(self, wamid):
        for status, delay in (('delivered', 2), ('read', 5)):
            await asyncio.sleep(delay)
            self._status(wamid, status)

    async def send_text(self, sid, s, c, msg):
        d = self._target(s, c)
        if not self.thread_info(s, c)['open']:
            raise WAError('window_closed')
        self._rate(sid, d, False)
        wamid = 'demo.' + uuid.uuid4().hex if self.mode == 'demo' else await self._post({'to': d, 'type': 'text', 'text': {'body': msg['text'], 'preview_url': False}})
        self._saved(sid, c, msg, wamid, 'text')

    async def send_reminder(self, sid, s, c, msg, lang, tone, params):
        d = self._target(s, c)
        self._rate(sid, d, True)
        name = template_name(lang, tone)
        if self.mode == 'demo':
            wamid = 'demo.' + uuid.uuid4().hex
        else:
            wamid = await self._post({'to': d, 'type': 'template', 'template': {'name': name, 'language': {'code': lang}, 'components': [
                {'type': 'body', 'parameters': [{'type': 'text', 'text': p} for p in params]},
                *({'type': 'button', 'sub_type': 'quick_reply', 'index': str(i), 'parameters': [{'type': 'payload', 'payload': pl}]}
                  for i, pl in enumerate(PAYLOADS))]}})
        self._saved(sid, c, msg, wamid, 'template', {'template': name})

    async def send_file(self, sid, s, c, msg, name, data):
        d = self._target(s, c)
        if not self.thread_info(s, c)['open']:
            raise WAError('window_closed')
        mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        if mime not in DOC_MIME | IMG_MIME:
            raise WAError('file_type')
        self._rate(sid, d, False)
        if self.mode == 'demo':
            wamid = 'demo.' + uuid.uuid4().hex
        else:
            mid = await self._upload(name, data, mime)
            body = {'to': d, 'type': 'image', 'image': {'id': mid}} if mime in IMG_MIME else {'to': d, 'type': 'document', 'document': {'id': mid, 'filename': name}}
            wamid = await self._post(body)
        self._saved(sid, c, msg, wamid, 'file')

    async def mark_read(self, c):
        """Blue ticks on the buyer's phone once you open the chat (best effort)."""
        last = next((m for m in reversed(c['messages']) if m['from'] == 'them' and (m.get('wa') or {}).get('id') and not m['wa'].get('read')), None)
        if not last:
            return
        last['wa']['read'] = True
        if self.mode == 'live':
            try:
                await self._post({'status': 'read', 'message_id': last['wa']['id']})
            except WAError as e:
                log.info('read receipt not sent: %s', e)

    # ----- ticks from Meta (or from the demo timer) -----
    def _status(self, wamid, status, err=None, user_id=None):
        ref = self.index.get(wamid)
        s = self.sessions().get(ref[0]) if ref else None
        c = ((s or {}).get('ws') or {}).get('chats', {}).get(ref[1]) if ref else None
        if not c:
            self.pending[wamid] = (status, err)
            while len(self.pending) > 500:
                self.pending.popitem(last=False)
            return
        if user_id:
            c.setdefault('wa', {})['user_id'] = user_id
        for m in reversed(c['messages']):
            info = m.get('wa') or {}
            if info.get('id') != wamid:
                continue
            if status == 'failed':
                if info.get('status') == 'failed':
                    return
                info.update(status='failed', err=err or {})
                self._note(s['ws'], 'note_wa_failed', buyer=c['name'])
            elif RANK.get(status, -1) > RANK.get(info.get('status'), 0) and info.get('status') != 'failed':
                info['status'] = status
            else:
                return
            touch(s['ws'])
            return

    @staticmethod
    def _note(w, key, **p):
        c = w['chats'].get(SUPPORT)
        if c is not None:
            c['messages'].append({'id': _id('m'), 'from': 'system', 'kind': 'text', 'key': key, 'p': p, 'at': _iso(datetime.now())})
            c['unread'] += 1

    # ----- replies from buyers -----
    def _route(self, phone, uid):
        """Which session and chat does a message from this phone (or BSUID) belong to? The one you last wrote to wins."""
        best = None
        for sid, s in list(self.sessions().items()):
            w = s.get('ws') or {}
            for tid, p in (w.get('people') or {}).items():
                c = (w.get('chats') or {}).get(tid) or {}
                if (phone and digits(p.get('phone')) == phone) or (uid and (c.get('wa') or {}).get('user_id') == uid):
                    last = (c.get('wa') or {}).get('last_out') or ''
                    if best is None or last > best[0]:
                        best = (last, sid, s, w, tid, p)
        return best[1:] if best else None

    @staticmethod
    def _body(m):
        t = m.get('type')
        if t == 'text':
            return (m.get('text') or {}).get('body', ''), None
        if t == 'button':
            b = m.get('button') or {}
            return b.get('text', ''), b.get('payload')
        if t == 'interactive':
            i = m.get('interactive') or {}
            r = i.get('button_reply') or i.get('list_reply') or {}
            return r.get('title', ''), r.get('id')
        labels = {'image': '📷 Photo', 'video': '🎥 Video', 'audio': '🎤 Voice message', 'document': '📄 Document', 'sticker': 'Sticker',
                  'location': '📍 Location', 'contacts': '👤 Contact'}
        if t in labels:
            cap = (m.get(t) or {}).get('caption') if isinstance(m.get(t), dict) else ''
            return labels[t] + (f'\n{cap}' if cap else '') + ('\n(open WhatsApp to view it)' if t in ('image', 'video', 'audio', 'document') else ''), None
        if t == 'reaction':
            return None, None
        return '[This message type is not supported here]', None

    def handle(self, payload):
        for entry in payload.get('entry') or []:
            for ch in entry.get('changes') or []:
                field, v = ch.get('field'), ch.get('value') or {}
                if field == 'messages':
                    self._messages(v)
                elif field in ('message_template_status_update', 'phone_number_name_update', 'phone_number_quality_update', 'account_update', 'template_category_update'):
                    log.info('WhatsApp notice %s: %s', field, json.dumps(v)[:300])

    def _messages(self, v):
        meta = v.get('metadata') or {}
        if self.mode == 'live' and meta.get('phone_number_id') and str(meta['phone_number_id']) != self.phone_id:
            return
        contacts = v.get('contacts') or []
        for m in v.get('messages') or []:
            wamid = m.get('id')
            if not wamid or wamid in self.seen:
                continue
            self.seen[wamid] = 1
            while len(self.seen) > 5000:
                self.seen.popitem(last=False)
            phone = re.sub(r'\D', '', str(m.get('from') or '')) or re.sub(r'\D', '', str((contacts[0] if contacts else {}).get('wa_id') or ''))
            uid = m.get('from_user_id') or m.get('user_id') or next((x.get('user_id') for x in contacts if x.get('user_id')), None)
            text, payload = self._body(m)
            if text is None:
                continue
            hit = self._route(phone, uid)
            if not hit:
                log.info('message from %s ignored: no Dues Desk chat has this number', _last4(phone))
                continue
            sid, s, w, tid, p = hit
            c = w['chats'].setdefault(tid, {'id': tid, 'name': p.get('name', ''), 'system': False, 'unread': 0, 'sample': False, 'messages': []})
            try:
                at = datetime.fromtimestamp(int(m.get('timestamp') or time.time()))
            except (ValueError, OSError):
                at = datetime.now()
            info = {'id': wamid}
            if payload in PAYLOADS:
                info['quick'] = payload
            c['messages'].append({'id': _id('m'), 'from': 'them', 'kind': 'text', 'text': text, 'at': _iso(at), 'wa': info})
            c['unread'] += 1
            wa = c.setdefault('wa', {})
            wa['last_in'] = _iso(at)
            if uid:
                wa['user_id'] = uid
            key = {'ALREADY_PAID': 'note_wa_paid', 'NEED_TIME': 'note_wa_time', 'PAY_TODAY': 'note_wa_today'}.get(payload)
            if key:
                self._note(w, key, buyer=c['name'])
            touch(w)
        for st in v.get('statuses') or []:
            status, wamid = st.get('status'), st.get('id')
            if status in ('sent', 'delivered', 'read'):
                self._status(wamid, status, user_id=st.get('recipient_user_id'))
            elif status == 'failed':
                e = (st.get('errors') or [{}])[0]
                self._status(wamid, 'failed', {'code': e.get('code'), 'kind': GRAPH_ERRORS.get(e.get('code'), 'wa_error'), 'title': e.get('title') or e.get('message') or ''})

    def signature_ok(self, raw, header):
        if not self.secret:
            return self.mode == 'demo'      # live mode never accepts unsigned calls
        want = 'sha256=' + hmac.new(self.secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, header or '')


wa = WhatsApp()


# =====================================================================================================================
# the OWNER's setup page (/whatsapp): save keys into .env, test them, check / submit the templates. Suppliers never see it.
# =====================================================================================================================
def save_env(updates):
    """Put KEY=value lines into .env (keeps every other line, and the file's own line endings) and use them right away."""
    text = ENV_PATH.read_bytes().decode('utf-8') if ENV_PATH.exists() else ''     # bytes, so Windows line endings are seen
    nl = '\r\n' if '\r\n' in text else '\n'
    lines, done = text.splitlines(), set()
    for i, line in enumerate(lines):
        m = re.match(r'\s*([A-Z0-9_]+)\s*=', line)
        if m and m.group(1) in updates:
            lines[i] = f'{m.group(1)}={updates[m.group(1)]}'
            done.add(m.group(1))
    lines += [f'{k}={v}' for k, v in updates.items() if k not in done]
    ENV_PATH.write_bytes((nl.join(lines) + nl).encode('utf-8'))
    for k, v in updates.items():
        os.environ[k] = v


def _local(request):
    """The owner's setup page can change secrets, so it only answers the computer that runs Dues Desk (suppliers never see it).
    Running in Docker? Add WHATSAPP_SETUP_OPEN=1 to .env while you set up, and remove it afterwards."""
    if _env('WHATSAPP_SETUP_OPEN').lower() in ('1', 'true', 'yes'):
        return True
    return (request.client.host if request.client else '') in ('127.0.0.1', '::1', 'localhost', 'testclient')


def _config(request):
    return {'mode': wa.mode, 'local': _local(request), 'tokenSet': bool(wa.token), 'phoneId': wa.phone_id, 'wabaId': wa.waba_id,
            'secretSet': bool(wa.secret), 'verifyToken': wa.verify, 'webhookPath': '/webhook/whatsapp',
            'lastWebhook': wa.last_webhook, 'lastVerify': wa.last_verify}


async def _template_status():
    got = await wa._graph('GET', f'{wa.waba_id}/message_templates', params={'fields': 'name,language,status', 'limit': 100})
    have = {(t['name'], t['language']): t['status'] for t in got.get('data', [])}
    return [{'name': d['name'], 'language': d['language'], 'status': have.get((d['name'], d['language']), 'NOT_SUBMITTED')} for d in template_defs()]


def _why(e):
    """A WAError from a connection test -> one short word the page can explain."""
    if e.code == 'bad_token':
        return 'bad_token'
    if e.code == 'wa_error' and e.graph_code in (100, 33):
        return 'bad_id'
    return e.code


# =====================================================================================================================
# routes: the two URLs Meta calls, and the connect page
# =====================================================================================================================
def register(app, get_sessions):
    """Adds GET/POST /webhook/whatsapp (Meta) and GET /api/whatsapp/status (the browser)."""
    wa.sessions = get_sessions

    @app.get('/webhook/whatsapp')
    async def webhook_verify(request: Request):
        q = request.query_params       # Meta calls this once, when you press "Verify and save" in the app dashboard
        if q.get('hub.mode') == 'subscribe' and wa.verify and hmac.compare_digest(q.get('hub.verify_token', ''), wa.verify):
            wa.last_verify = _iso(datetime.now())
            return PlainTextResponse(q.get('hub.challenge', ''))
        return PlainTextResponse('forbidden', status_code=403)

    @app.post('/webhook/whatsapp')
    async def webhook_receive(request: Request):
        raw = await request.body()
        if not wa.signature_ok(raw, request.headers.get('x-hub-signature-256')):
            log.warning('WhatsApp webhook rejected: bad or missing signature (is WHATSAPP_APP_SECRET set?)')
            return PlainTextResponse('bad signature', status_code=403)
        wa.last_webhook = _iso(datetime.now())
        try:
            payload = json.loads(raw)
        except ValueError:
            return PlainTextResponse('bad json', status_code=400)
        try:
            wa.handle(payload)
        except Exception:                          # always answer 200, otherwise Meta keeps retrying the same call
            log.exception('WhatsApp webhook handling failed')
        return PlainTextResponse('ok')

    @app.get('/api/whatsapp/status')
    def whatsapp_status():
        return JSONResponse({'mode': wa.mode})

    # ----- the "Connect WhatsApp" page (/whatsapp) -----
    @app.get('/api/whatsapp/config')
    def config_get(request: Request):
        return _config(request)

    @app.post('/api/whatsapp/config')
    async def config_set(request: Request):
        if not _local(request):
            return JSONResponse({'error': 'local_only'}, status_code=403)
        try:
            j = await request.json()
        except ValueError:
            return JSONResponse({'error': 'bad_input'}, status_code=400)
        if j.get('demo') is True:                                   # back to test mode: nothing is sent to phones
            save_env({'WHATSAPP_DEMO': '1'})
            return _config(request)
        token, phone_id, waba = str(j.get('token') or '').strip(), re.sub(r'\s', '', str(j.get('phoneId') or '')), re.sub(r'\s', '', str(j.get('wabaId') or ''))
        secret = str(j.get('secret') or '').strip()
        if (token and not re.fullmatch(r'[\w.\-]{20,600}', token)) or not re.fullmatch(r'\d{8,20}', phone_id) or not re.fullmatch(r'\d{8,20}', waba) \
                or (secret and not re.fullmatch(r'[0-9a-fA-F]{16,64}', secret)) or (not token and not wa.token):
            return JSONResponse({'error': 'bad_input'}, status_code=400)
        up = {'WHATSAPP_PHONE_NUMBER_ID': phone_id, 'WHATSAPP_WABA_ID': waba, 'WHATSAPP_DEMO': ''}
        if token:
            up['WHATSAPP_TOKEN'] = token
        if secret:
            up['WHATSAPP_APP_SECRET'] = secret
        if not wa.verify:
            up['WHATSAPP_VERIFY_TOKEN'] = secrets.token_urlsafe(24)
        save_env(up)
        return _config(request)

    @app.get('/api/whatsapp/test')
    async def config_test():
        """Asks Meta who this token and phone number id are. Proves the keys work before anyone presses Remind."""
        if wa.mode != 'live':
            return {'ok': False, 'reason': 'not_connected'}
        try:
            j = await wa._graph('GET', wa.phone_id, params={'fields': 'display_phone_number,verified_name,name_status,quality_rating,messaging_limit_tier'})
        except WAError as e:
            return {'ok': False, 'reason': _why(e), 'detail': e.detail}
        return {'ok': True, 'number': j.get('display_phone_number'), 'name': j.get('verified_name'), 'nameStatus': j.get('name_status'),
                'quality': j.get('quality_rating'), 'tier': j.get('messaging_limit_tier')}

    @app.get('/api/whatsapp/templates')
    async def templates_get():
        if wa.mode != 'live' or not wa.waba_id:
            return {'ok': False, 'reason': 'not_connected', 'templates': [{'name': d['name'], 'language': d['language'], 'status': 'NOT_SUBMITTED'} for d in template_defs()]}
        try:
            return {'ok': True, 'templates': await _template_status()}
        except WAError as e:
            return {'ok': False, 'reason': _why(e), 'detail': e.detail, 'templates': []}

    @app.post('/api/whatsapp/templates')
    async def templates_submit(request: Request):
        """Sends the 6 reminder templates that are not on Meta yet. Meta then reviews them (minutes to a day)."""
        if not _local(request):
            return JSONResponse({'error': 'local_only'}, status_code=403)
        if wa.mode != 'live' or not wa.waba_id:
            return JSONResponse({'error': 'not_connected'}, status_code=409)
        try:
            have = {(t['name'], t['language']) for t in await _template_status() if t['status'] != 'NOT_SUBMITTED'}
        except WAError as e:
            return JSONResponse({'error': _why(e), 'detail': e.detail}, status_code=502)
        results = []
        for d in template_defs():
            if (d['name'], d['language']) in have:
                results.append({'name': d['name'], 'language': d['language'], 'result': 'exists'})
                continue
            try:
                await wa._graph('POST', f'{wa.waba_id}/message_templates', json=d)
                results.append({'name': d['name'], 'language': d['language'], 'result': 'submitted'})
            except WAError as e:
                results.append({'name': d['name'], 'language': d['language'], 'result': 'failed', 'detail': e.detail})
        return {'results': results, 'templates': await _template_status()}

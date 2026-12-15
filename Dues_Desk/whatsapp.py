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

Where the chats live
  logged in   chats are in the database (db/). The webhook (Meta calls it with no login) finds the owner of a buyer's phone in
              the wa_contacts table and files the event in wa_events; the shopkeeper's next request applies it to their chat
              (db/whatsapp_store.py, db/middleware.py). Restarts, several workers and several servers are all fine. The hourly /
              daily sending limits count wa_messages rows, so they survive restarts too.
  logged out  the demo keeps everything in memory (session['ws']) exactly as before: a restart clears it.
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
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path

import httpx        #type: ignore 
from fastapi import Request      #type: ignore 
from fastapi.responses import JSONResponse, PlainTextResponse       #type: ignore 

from lang_south import MO as SOUTH_MO, SOUTH  # noqa: E402  (month names for Telugu / Tamil / Kannada reminders)

log = logging.getLogger('dues-desk.whatsapp')

# --- database mode (see db/whatsapp_store.py). With logged-in users the chats live in PostgreSQL, so three things are no longer kept
# in this process: the "which chat does this delivery tick belong to" list, the sending limits, and where a buyer's reply goes.
SCOPE = ContextVar('wa_scope', default=None)         # {session key: session}: apply a stored event to exactly one shopkeeper
RATE = ContextVar('wa_rate', default=None)           # sending counts read from the database for the request in progress
SENT = ContextVar('wa_sent', default=None)           # messages sent during this request; the database layer saves them with the chat


def _key(sid):
    """A logged-in user's session is keyed by their account, not by the sid the browser sends (the browser can send anything)."""
    try:
        from db.middleware import session_key
        return session_key(sid)
    except ImportError:
        return sid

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
BODY['te'] = {
    'gentle': 'నమస్తే {{1}} గారు, {{5}} నుండి ఒక సున్నితమైన రిమైండర్: ఇన్వాయిస్ {{3}} కు ₹{{2}} చెల్లింపు {{4}} నాటికి చేయాల్సి ఉంది. వీలైనప్పుడు {{6}} చెల్లించండి లేదా ఈ సందేశానికి సమాధానం ఇవ్వండి. సహాయం కోసం {{7}} ను సంప్రదించండి. ధన్యవాదాలు!',
    'firm': 'నమస్తే {{1}} గారు, {{5}} కు ఇన్వాయిస్ {{3}} కింద ₹{{2}} చెల్లింపు ఇంకా పెండింగ్‌లో ఉంది. ఇది {{4}} నాటికి చెల్లించాల్సింది. దయచేసి ఈ రోజే {{6}} చెల్లించండి, లేదా ఎప్పుడు చెల్లించగలరో ఈ సందేశానికి సమాధానంగా చెప్పండి. సహాయం కోసం {{7}} ను సంప్రదించండి.',
    'final': 'నమస్తే {{1}} గారు, ఇది {{5}} నుండి ₹{{2}} (ఇన్వాయిస్ {{3}}, గడువు {{4}}) కోసం చివరి రిమైండర్. దయచేసి ఈ రోజే {{6}} చెల్లించండి, లేదా ఈ సందేశానికి సమాధానం ఇచ్చి తేదీని నిర్ధారించండి. సహాయం కోసం {{7}} ను సంప్రదించండి.'}
BODY['ta'] = {
    'gentle': 'வணக்கம் {{1}}, {{5}} சார்பாக ஒரு நினைவூட்டல்: இன்வாய்ஸ் {{3}} க்கான ₹{{2}} கட்டணம் {{4}} அன்று செலுத்தியிருக்க வேண்டும். வசதியானபோது {{6}} செலுத்துங்கள் அல்லது இந்தச் செய்திக்குப் பதிலளியுங்கள். உதவிக்கு {{7}} ஐத் தொடர்பு கொள்ளுங்கள். நன்றி!',
    'firm': 'வணக்கம் {{1}}, {{5}} க்கு இன்வாய்ஸ் {{3}} இன் ₹{{2}} கட்டணம் இன்னும் நிலுவையில் உள்ளது. இது {{4}} அன்றே செலுத்தியிருக்க வேண்டும். தயவுசெய்து இன்றே {{6}} செலுத்துங்கள், அல்லது எப்போது செலுத்த முடியும் என்று இந்தச் செய்திக்குப் பதிலளித்துச் சொல்லுங்கள். உதவிக்கு {{7}} ஐத் தொடர்பு கொள்ளுங்கள்.',
    'final': 'வணக்கம் {{1}}, இது {{5}} சார்பாக ₹{{2}} (இன்வாய்ஸ் {{3}}, கடைசி தேதி {{4}}) தொகைக்கான இறுதி நினைவூட்டல். தயவுசெய்து இன்றே {{6}} செலுத்துங்கள் அல்லது இந்தச் செய்திக்குப் பதிலளித்து தேதியை உறுதிப்படுத்துங்கள். உதவிக்கு {{7}} ஐத் தொடர்பு கொள்ளுங்கள்.'}
BODY['kn'] = {
    'gentle': 'ನಮಸ್ಕಾರ {{1}} ಅವರೇ, {{5}} ಕಡೆಯಿಂದ ಒಂದು ರಿಮೈಂಡರ್: ಇನ್‌ವಾಯ್ಸ್ {{3}} ರ ₹{{2}} ಪಾವತಿ {{4}} ರ ಒಳಗೆ ಆಗಬೇಕಿತ್ತು. ಅನುಕೂಲವಾದಾಗ {{6}} ಪಾವತಿಸಿ ಅಥವಾ ಈ ಸಂದೇಶಕ್ಕೆ ಉತ್ತರಿಸಿ. ಸಹಾಯಕ್ಕಾಗಿ {{7}} ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ. ಧನ್ಯವಾದಗಳು!',
    'firm': 'ನಮಸ್ಕಾರ {{1}} ಅವರೇ, {{5}} ಗೆ ಇನ್‌ವಾಯ್ಸ್ {{3}} ರ ₹{{2}} ಪಾವತಿ ಇನ್ನೂ ಬಾಕಿ ಇದೆ. ಇದು {{4}} ರ ಒಳಗೆ ಆಗಬೇಕಿತ್ತು. ದಯವಿಟ್ಟು ಇಂದೇ {{6}} ಪಾವತಿಸಿ, ಅಥವಾ ಯಾವಾಗ ಪಾವತಿಸಬಹುದು ಎಂದು ಈ ಸಂದೇಶಕ್ಕೆ ಉತ್ತರಿಸಿ ತಿಳಿಸಿ. ಸಹಾಯಕ್ಕಾಗಿ {{7}} ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ.',
    'final': 'ನಮಸ್ಕಾರ {{1}} ಅವರೇ, ಇದು {{5}} ಕಡೆಯಿಂದ ₹{{2}} (ಇನ್‌ವಾಯ್ಸ್ {{3}}, ಗಡುವು {{4}}) ಪಾವತಿಯ ಕೊನೆಯ ರಿಮೈಂಡರ್. ದಯವಿಟ್ಟು ಇಂದೇ {{6}} ಪಾವತಿಸಿ ಅಥವಾ ಈ ಸಂದೇಶಕ್ಕೆ ಉತ್ತರಿಸಿ ದಿನಾಂಕ ದೃಢಪಡಿಸಿ. ಸಹಾಯಕ್ಕಾಗಿ {{7}} ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ.'}
FOOTER = {'en': 'Sent via Dues Desk', 'hi': 'Dues Desk के ज़रिए भेजा गया', 'te': 'Dues Desk ద్వారా పంపబడింది', 'ta': 'Dues Desk மூலம் அனுப்பப்பட்டது', 'kn': 'Dues Desk ಮೂಲಕ ಕಳುಹಿಸಲಾಗಿದೆ'}
BUTTONS = {'en': ["I'll pay today", 'Need more time', 'Already paid'], 'hi': ['आज भेजता हूँ', 'थोड़ा समय चाहिए', 'भुगतान हो चुका'],   # Meta allows 25 characters per button
           'te': ['ఈ రోజే చెల్లిస్తాను', 'కొంచెం సమయం కావాలి', 'ఇప్పటికే చెల్లించాను'], 'ta': ['இன்றே செலுத்துகிறேன்', 'சிறிது நேரம் வேண்டும்', 'ஏற்கனவே செலுத்தினேன்'], 'kn': ['ಇಂದೇ ಪಾವತಿಸುತ್ತೇನೆ', 'ಸ್ವಲ್ಪ ಸಮಯ ಬೇಕು', 'ಈಗಾಗಲೇ ಪಾವತಿಸಿದ್ದೇನೆ']}
EXAMPLE = {'en': ['Ramesh Textiles', '25,000', 'INV-2026-001', '19 Dec 2026', 'Sai Traders', 'to UPI ID saitraders@upi', '+91 98765 43210'],
           'hi': ['रमेश टेक्सटाइल्स', '25,000', 'INV-2026-001', '19 दिसंबर 2026', 'साई ट्रेडर्स', 'UPI ID saitraders@upi पर', '+91 98765 43210'],
           'te': ['రమేష్ టెక్స్‌టైల్స్', '25,000', 'INV-2026-001', '19 డిసెంబర్ 2026', 'సాయి ట్రేడర్స్', 'UPI ID saitraders@upi ద్వారా', '+91 98765 43210'],
           'ta': ['ரமேஷ் டெக்ஸ்டைல்ஸ்', '25,000', 'INV-2026-001', '19 டிசம்பர் 2026', 'சாய் டிரேடர்ஸ்', 'UPI ID saitraders@upi மூலம்', '+91 98765 43210'],
           'kn': ['ರಮೇಶ್ ಟೆಕ್ಸ್‌ಟೈಲ್ಸ್', '25,000', 'INV-2026-001', '19 ಡಿಸೆಂಬರ್ 2026', 'ಸಾಯಿ ಟ್ರೇಡರ್ಸ್', 'UPI ID saitraders@upi ಮೂಲಕ', '+91 98765 43210']}
LANGS = ('en', 'hi', 'te', 'ta', 'kn')   # one set of Meta templates per language (template name ends with the language code)
# the little phrases that fill {{5}} {{6}} {{7}} when the shopkeeper has not set a shop name / UPI id / phone: (our shop, 'to UPI ID {upi}', as usual, this chat)
PHRASES = {'en': ('our shop', 'to UPI ID {upi}', 'us as usual', 'us here'), 'hi': ('हमारी दुकान', 'UPI ID {upi} पर', 'हमेशा की तरह', 'इसी चैट'),
           'te': ('మా దుకాణం', 'UPI ID {upi} ద్వారా', 'ఎప్పటిలాగే', 'ఇదే చాట్‌లో'), 'ta': ('எங்கள் கடை', 'UPI ID {upi} மூலம்', 'வழக்கம்போல்', 'இந்த உரையாடலில்'),
           'kn': ('ನಮ್ಮ ಅಂಗಡಿ', 'UPI ID {upi} ಮೂಲಕ', 'ಎಂದಿನಂತೆ', 'ಇದೇ ಚಾಟ್‌ನಲ್ಲಿ')}
MONTHS_HI = ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर']


def template_name(lang, tone):
    return f"{_env('WHATSAPP_TEMPLATE_PREFIX', 'dd_reminder')}_{tone}_{lang}"


def template_defs():
    """Every template Dues Desk uses, in the shape Meta's template API wants (used by scripts/whatsapp_setup.py)."""
    out = []
    for lang in LANGS:
        for tone in TONES:
            out.append({'name': template_name(lang, tone), 'language': lang, 'category': 'UTILITY', 'components': [
                {'type': 'BODY', 'text': BODY[lang][tone], 'example': {'body_text': [EXAMPLE[lang]]}},
                {'type': 'FOOTER', 'text': FOOTER[lang]},
                {'type': 'BUTTONS', 'buttons': [{'type': 'QUICK_REPLY', 'text': b} for b in BUTTONS[lang]]}]})
    return out


def render(lang, tone, params):
    """The exact text the buyer reads (also what is saved in your chat)."""
    text = (BODY.get(lang) or BODY['en'])[tone]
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
    if lang == 'hi':
        return f'{d.day} {MONTHS_HI[d.month - 1]} {d.year}'
    if lang in SOUTH:
        return f'{d.day} {SOUTH_MO[lang][d.month - 1]} {d.year}'
    return f"{d.day} {d.strftime('%b')} {d.year}"


def reminder_params(lang, due, settings):
    """The 7 template variables for one due. Never invents a UPI id: without a saved one the text says 'as usual'."""
    prof, ctl = settings.get('profile') or {}, settings.get('controls') or {}
    lang = lang if lang in LANGS else 'en'
    ph_shop, ph_upi, ph_usual, ph_chat = PHRASES[lang]
    shop = prof.get('shop') or prof.get('name') or ph_shop
    upi = settings.get('upi') if ctl.get('includeUpi', True) else ''
    pay = ph_upi.format(upi=upi) if upi else ph_usual
    mine = digits(prof.get('phone'))
    contact = pretty(mine) if mine else ph_chat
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
        self.inbox = None                     # database inbox (db/whatsapp_store.py); None = chats only live in memory, as before

    def _sessions(self):
        return SCOPE.get() or self.sessions()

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
        sid, db = _key(sid), RATE.get()
        if db is not None:                    # logged-in user: the limits count messages stored in the database, so they hold across restarts and workers
            if db['hour'] + db['now'] >= int(_env('WHATSAPP_MAX_PER_HOUR', '40')):
                raise WAError('rate_limited', 'too many messages this hour')
            if template and db['tpl'].get(d, 0) >= int(_env('WHATSAPP_MAX_REMINDERS_PER_DAY', '3')):
                raise WAError('rate_limited', 'this buyer already got the daily maximum of reminders')
            db['now'] += 1
            if template:
                db['tpl'][d] = db['tpl'].get(d, 0) + 1
            return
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
        sid = _key(sid)
        self.index[wamid] = (sid, c['id'])
        while len(self.index) > 20000:
            self.index.popitem(last=False)
        sent = SENT.get()
        if sent is not None:                  # logged in: remember it in the database too (who owns this wamid, and for the limits)
            sent.append({'wamid': wamid, 'thread': c['id'], 'template': channel == 'template',
                         'phone': self.phone_of(self._sessions().get(sid) or {}, c['id'])})
        w = self._sessions().get(sid, {}).get('ws')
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
            if self.inbox and str((self.index.get(wamid) or ('',))[0]).startswith('u:') and await self.inbox.add_status(wamid, status):
                continue                      # stored in the inbox; the owner's chat updates on their next request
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
        lang = lang if lang in LANGS else 'en'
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
    def _status(self, wamid, status, err=None, user_id=None, ref=None):
        ref = ref or self.index.get(wamid)      # ref = (session key, chat id); the database inbox passes it explicitly
        s = self._sessions().get(ref[0]) if ref else None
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
        for sid, s in list(self._sessions().items()):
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

    @staticmethod
    def _who(m, contacts):
        phone = re.sub(r'\D', '', str(m.get('from') or '')) or re.sub(r'\D', '', str((contacts[0] if contacts else {}).get('wa_id') or ''))
        uid = m.get('from_user_id') or m.get('user_id') or next((x.get('user_id') for x in contacts if x.get('user_id')), None)
        return phone, uid

    # ----- database mode: the webhook only files events; the owner's next request applies them (see db/whatsapp_store.py) -----
    async def ingest(self, payload):
        """POST /webhook/whatsapp. Events for logged-in shopkeepers go to the database inbox; anything else (the logged-out demo)
        is handled in memory exactly as before."""
        if not self.inbox:
            return self.handle(payload)
        rest = {'entry': []}
        for entry in payload.get('entry') or []:
            keep = []
            for ch in entry.get('changes') or []:
                field, v = ch.get('field'), ch.get('value') or {}
                if field != 'messages':
                    keep.append(ch)
                    continue
                meta, contacts = v.get('metadata') or {}, v.get('contacts') or []
                if self.mode == 'live' and meta.get('phone_number_id') and str(meta['phone_number_id']) != self.phone_id:
                    continue
                rest_msgs, rest_st = [], []
                for m in v.get('messages') or []:
                    phone, uid = self._who(m, contacts)
                    if not await self.inbox.add_message(m, phone, uid, meta, contacts):
                        rest_msgs.append(m)
                for st in v.get('statuses') or []:
                    ref = self.index.get(st.get('id'))
                    if (ref and not str(ref[0]).startswith('u:')) or not await self.inbox.add_status_event(st):
                        rest_st.append(st)      # the logged-out demo (or a tick we cannot place yet: it waits in memory like before)
                if rest_msgs or rest_st:
                    keep.append({'field': 'messages', 'value': {**v, 'messages': rest_msgs, 'statuses': rest_st}})
            if keep:
                rest['entry'].append({**entry, 'changes': keep})
        if rest['entry']:
            self.handle(rest)

    def apply_events(self, key, s, events):
        """Apply stored inbox events to one shopkeeper's session (called by the database layer while that user's data is loaded)."""
        tok = SCOPE.set({key: s})
        try:
            for ev in events:
                d = ev['data']
                if ev['kind'] == 'message':
                    self._messages({'metadata': d.get('metadata') or {}, 'contacts': d.get('contacts') or [], 'messages': [d['message']]}, dedupe=False)
                else:
                    st = d.get('status') or {}
                    ref = (key, d['thread']) if d.get('thread') else None
                    if st.get('status') in ('sent', 'delivered', 'read'):
                        self._status(ev['wamid'], st['status'], user_id=st.get('recipient_user_id'), ref=ref)
                    elif st.get('status') == 'failed':
                        e = (st.get('errors') or [{}])[0]
                        self._status(ev['wamid'], 'failed', {'code': e.get('code'), 'kind': GRAPH_ERRORS.get(e.get('code'), 'wa_error'), 'title': e.get('title') or e.get('message') or ''}, ref=ref)
        finally:
            SCOPE.reset(tok)

    def handle(self, payload):
        for entry in payload.get('entry') or []:
            for ch in entry.get('changes') or []:
                field, v = ch.get('field'), ch.get('value') or {}
                if field == 'messages':
                    self._messages(v)
                elif field in ('message_template_status_update', 'phone_number_name_update', 'phone_number_quality_update', 'account_update', 'template_category_update'):
                    log.info('WhatsApp notice %s: %s', field, json.dumps(v)[:300])

    def _messages(self, v, dedupe=True):
        meta = v.get('metadata') or {}
        if self.mode == 'live' and meta.get('phone_number_id') and str(meta['phone_number_id']) != self.phone_id:
            return
        contacts = v.get('contacts') or []
        for m in v.get('messages') or []:
            wamid = m.get('id')
            if not wamid or (dedupe and wamid in self.seen):
                continue
            if dedupe:                        # stored events were already de-duplicated by the database (unique id)
                self.seen[wamid] = 1
                while len(self.seen) > 5000:
                    self.seen.popitem(last=False)
            phone, uid = self._who(m, contacts)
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
            await wa.ingest(payload)
        except Exception as e:
            if getattr(e, 'retry', False):          # the database could not take it: say so, Meta sends the same call again later
                return PlainTextResponse('try again', status_code=503)
            log.exception('WhatsApp webhook handling failed')   # any other bug: answer 200, otherwise Meta keeps retrying the same call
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

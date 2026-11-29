"""Dues Desk (Python). FastAPI owns ALL conversation logic: parsing, state, reminders.
The browser is a thin voice terminal (mic + speaker). No API keys, no database."""
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).parent
app = FastAPI(title='Dues Desk')
SESSIONS = {}  # sid -> conversation state (in memory)

# ---------- parsing (Hindi / English / Hinglish, rule-based) ----------
def norm(s):
    s = unicodedata.normalize('NFC', s).translate(str.maketrans('०१२३४५६७८९', '0123456789'))
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    return s.replace('\u093c', '').replace('\u0901', '\u0902').lower()  # strip nukta, chandrabindu

MULT = {'k': 1e3, 'thousand': 1e3, 'हजार': 1e3, 'hazaar': 1e3, 'hazar': 1e3, 'lakh': 1e5, 'lakhs': 1e5, 'lac': 1e5, 'लाख': 1e5, 'hundred': 100, 'सौ': 100}
WORDS = {'एक': 1, 'दो': 2, 'तीन': 3, 'चार': 4, 'पांच': 5, 'छह': 6, 'सात': 7, 'आठ': 8, 'नौ': 9, 'दस': 10, 'बीस': 20, 'तीस': 30, 'चालीस': 40, 'पचास': 50, 'साठ': 60, 'सत्तर': 70, 'अस्सी': 80, 'नब्बे': 90,
         'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90, 'डेढ': 1.5, 'ढाई': 2.5}
AMT = re.compile(r'(\d+(?:\.\d+)?)(?!\d)\s*(k|thousand|हजार|hazaar|hazar|lakhs?|lac|लाख|hundred|सौ)?(?![^\W\d_])')
NOT_AMT = re.compile(r'\s*(तारीख|tareekh|tarikh|date|दिन|din|days?|हफ्ते|hafte|weeks?|बजे|baje)')

def parse_amount(raw):
    t, found = norm(raw), []
    for m in AMT.finditer(t):  # digits: 40000, 40k, 1.5 lakh, 40 हजार (skips "5 तारीख")
        if not NOT_AMT.match(t, m.end()):
            found.append(float(m.group(1)) * MULT.get(m.group(2), 1))
    total = cur = 0  # words: "चालीस हजार", "forty thousand", "डेढ़ लाख"
    used = seen = False
    for w in re.split(r'[\s,।.]+', t) + ['']:
        if w in WORDS:
            cur = WORDS[w] if WORDS[w] % 1 else cur + WORDS[w]
            seen = True
        elif w in MULT and seen:
            if MULT[w] == 100:
                cur = (cur or 1) * 100
            else:
                total, cur = total + (cur or 1) * MULT[w], 0
            used = True
        else:
            if seen and used:
                found.append(total + cur)
            total = cur = 0
            used = seen = False
    best = max(found, default=0)
    return round(best) if best > 0 else None

DAYS = [['sunday', 'रविवार', 'संडे', 'इतवार', 'ravivar'], ['monday', 'सोमवार', 'मंडे', 'somvar'], ['tuesday', 'मंगलवार', 'ट्यूजडे', 'mangalvar'],
        ['wednesday', 'बुधवार', 'वेडनेसडे', 'budhvar'], ['thursday', 'गुरुवार', 'थर्सडे', 'guruvar'], ['friday', 'शुक्रवार', 'फ्राइडे', 'फ्राईडे', 'shukravar'], ['saturday', 'शनिवार', 'सैटरडे', 'shanivar']]
WD = {'hi': ['रविवार', 'सोमवार', 'मंगलवार', 'बुधवार', 'गुरुवार', 'शुक्रवार', 'शनिवार'], 'en': ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']}
MO = {'hi': ['जनवरी', 'फ़रवरी', 'मार्च', 'अप्रैल', 'मई', 'जून', 'जुलाई', 'अगस्त', 'सितंबर', 'अक्टूबर', 'नवंबर', 'दिसंबर'],
      'en': ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']}

def add_days(now, n):
    return (now + timedelta(days=n)).replace(hour=12, minute=0, second=0, microsecond=0)

def parse_date(raw, now=None, next_if_ambiguous=False):
    """Returns datetime, 'ambiguous' (e.g. "Friday" said on a Friday) or None."""
    now = now or datetime.now()
    tk = [x for x in re.split(r'[\s,।.?!]+', norm(raw)) if x]
    has = lambda *w: any(norm(x) in tk for x in w)
    nxt = has('next', 'अगले', 'अगला', 'agle', 'agla')
    for i, names in enumerate(DAYS):
        if any(norm(n) in tk for n in names):
            diff = (i - now.isoweekday() % 7) % 7
            if diff == 0 and not nxt:
                return add_days(now, 7) if next_if_ambiguous else 'ambiguous'
            diff = diff or 7
            return add_days(now, diff + 7 if nxt else diff)
    if has('परसों', 'parso'): return add_days(now, 2)
    if has('कल', 'kal', 'tomorrow'): return add_days(now, 1)
    if has('आज', 'aaj', 'today'): return add_days(now, 0)
    if nxt and has('हफ्ते', 'hafte', 'week'): return add_days(now, 7)
    return None

def fmt_date(d, lang):
    return f"{WD[lang][d.isoweekday() % 7]}, {d.day} {MO[lang][d.month - 1]}"

REASONS = [norm(x) for x in ['कपड़ा', 'कपड़े', 'क्लॉथ', 'cloth', 'माल', 'सामान', 'goods', 'parts', 'पार्ट्स', 'packaging', 'पैकेजिंग', 'saree', 'साड़ी']]

STOP = r'promised?|promises|promising|will|by|on|due|next|till|until|before|today|tomorrow|aaj|kal|sunday|monday|tuesday|wednesday|thursday|friday|saturday|he|she|they|and|वादा|तक'

def clean_reason(text):  # keep only the purpose: "crackers promises next Tuesday" -> "crackers"
    t = re.sub(r"^(?:(?:it is|it's|this is)\s+)?for\s+(?:the\s+)?", '', text.strip(), flags=re.I)
    t = re.split(r'(?:\s*[,.।]|\s+(?:' + STOP + r')(?=\s|[,.।]|$))', t, maxsplit=1, flags=re.I)[0].strip()
    return ' '.join(t.split()[:4])

def parse_due(raw):
    s = re.sub(r'\s+', ' ', raw).strip()
    buyer = None
    m = re.match(r'^(.+?)\s+(?:को|ko|से|se|ने|ne|owes?|has to pay)(?=\s|$)', s, re.I)
    if m and not re.search(r'\d', m.group(1)) and len(m.group(1).split()) <= 5:
        buyer = m.group(1).strip()
    reason = next((w for w in re.split(r'[\s,।.]+', s) if norm(w) in REASONS), None)
    if not reason:
        f = re.search(r'\bfor\s+(.+)$', s, re.I) or re.search(r'(\S+(?:\s\S+)?)\s+के\s+लिए', s)
        reason = clean_reason(f.group(1)) or None if f else None
    d = parse_date(s)
    return {'buyer': buyer, 'amount': parse_amount(s), 'reason': reason, 'date': d if isinstance(d, datetime) else None, 'amb': d == 'ambiguous'}

def parse_yes_no(raw):
    t = norm(raw)
    if len(t.split()) > 4:  # long speech is not a clear yes/no
        return None
    if re.search(r'(नहीं|नही|nahi|nahin|\bno\b|nope|गलत|galat)', t): return 'no'
    if re.search(r'(हां|\bहा\b|जी|ठीक|सही|\byes\b|yeah|\bok\b|okay|haan|\bji\b|theek|sahi|correct|बिल्कुल)', t): return 'yes'
    return None

TONES = (('gentle', r'gentle|जेंटल|नरम|soft|polite'), ('firm', r'firm|फर्म|सख्त'), ('final', r'final|फाइनल|आखिरी|last'))

def parse_tone(raw):
    t = norm(raw)
    hits = [tone for tone, pat in TONES if re.search(pat, t)]
    return hits[0] if len(hits) == 1 else None  # two tone words at once is not a clear choice

# ---------- spoken copy ----------
inr = lambda n: f"{int(n):,}"
S = {
    'hi': {'yes': 'हाँ', 'no': 'नहीं', 'greet': 'नमस्ते। नया due जोड़ना है, या dues देखने हैं?', 'addHelp': 'बोलिए, जैसे: रमेश ट्रेडर्स को 40,000 देना है, कपड़ा, Friday का वादा है।', 'again': 'ठीक है, पूरी बात दोबारा बोलिए।', 'nudge': 'बोलिए, मैं सुन रहा हूँ।',
           'unclear': 'आवाज़ साफ़ नहीं आई, दोबारा बोलिए।', 'quiet': 'कुछ सुनाई नहीं दिया। माइक फिर दबाइए।', 'askAmount': 'कितनी रकम बाकी है?', 'askBuyer': 'किसकी dues है?', 'askReason': 'यह किस सामान या काम के लिए है?',
           'askDate': 'कब तक देने का वादा है?', 'askDateAmb': 'आज या अगले हफ़्ते?', 'saved': 'सेव हो गया।', 'askRem': 'Reminder भेजूँ?', 'askTone': 'कौन सा tone? gentle, firm या final?',
           'askSend': 'ऐसे भेज दूँ?', 'sent': 'भेज दिया।', 'reply': 'सोमवार को pay कर दूँगा।',
           'ack': lambda b, d: f'{b} ने {d} बोला। उस दिन शाम को याद दिलाऊँगा।',
           'confirm': lambda d, l: f"{d['buyer']}, {inr(d['amount'])} रुपये, {(d['reason'] + ', ') if d['reason'] else ''}{fmt_date(d['date'], l)}. Save करूँ?"},
    'en': {'yes': 'Yes', 'no': 'No', 'greet': 'Hello. Do you want to add a new due, or see your dues?', 'addHelp': 'Say it like: Ramesh Traders owes me 40000 for cloth, promised Friday.', 'again': 'Okay, please say the whole thing again.', 'nudge': 'Go ahead, I am listening.',
           'unclear': 'I could not hear that clearly. Please say it again.', 'quiet': 'I did not hear anything. Tap the mic to try again.', 'askAmount': 'How much is pending?',
           'askBuyer': 'Who owes you?', 'askReason': 'What is this for?', 'askDate': 'By when did they promise to pay?', 'askDateAmb': 'Today, or next week?', 'saved': 'Saved.', 'askRem': 'Send a reminder?',
           'askTone': 'Which tone? Gentle, firm or final?', 'askSend': 'Send it like this?', 'sent': 'Sent.', 'reply': 'I will pay on Monday.',
           'ack': lambda b, d: f'{b} said {d}. I will remind you that evening.',
           'confirm': lambda d, l: f"{d['buyer']}, {inr(d['amount'])} rupees, {(d['reason'] + ', ') if d['reason'] else ''}{fmt_date(d['date'], l)}. Shall I save it?"},
}

def reminder_text(lang, tone, d):
    amt, when, b = '₹' + inr(d['amount']), fmt_date(d['date'], lang), d['buyer']
    if lang == 'hi':
        return {'gentle': f'नमस्ते {b} जी, याद दिलाना था कि {amt} का भुगतान {when} को होना था। जब सुविधा हो, नीचे के लिंक से भेज दीजिए। धन्यवाद!',
                'firm': f'{b} जी, {amt} का भुगतान अभी बाकी है। आपने {when} तक का वादा किया था। कृपया आज ही भुगतान करें।',
                'final': f'{b} जी, यह {amt} के भुगतान का आखिरी रिमाइंडर है। कृपया आज भुगतान करें या बताएँ कि कब कर पाएँगे।'}[tone]
    return {'gentle': f'Hello {b}, a gentle reminder that {amt} was due by {when}. Please pay using the link below when convenient. Thank you!',
            'firm': f'{b}, {amt} is still pending. You promised payment by {when}. Please pay today.',
            'final': f'{b}, this is the final reminder for {amt}. Please pay today or tell us when you can.'}[tone]

# ---------- conversation state machine ----------
FREE = {'greet', 'ask_amount', 'ask_buyer', 'ask_reason', 'ask_date'}  # free-speech steps (no buttons to fall back on)

def seed_dues():  # sample data so the dues list is never empty in the demo
    n = datetime.now()
    return [{'buyer': 'Suresh Textiles', 'alias': 'सुरेश टेक्सटाइल्स', 'amount': 25000, 'reason': 'cloth', 'date': add_days(n, -4), 'sample': True},
            {'buyer': 'Lakshmi Packaging', 'alias': 'लक्ष्मी पैकेजिंग', 'amount': 8000, 'reason': 'packaging', 'date': add_days(n, -1), 'sample': True},
            {'buyer': 'Kumar Auto Parts', 'alias': 'कुमार ऑटो पार्ट्स', 'amount': 12500, 'reason': 'parts', 'date': add_days(n, 2), 'sample': True}]

QUERY = re.compile(r'\b(who|show|list|summary|pending|overdue|promises?|amounts?|how much|what)\b|दिखा|बताओ|बताइए|बताएं|किस|कितन|बकाया|पेंडिंग|वादे|सारे|सभी|कुल|\ball\b|\btotal\b')

def is_query(text):  # a question about existing dues, not a new due
    return parse_amount(text) is None and bool(QUERY.search(norm(text)))

def due_line(x, lang):
    late = x['date'].date() < datetime.now().date()
    if lang == 'hi':
        return f"{x['buyer']}, {inr(x['amount'])} रुपये, {(x['reason'] + ', ') if x.get('reason') else ''}{'देर हो चुकी, ' if late else ''}{fmt_date(x['date'], lang)}।"
    return f"{x['buyer']}, {inr(x['amount'])} rupees, {(x['reason'] + ', ') if x.get('reason') else ''}{'overdue, ' if late else ''}{fmt_date(x['date'], lang)}."

def summary(s, lang):
    hi, dues = lang == 'hi', sorted(s['dues'], key=lambda x: x['date'])
    if not dues:
        return view(s, lang, ['अभी कोई dues नहीं हैं।' if hi else 'No dues yet.'], done=True)
    total = sum(x['amount'] for x in dues)
    say = [f'आपके {len(dues)} dues बाकी हैं, कुल {inr(total)} रुपये।' if hi else f'You have {len(dues)} dues pending, {inr(total)} rupees in total.']
    say += [due_line(x, lang) for x in dues[:3]]  # oldest promise dates first
    return view(s, lang, say, done=True)

SUGGEST = re.compile(r'suggest|recommend|first|priority|सुझाव|पहले|किसे|किसको')

def suggest(s, lang):  # who to chase first: biggest amount x days late
    today = datetime.now().date()
    if not s['dues']:
        return view(s, lang, ['अभी कोई dues नहीं हैं।' if lang == 'hi' else 'No dues yet.'], done=True)
    late = [x for x in s['dues'] if x['date'].date() < today]
    if not late:
        x = min(s['dues'], key=lambda y: y['date'])
        s['only'], s['due'] = x['buyer'], dict(x)
        return view(s, lang, [('कोई देर नहीं है। अगला वादा: ' if lang == 'hi' else 'Nothing is late. Next promise: ') + due_line(x, lang)], done=True)
    x = max(late, key=lambda y: y['amount'] * ((today - y['date'].date()).days + 1))
    days = (today - x['date'].date()).days
    tone = 'final' if days >= 7 else 'firm' if days >= 3 else 'gentle'
    s['only'], s['due'] = x['buyer'], dict(x)
    line = f"सबसे पहले {x['buyer']} को reminder भेजिए। {inr(x['amount'])} रुपये, {days} दिन से देर। {tone} tone ठीक रहेगा।" if lang == 'hi' \
        else f"Remind {x['buyer']} first. {inr(x['amount'])} rupees, {days} days late. A {tone} reminder fits."
    return view(s, lang, [line], done=True)

def find_buyer(s, t):  # match by first word of the English or Hindi name
    for x in s['dues']:
        for n in (x['buyer'], x.get('alias', '')):
            w = norm(n).split()[0] if n else ''
            if len(w) >= 3 and w in t:
                return x
    return None

def route(s, lang, text):  # questions at the start screen; None means it is a new due
    t = norm(text)
    if SUGGEST.search(t):
        return suggest(s, lang)
    if re.search(r'\badd\b|\bnew\b|नया|जोड', t):
        s['due'] = {}
        return view(s, lang, [S[lang]['addHelp']])
    x = find_buyer(s, t)
    if x:  # only this buyer's information
        s['only'], s['due'] = x['buyer'], dict(x)
        return view(s, lang, [due_line(x, lang)], done=True)
    if QUERY.search(t):  # everyone's information
        s['only'], s['due'] = None, {}
        return summary(s, lang)
    return None

def chips(s, lang):
    hi = lang == 'hi'
    top = min(s['dues'], key=lambda x: x['date'])['buyer'] if s['dues'] else None
    out = ['मेरे सारे dues दिखाओ' if hi else 'Show all dues']
    if top:
        out.append(f'{top} दिखाओ' if hi else f'Show {top}')
    return out + ['पहले किसे reminder भेजूँ?' if hi else 'Who should I remind first?', 'नया due जोड़ो' if hi else 'Add a new due']

def new_session(dues=None):
    return {'step': 'greet', 'due': {}, 'fails': 0, 'quiet': 0, 'retry': False, 'rem': None, 'dues': dues if dues is not None else seed_dues()}

def prompt(s, lang):
    L, d, st = S[lang], s['due'], s['step']
    if st == 'confirm':
        return L['confirm'](d, lang)
    if st == 'ask_date':
        return L['askDateAmb'] if d.get('amb') else L['askDate']
    if st == 'greet':
        return L['again'] if s['retry'] else L['greet']
    return L[{'ask_amount': 'askAmount', 'ask_buyer': 'askBuyer', 'ask_reason': 'askReason', 'ask_rem': 'askRem', 'ask_tone': 'askTone', 'ask_send': 'askSend'}[st]]

def view(s, lang, say, **extra):
    d, L = s['due'], S[lang]
    yn = [{'label': L['yes'], 'value': 'yes'}, {'label': L['no'], 'value': 'no'}]
    opts = {'confirm': yn, 'ask_rem': yn, 'ask_send': yn, 'ask_tone': [{'label': t, 'value': t} for t in ('gentle', 'firm', 'final')]}.get(s['step'], [])
    draft = {k: d.get(k) for k in ('buyer', 'amount', 'reason')} | {'date': fmt_date(d['date'], lang) if d.get('date') else None} if any(d.get(k) for k in ('buyer', 'amount', 'reason', 'date')) else None
    dues = [{'buyer': x['buyer'], 'amount': x['amount'], 'date': fmt_date(x['date'], lang), 'replied': x.get('replied', False), 'overdue': x['date'].date() < datetime.now().date(), 'sample': x.get('sample', False)} for x in s['dues'] if s.get('only') in (None, x['buyer'])]
    return dict(say=say, step=s['step'], opts=opts, draft=draft, reminder=s['rem'], dues=dues, chips=chips(s, lang) if s['step'] == 'greet' else [], minWords=1 if s['step'] == 'greet' else 0, **extra)

def advance(s, lang):
    d = s['due']
    s['fails'] = s['quiet'] = 0
    s['step'] = 'ask_amount' if not d.get('amount') else 'ask_buyer' if not d.get('buyer') else 'ask_reason' if not d.get('reason') else 'ask_date' if not d.get('date') else 'confirm'
    return view(s, lang, [prompt(s, lang)])

def miss(s, lang):  # heard something, could not use it
    L = S[lang]
    s['fails'] += 1
    if s['fails'] >= 2 and s['step'] in FREE:  # too many misses: back to home
        s['step'] = 'greet'
        return view(s, lang, [L['quiet']], end=True)
    if s['fails'] >= 2:  # slower repeat; Yes/No buttons are on screen
        return view(s, lang, [L['unclear'], prompt(s, lang)], slow=True)
    return view(s, lang, [L['unclear']])

@app.post('/api/start')
def api_start(j: dict):
    old = SESSIONS.get(j['sid'])
    s = SESSIONS[j['sid']] = new_session(old['dues'] if old else None)
    return view(s, j['lang'], [S[j['lang']]['greet']])

@app.post('/api/turn')
def api_turn(j: dict):
    lang, L = j['lang'], S[j['lang']]
    s = SESSIONS.setdefault(j['sid'], new_session())
    ev, text, st = j.get('event'), (j.get('text') or '').strip(), s['step']
    if ev == 'silence':
        s['quiet'] += 1
        if s['quiet'] >= 2:  # silent twice: back to home
            s['step'] = 'greet'
            return view(s, lang, [L['quiet']], end=True)
        return view(s, lang, [L['nudge']])
    if ev == 'unclear' or not text:
        return miss(s, lang)
    if st == 'greet' and parse_amount(text) is None:
        r = route(s, lang, text)
        if r is not None:
            return r
    d = s['due']
    if st == 'greet':
        s['due'], s['retry'], s['only'] = parse_due(text), False, None
    elif st == 'ask_amount':
        d['amount'] = parse_amount(text)
        if not d['amount']: return miss(s, lang)  # never guess an amount
    elif st == 'ask_buyer':
        d['buyer'] = text
    elif st == 'ask_reason':
        d['reason'] = clean_reason(text) or None
        if not d['reason']: return miss(s, lang)
    elif st == 'ask_date':
        r = parse_date(text)
        if not isinstance(r, datetime): return miss(s, lang)
        d['date'], d['amb'] = r, False
    elif st == 'confirm':
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        if a == 'no':
            s.update(step='greet', retry=True, due={}, fails=0)
            return view(s, lang, [prompt(s, lang)])
        s['dues'].insert(0, dict(d))
        s.update(step='ask_rem', fails=0)
        return view(s, lang, [L['saved'], prompt(s, lang)])
    elif st == 'ask_rem':
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        s.update(step='ask_tone' if a == 'yes' else 'done', fails=0)
        return view(s, lang, [prompt(s, lang)] if a == 'yes' else [], done=a == 'no')
    elif st == 'ask_tone':
        tone = parse_tone(text)
        if not tone: return miss(s, lang)
        s['rem'] = {'tone': tone, 'text': reminder_text(lang, tone, d), 'sentAt': None, 'amount': d['amount']}
        s.update(step='ask_send', fails=0)
        return view(s, lang, [prompt(s, lang)])
    elif st == 'ask_send':
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        if a == 'yes': s['rem']['sentAt'] = datetime.now().strftime('%H:%M')  # sending is simulated
        s['step'] = 'done'
        return view(s, lang, [L['sent']] if a == 'yes' else [], done=True)
    return advance(s, lang)

@app.post('/api/reply')
def api_reply(j: dict):  # step 4: simulated buyer voice reply -> promise date updated
    lang, L = j['lang'], S[j['lang']]
    s = SESSIONS.get(j['sid'])
    if not s or not s['dues']:
        return dict(say=[])
    date = parse_date(L['reply'], next_if_ambiguous=True)
    d = s['dues'][0]
    d['date'], d['replied'] = date, True
    return view(s, lang, [L['reply'], L['ack'](d['buyer'], fmt_date(date, lang))], who=['buyer', 'app'])

def find_index():  # look for index.html anywhere under the app folder (Linux is case-sensitive, Windows is not)
    for f in BASE.rglob('index.html'):
        if not {'.venv', 'node_modules'} & set(f.parts):
            return f
    return None

@app.get('/')
def index():
    f = find_index()
    if f is None:
        return HTMLResponse('<h1>index.html not found</h1><p>Put index.html in a folder named templates, next to app.py.</p>', status_code=500)
    return FileResponse(f)

app.mount('/static', StaticFiles(directory=BASE / 'static'), name='static')

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, port=5000)  # pass the app object so it works from any folder

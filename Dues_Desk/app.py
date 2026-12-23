import logging
import os
import re
import time
import unicodedata
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from db import auth as dbauth, engine as dbengine, middleware as dbmw, otp_store as dbotp, social as dbsocial, store as dbstore
from dotenv import load_dotenv        #type: ignore 
from contextvars import ContextVar
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile          #type: ignore 
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response     #type: ignore 
from fastapi.staticfiles import StaticFiles       #type: ignore 

BASE = Path(__file__).parent
load_dotenv(BASE / '.env')
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)
log = logging.getLogger('dues-desk')

from sarvam import Sarvam, SarvamError, tts_text  # noqa: E402  (after load_dotenv so the key is visible)
from dashboard import build as build_dashboard  # noqa: E402  (numbers for the dashboard page, see dashboard.py)
import dashboard_extras  # noqa: E402  (Calendar, Messages and Invoices pages, see dashboard_extras.py)
import dashboard_more  # noqa: E402  (Activity, Manage, Program, Account and Reports pages, see dashboard_more.py)
import lang_south  # noqa: E402  (Telugu, Tamil, Kannada copy for the voice assistant)
import dashboard_people  # noqa: E402  (Contacts and Goals pages, see dashboard_people.py)
import whatsapp   # noqa: E402  (real WhatsApp delivery + the webhook for buyer replies, see whatsapp.py)
from db import whatsapp_store as dbwastore  # noqa: E402  (real users: PostgreSQL, login, see db/)

sarvam = Sarvam(BASE / '.cache' / 'tts')
SESSIONS = {}  # sid -> conversation state (in memory)
SPOKEN = OrderedDict()  # sentences this server produced; /api/tts only speaks these (stops anyone burning your credits)


# ---------- parsing (Hindi / English / Hinglish, rule-based) ----------
def norm(s):
    s = unicodedata.normalize('NFC', s).translate(str.maketrans('०१२३४५६७८९', '0123456789')).translate(lang_south.DIGITS)
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    return s.replace('\u093c', '').replace('\u0901', '\u0902').lower()  # strip nukta, chandrabindu

import difflib

def close(tok, options, cutoff=0.8, minlen=4):
    """Spelling correction: the option that looks most like tok (or None). Short words must match exactly."""
    if len(tok) < minlen:
        return None
    m = difflib.get_close_matches(tok, options, n=1, cutoff=cutoff)
    return m[0] if m else None

def _norm_keys(d):
    return {norm(k): v for k, v in d.items()}

MULT = {'k': 1e3, 'thousand': 1e3, 'हजार': 1e3, 'hazaar': 1e3, 'hazar': 1e3, 'lakh': 1e5, 'lakhs': 1e5, 'lac': 1e5, 'लाख': 1e5, 'hundred': 100, 'सौ': 100}

# Hindi number words 1..99 (every word is a single token in Hindi, so "पच्चीस हजार" works)
_HI_1_31 = 'एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस'.split()
_HI_32_99 = ('बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ '
             'साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे '
             'इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे').split()
assert len(_HI_1_31) == 31 and len(_HI_32_99) == 68
_HI_ALIASES = {'पाँच': 5, 'छः': 6, 'छे': 6, 'पन्द्रह': 15, 'अट्ठारह': 18, 'बाइस': 22, 'तेइस': 23, 'सताईस': 27, 'सत्ताइस': 27, 'अठाईस': 28, 'अट्ठाइस': 28, 'इकत्तीस': 31, 'तैतीस': 33, 'चौतीस': 34, 'पैतीस': 35,
               'सैतीस': 37, 'चवालीस': 44, 'पैंतालिस': 45, 'पैतालीस': 45, 'तिरपन': 53, 'अठावन': 58, 'पैसठ': 65, 'उन्हत्तर': 69, 'पचत्तर': 75, 'इक्यानबे': 91, 'पंचानवे': 95}
_EN_ONES = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9}
_EN_TEENS = {'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17, 'eighteen': 18, 'nineteen': 19}
_EN_TENS = {'twenty': 20, 'thirty': 30, 'forty': 40, 'fourty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90}
WORDS = {w: i for i, w in enumerate(_HI_1_31, 1)} | {w: i for i, w in enumerate(_HI_32_99, 32)} | _HI_ALIASES | _EN_ONES | _EN_TEENS | _EN_TENS | {'डेढ': 1.5, 'ढाई': 2.5}
WORDS = _norm_keys(WORDS)

# month names (English, Hindi, Roman-Hindi, common short forms)
MONTHS = {1: 'january jan janvari janwari जनवरी', 2: 'february feb febuary farvari pharvari फरवरी', 3: 'march mar मार्च', 4: 'april apr aprail अप्रैल', 5: 'may mai मई', 6: 'june jun जून', 7: 'july jul julai जुलाई',
          8: 'august aug agast अगस्त', 9: 'september sep sept sitambar sitamber सितंबर सितम्बर', 10: 'october oct aktubar aktoobar अक्टूबर अक्तूबर', 11: 'november nov navambar navember नवंबर नवम्बर', 12: 'december dec disambar disember दिसंबर दिसम्बर'}
MONTH = {norm(w): m for m, ws in MONTHS.items() for w in ws.split()}
MONTH.update({norm(n): m for _l in lang_south.SOUTH for m, n in enumerate(lang_south.MO[_l], 1)})  # typed te / ta / kn month names
MONTH_FUZZ = [w for w in MONTH if len(w) >= 5]
MONTH_RE = '(?:' + '|'.join(sorted(map(re.escape, MONTH), key=len, reverse=True)) + ')'

def month_of(tok):
    return MONTH.get(tok) or MONTH.get(close(tok, MONTH_FUZZ, 0.8, 5) or '')

AMT = re.compile(r'(\d+(?:\.\d+)?)(?!\d)\s*(k|thousand|हजार|hazaar|hazar|lakhs?|lac|लाख|hundred|सौ)?(?![^\W\d_])')
NOT_AMT = re.compile(r'\s*(?:तारीख|तारिख|tareekh|tarikh|date|दिन|din|days?|हफ्ते|hafte|weeks?|महीने|mahine|months?|बजे|baje|st\b|nd\b|rd\b|th\b|वीं|' + MONTH_RE + ')')

def parse_amount(raw):
    t, found = norm(raw), []
    t = re.sub(r'(?<![\d.])(?:20\d\d-\d{1,2}-\d{1,2}|\d{1,2}\s*[/\-]\s*\d{1,2}(?:\s*[/\-]\s*\d{2,4})?|\d{1,2}\.\d{1,2}\.\d{2,4})(?!\d)', ' ', t)  # numeric dates are not amounts
    for m in AMT.finditer(t):  # digits: 40000, 40k, 1.5 lakh, 40 हजार (skips "5 तारीख")
        if not NOT_AMT.match(t, m.end()) and not re.search(MONTH_RE + r'\s*$', t[:m.start()]):  # "20 December" / "December 20" are dates
            found.append(float(m.group(1)) * MULT.get(m.group(2), 1))
    total = cur = 0  # words: "चालीस हजार", "forty thousand", "डेढ़ लाख"
    used = seen = False
    for w in re.split(r'[\s,।.\-]+', t) + ['']:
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
WD.update(lang_south.WD)
MO.update(lang_south.MO)

def add_days(now, n):
    return (now + timedelta(days=n)).replace(hour=12, minute=0, second=0, microsecond=0)

# ---------- dates: understands them the way people actually say them ----------
def _words(text):
    return {norm(w) for w in text.split()}

FILL = _words('of the on by till until before for को ko तक tak से se की ki का ka के ke is it was will be date तारीख तारिख tareekh tarikh tarik')
DAY_MARK = _words('date तारीख तारिख tareekh tarikh tarik')
DAY_UNITS = _words('day days din दिन dino दिनों')
WEEK_UNITS = _words('week weeks hafta hafte haftey हफ्ता हफ्ते हफ्तों सप्ताह')
MONTH_UNITS = _words('month months mahina mahine महीना महीने महिना महिने')
AGO = _words('ago पहले pehle pahle')
NEXTW = _words('next अगले अगला agle agla aglay')
ENDW = _words('end अंत आखिर आख़िर akhir akhri last antim')
DAYIDX = {norm(n): i for i, names in enumerate(DAYS) for n in names}
DAYFUZZ = [w for w in DAYIDX if len(w) >= 5]
_RO_1_31 = ('ek do teen char paanch chhe saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah unnis bees ikkis baais teis chaubis pachchis chhabbis sattais atthais untis tees ikattis').split()
_RO_ALIAS = {'panch': 5, 'pach': 5, 'chhah': 6, 'cheh': 6, 'che': 6, 'nao': 9, 'gyaarah': 11, 'pandra': 15, 'ikkees': 21, 'bais': 22, 'tais': 23, 'chobis': 24, 'pachis': 25, 'pachchees': 25, 'chhabis': 26,
             'sattaees': 27, 'atthaees': 28, 'tis': 30, 'ikatis': 31}
_EN_ORD = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10, 'eleventh': 11, 'twelfth': 12, 'thirteenth': 13, 'fourteenth': 14, 'fifteenth': 15,
           'sixteenth': 16, 'seventeenth': 17, 'eighteenth': 18, 'nineteenth': 19, 'twentieth': 20, 'thirtieth': 30}
DAYNUM = {norm(w): i for i, w in enumerate(_HI_1_31, 1)} | {norm(k): v for k, v in _HI_ALIASES.items() if v <= 31} | {w: i for i, w in enumerate(_RO_1_31, 1)} | _RO_ALIAS \
    | _EN_ONES | _EN_TEENS | {'twenty': 20, 'thirty': 30} | _EN_ORD
_COMPOUND_UNITS = _EN_ONES | {k: v for k, v in _EN_ORD.items() if v < 10}

def add_months(now, n):
    y, m = divmod(now.year * 12 + now.month - 1 + n, 12)
    m += 1
    for d in (now.day, 30, 29, 28):  # 31 January + 1 month -> 28/29 February
        try:
            return now.replace(year=y, month=m, day=d, hour=12, minute=0, second=0, microsecond=0)
        except ValueError:
            pass

def _mk(now, mo, d, y=None):
    """Build a date. Without a year: this year, unless that is more than ~6 months ago (then they mean next year)."""
    try:
        dt = datetime(y or now.year, mo, d, 12)
    except ValueError:
        return None
    if y is None and dt.date() < now.date() - timedelta(days=180):
        try:
            dt = dt.replace(year=dt.year + 1)
        except ValueError:
            pass
    return dt

def _next_day_of_month(now, d):  # "the 20th" -> the next 20th (this month if still ahead, else next month)
    for k in range(13):
        c = add_months(now.replace(day=1), k)
        try:
            c = c.replace(day=d)
        except ValueError:
            continue
        if c.date() >= now.date():
            return c
    return None

def day_value(tok):
    """(day 1..31, had_suffix) for "20", "20th", "बीस", "twenty", "tareekh" forms, else None."""
    m = re.fullmatch(r'(\d{1,2})(st|nd|rd|th|वीं|वां|वा|तारीख)?', tok)
    if m:
        v = int(m.group(1))
        return (v, bool(m.group(2))) if 1 <= v <= 31 else None
    v = DAYNUM.get(tok)
    return (v, False) if v else None

def scan_date(raw, now=None, next_if_ambiguous=False, bare_day=False):
    """Returns (result, leftover_text). result is a datetime, 'ambiguous' ("Friday" said on a Friday) or None.
    Understands: 20 December, 20th of Dec, December 20 2026, 20/12, 20-12-2026, 2026-12-20, 20 दिसंबर, बीस दिसंबर,
    Friday / शुक्रवार / next Monday, tomorrow / कल / परसों, in 3 days / 3 दिन बाद / after 2 weeks, next week / next month,
    end of month / महीने के अंत, "the 20th" / 20 तारीख. Misspellings ("Decmber", "fryday") are corrected."""
    now = (now or datetime.now()).replace(hour=12, minute=0, second=0, microsecond=0)
    t = norm(raw)
    # 1) numeric forms
    m = re.search(r'(?<![\d.])(20\d\d)-(\d{1,2})-(\d{1,2})(?!\d)', t)
    if m:
        dt = _mk(now, int(m.group(2)), int(m.group(3)), int(m.group(1)))
        if dt:
            return dt, t[:m.start()] + ' ' + t[m.end():]
    for m in re.finditer(r'(?<![\d.])(\d{1,2})\s*([/\-.])\s*(\d{1,2})(?:\s*\2\s*(\d{2,4}))?(?!\d)', t):
        if m.group(2) == '.' and not m.group(4):  # "1.5 lakh" is an amount, not 1 May
            continue
        if re.match(r'\s*(?:lakhs?|lac|लाख|k\b|हजार|hazaar|hazar|thousand)', t[m.end():]):
            continue
        y = int(m.group(4)) if m.group(4) else None
        if y is not None and y < 100:
            y += 2000
        dt = _mk(now, int(m.group(3)), int(m.group(1)), y)
        if dt:
            return dt, t[:m.start()] + ' ' + t[m.end():]
    # 2) word forms
    toks = [x for x in re.split(r'[\s,।?!;:()"\'\-]+|(?<!\d)\.+|\.+(?!\d)', t) if x]
    items, i = [], 0
    while i < len(toks):
        a = toks[i]
        if a in ('twenty', 'thirty') and i + 1 < len(toks) and toks[i + 1] in _COMPOUND_UNITS:  # "twenty five", "twenty-first"
            items.append({'o': [a, toks[i + 1]], 't': a + '+' + toks[i + 1], 'd': (DAYNUM[a] + _COMPOUND_UNITS[toks[i + 1]], False)})
            i += 2
            continue
        items.append({'o': [a], 't': a, 'd': day_value(a)})
        i += 1
    used, res = set(), None

    def near(i, step):
        j = i + step
        if 0 <= j < len(items) and items[j]['t'] in FILL:
            j += step
        return j if 0 <= j < len(items) else None

    for i, it in enumerate(items):  # "20 December", "December 20", "the 20th of Dec", "20 दिसंबर 2026"
        mo = month_of(it['t'])
        if not mo:
            continue
        for step in (-1, 1):
            j = near(i, step)
            if j is None or not items[j]['d'] or j in used:
                continue
            yi = next((k for k, x in enumerate(items) if abs(k - i) <= 3 and k != j and re.fullmatch(r'20\d\d', x['t'])), None)
            res = _mk(now, mo, items[j]['d'][0], int(items[yi]['t']) if yi is not None else None)
            if res:
                used |= {i, j} | ({yi} if yi is not None else set())
                break
        if res:
            break

    def qty(it):
        tk = it['t']
        if tk.isdigit() and len(tk) <= 3:
            return int(tk)
        if it['d']:
            return it['d'][0]
        if tk in ('a', 'an'):
            return 1
        v = WORDS.get(tk)
        return int(v) if v and v % 1 == 0 else None

    if res is None:  # relative: "in 3 days", "3 दिन बाद", "next week", "next month", "end of month"
        for i, it in enumerate(items):
            unit = 'd' if it['t'] in DAY_UNITS else 'w' if it['t'] in WEEK_UNITS else 'm' if it['t'] in MONTH_UNITS else None
            if not unit or i in used:
                continue
            around = {x['t'] for x in items[max(0, i - 3):i + 4]}
            prev = items[i - 1] if i else None
            if unit == 'm' and around & ENDW:
                nxt_m = add_months(now.replace(day=1), 1)
                res, used = nxt_m - timedelta(days=1), used | {i}
                break
            if prev and prev['t'] in NEXTW:
                n = 1
            else:
                n = qty(prev) if prev else None
            if n is None:
                continue
            if any(x['t'] in AGO for x in items[i + 1:i + 3]):
                n = -n
            res = add_months(now, n) if unit == 'm' else add_days(now, n * (7 if unit == 'w' else 1))
            used |= {i, i - 1}
            break

    if res is None:  # weekdays, also with spelling mistakes
        nxt = any(x['t'] in NEXTW for x in items)
        for i, it in enumerate(items):
            w = DAYIDX.get(it['t'])
            if w is None:
                c = close(it['t'], DAYFUZZ, 0.8, 5)
                w = DAYIDX.get(c) if c else None
            if w is None:
                continue
            used.add(i)
            diff = (w - now.isoweekday() % 7) % 7
            if diff == 0 and not nxt:
                res = add_days(now, 7) if next_if_ambiguous else 'ambiguous'
            else:
                res = add_days(now, 7 if diff == 0 else diff + (7 if nxt else 0))
            break

    if res is None:  # today / tomorrow / day after tomorrow
        for i, it in enumerate(items):
            tk = it['t']
            if tk in ('परसों', 'parso'):
                res = add_days(now, 2)
            elif tk in ('कल', 'kal') or close(tk, ['tomorrow'], 0.8, 6):
                res = add_days(now, 2 if i >= 2 and items[i - 1]['t'] == 'after' and items[i - 2]['t'] == 'day' else 1)
            elif tk in ('आज', 'aaj', 'today'):
                res = add_days(now, 0)
            if res is not None:
                used.add(i)
                break

    if res is None:  # "the 20th", "20 तारीख", or a bare "20" when we asked for a date
        for i, it in enumerate(items):
            if not it['d']:
                continue
            marked = it['d'][1] or any(0 <= j < len(items) and items[j]['t'] in DAY_MARK for j in (i - 1, i + 1))
            if marked or bare_day:
                res = _next_day_of_month(now, it['d'][0])
                if res:
                    used.add(i)
                    break

    return res, ' '.join(w for k, x in enumerate(items) if k not in used for w in x['o'])

def parse_date(raw, now=None, next_if_ambiguous=False, bare_day=False):
    return scan_date(raw, now, next_if_ambiguous, bare_day)[0]

def fmt_date(d, lang):
    return f"{WD[lang][d.isoweekday() % 7]}, {d.day} {MO[lang][d.month - 1]}"

REASONS = [norm(x) for x in ['कपड़ा', 'कपड़े', 'क्लॉथ', 'cloth', 'माल', 'सामान', 'goods', 'parts', 'पार्ट्स', 'packaging', 'पैकेजिंग', 'saree', 'साड़ी']]

STOP = r'promised?|promises|promising|will|by|on|due|next|till|until|before|today|tomorrow|aaj|kal|sunday|monday|tuesday|wednesday|thursday|friday|saturday|he|she|they|and|वादा|तक'

def clean_reason(text):  # keep only the purpose: "crackers promises next Tuesday" -> "crackers"
    t = re.sub(r"^(?:(?:it is|it's|this is)\s+)?for\s+(?:the\s+)?", '', text.strip(), flags=re.I)
    t = re.split(r'(?:\s*[,.।]|\s+(?:' + STOP + r')(?=\s|[,.।]|$))', t, maxsplit=1, flags=re.I)[0].strip()
    out = []
    for w in t.split():  # a number or a month means the date started: "cloth 20 December" -> "cloth"
        if re.match(r'\d', norm(w)) or month_of(norm(w)):
            break
        out.append(w)
    return ' '.join(out[:4])

def tidy_name(n):  # "ramesh traders." -> "Ramesh Traders"; Hindi names stay as spoken
    n = re.sub(r'\s+', ' ', n.strip(' .,।-'))
    return n.title() if n.isascii() and n == n.lower() else n

def canon_buyer(name, dues):
    """Spelling correction for buyers: "suresh textile" / "Sures Textiles" -> the buyer you already have."""
    n = tidy_name(name)
    best, score = None, 0.0
    for x in dues:
        for cand in (x['buyer'], x.get('alias', '')):
            if cand:
                r = difflib.SequenceMatcher(None, norm(n), norm(cand)).ratio()
                if r > score:
                    best, score = x['buyer'], r
    return best if score >= 0.86 else n

BUYER_LINK = re.compile(r'^(.+?)\s+(?:को|ko|से|se|ने|ne|का|ka|की|ki|के|ke|owes?|owns?|has to pay|have to pay|needs? to pay|must pay|will pay|pays?|bought|ordered|baaki|बाकी)(?=\s|$)(?!\s+(?:लिए|liye))', re.I)

def parse_due(raw):
    s = re.sub(r'\s+', ' ', raw).strip()
    buyer = None
    m = BUYER_LINK.match(s)
    if m and not re.search(r'\d', m.group(1)) and len(m.group(1).split()) <= 5 and norm(m.group(1)) not in REASONS:
        buyer = tidy_name(m.group(1))
    reason = next((w for w in re.split(r'[\s,।.]+', s) if norm(w) in REASONS), None)
    if not reason:
        f = re.search(r'\bfor\s+(.+)$', s, re.I) or re.search(r'(\S+(?:\s\S+)?)\s+के\s+लिए', s)
        reason = clean_reason(f.group(1)) or None if f else None
    d, rest = scan_date(s)  # take the date out first, so "20 December" can never be read as an amount of 20
    return {'buyer': buyer, 'amount': parse_amount(rest), 'reason': reason, 'date': d if isinstance(d, datetime) else None, 'amb': d == 'ambiguous'}

YES = [norm(x) for x in 'yes yeah yep yup yas ya yaa yah yea okay ok sure correct right haan han haa hanji ji jee theek thik sahi bilkul हां हाँ हा हान जी ठीक सही बिल्कुल बिलकुल అవును అవునండి సరే ఔను ஆம் ஆமாம் சரி ಹೌದು ಸರಿ ಹೌದಪ್ಪ'.split()]
NO = [norm(x) for x in 'no nope nah nahi nahin nai nhi galat wrong नहीं नही नहि ना गलत కాదు లేదు వద్దు இல்லை வேண்டாம் ಇಲ್ಲ ಬೇಡ ಅಲ್ಲ'.split()]

def parse_yes_no(raw):
    toks = [x for x in re.split(r'[\s,।.?!]+', norm(raw)) if x]
    if len(toks) > 4:  # long speech is not a clear yes/no
        return None
    for want, words in (('no', NO), ('yes', YES)):  # "no" first: "सही नहीं" means no
        if any(w in words or close(w, words, 0.75, 3) for w in toks):
            return want
    return None

TONES = (('gentle', r'gentle|जेंटल|नरम|soft|polite|జెంటిల్|మృదువు|ஜென்டில்|மென்மை|ಜೆಂಟಲ್|ಮೃದು'), ('firm', r'firm|फर्म|सख्त|strict|ఫర్మ్|కఠినం|ஃபர்ம்|உறுதி|ಫರ್ಮ್|ಕಟ್ಟುನಿಟ್ಟು'), ('final', r'final|फाइनल|आखिरी|last|ఫైనల్|చివరి|ஃபைனல்|இறுதி|ಫೈನಲ್|ಕೊನೆಯ'))
TONE_WORDS = {'gentle': 'gentle', 'jentle': 'gentle', 'gentel': 'gentle', 'soft': 'gentle', 'polite': 'gentle', 'firm': 'firm', 'farm': 'firm', 'strict': 'firm', 'final': 'final', 'fainal': 'final', 'finale': 'final', 'last': 'final'}

def parse_tone(raw):
    t = norm(raw)
    hits = [tone for tone, pat in TONES if re.search(pat, t)]
    if not hits:  # spelling mistakes: "gentel", "fainal"
        hits = sorted({TONE_WORDS[c] for w in re.split(r'[\s,।.?!]+', t) if (c := close(w, list(TONE_WORDS), 0.75, 4))})
    return hits[0] if len(hits) == 1 else None  # two tone words at once is not a clear choice

# ---------- spoken copy ----------
inr = lambda n: f"{int(n):,}"
S = {
    'hi': {'yes': 'हाँ', 'no': 'नहीं', 'greet': 'नमस्ते। नया due जोड़ना है, या dues देखने हैं?', 'addHelp': 'बोलिए: किसका, कितना, और कब तक?', 'hintAdd': 'जैसे: “रमेश ट्रेडर्स को 40,000 देना है, कपड़ा, 20 दिसंबर का वादा है।”', 'hintAmount': 'जैसे: 40,000 या चालीस हज़ार', 'hintBuyer': 'जैसे: रमेश ट्रेडर्स',
           'hintReason': 'जैसे: कपड़ा, पैकेजिंग, पार्ट्स', 'hintDate': 'जैसे: 20 दिसंबर, शुक्रवार, कल, 7 दिन बाद',
           'helpAmount': 'रकम समझ नहीं आई। जैसे बोलिए: चालीस हज़ार।', 'helpDate': 'तारीख समझ नहीं आई। जैसे बोलिए: 20 दिसंबर, शुक्रवार, या 7 दिन बाद।', 'helpReason': 'सामान समझ नहीं आया। जैसे बोलिए: कपड़ा।',
           'giveup': 'ठीक है। माइक दबाकर बोलिए, मैं यहीं से आगे बढ़ूँगा।', 'again': 'ठीक है, पूरी बात दोबारा बोलिए।', 'nudge': 'बोलिए, मैं सुन रहा हूँ।',
           'unclear': 'आवाज़ साफ़ नहीं आई, दोबारा बोलिए।', 'quiet': 'कुछ सुनाई नहीं दिया। माइक फिर दबाइए।', 'askAmount': 'कितनी रकम बाकी है?', 'askBuyer': 'किसकी dues है?', 'askReason': 'यह किस सामान या काम के लिए है?',
           'askDate': 'कब तक देने का वादा है?', 'askDateAmb': 'आज या अगले हफ़्ते?', 'saved': 'सेव हो गया।', 'askRem': 'Reminder भेजूँ?', 'askTone': 'कौन सा tone? gentle, firm या final?',
           'askSend': 'ऐसे भेज दूँ?', 'sent': 'भेज दिया।', 'askPhone': 'फ़ोन नंबर टाइप करके लिखिए।', 'hintPhone': 'जैसे: +91 98765 43210', 'badPhone': 'यह नंबर सही नहीं है। फ़ोन नंबर फिर से टाइप करके लिखिए।', 'askSendNow': 'अभी reminder भेजूँ?', 'phoneSaved': 'फ़ोन नंबर सेव हो गया।',
           'confirm': lambda d, l: f"{d['buyer']}, {inr(d['amount'])} रुपये, {(d['reason'] + ', ') if d['reason'] else ''}{fmt_date(d['date'], l)}. Save करूँ?"},
    'en': {'yes': 'Yes', 'no': 'No', 'greet': 'Hello. Do you want to add a new due, or see your dues?', 'addHelp': 'Go ahead: who, how much, and by when?', 'hintAdd': 'Like: “Ramesh Traders owes me 40000 for cloth, promised 20 December.”', 'hintAmount': 'Like: 40000 or forty thousand', 'hintBuyer': 'Like: Ramesh Traders',
           'hintReason': 'Like: cloth, packaging, parts', 'hintDate': 'Like: 20 December, Friday, tomorrow, in 7 days',
           'helpAmount': 'I did not catch the amount. Say it like 40000 or forty thousand.', 'helpDate': 'I did not catch the date. Say it like 20 December, Friday, or in 7 days.', 'helpReason': 'I did not catch what it is for. Say it like cloth.',
           'giveup': 'Okay. Tap the mic and speak, I will carry on from here.', 'again': 'Okay, please say the whole thing again.', 'nudge': 'Go ahead, I am listening.',
           'unclear': 'I could not hear that clearly. Please say it again.', 'quiet': 'I did not hear anything. Tap the mic to try again.', 'askAmount': 'How much is pending?',
           'askBuyer': 'Who owes you?', 'askReason': 'What is this for?', 'askDate': 'By when did they promise to pay?', 'askDateAmb': 'Today, or next week?', 'saved': 'Saved.', 'askRem': 'Send a reminder?',
           'askTone': 'Which tone? Gentle, firm or final?', 'askSend': 'Send it like this?', 'sent': 'Sent.', 'askPhone': 'Type or enter the phone number.', 'hintPhone': 'Like: +91 98765 43210', 'badPhone': 'That number is not valid. Please type or enter the phone number again.', 'askSendNow': 'Send the reminder now?', 'phoneSaved': 'Phone number saved.',
           'confirm': lambda d, l: f"{d['buyer']}, {inr(d['amount'])} rupees, {(d['reason'] + ', ') if d['reason'] else ''}{fmt_date(d['date'], l)}. Shall I save it?"},
}

S.update(lang_south.build_S(inr, fmt_date))  # te / ta / kn spoken copy

def reminder_text(lang, tone, d):
    amt, when, b = '₹' + inr(d['amount']), fmt_date(d['date'], lang), d['buyer']
    if lang in lang_south.SOUTH:
        return lang_south.reminder(lang, tone, amt, when, b)
    if lang == 'hi':
        return {'gentle': f'नमस्ते {b} जी, याद दिलाना था कि {amt} का भुगतान {when} को होना था। जब सुविधा हो, नीचे के लिंक से भेज दीजिए। धन्यवाद!',
                'firm': f'{b} जी, {amt} का भुगतान अभी बाकी है। आपने {when} तक का वादा किया था। कृपया आज ही भुगतान करें।',
                'final': f'{b} जी, यह {amt} के भुगतान का आखिरी रिमाइंडर है। कृपया आज भुगतान करें या बताएँ कि कब कर पाएँगे।'}[tone]
    return {'gentle': f'Hello {b}, a gentle reminder that {amt} was due by {when}. Please pay using the link below when convenient. Thank you!',
            'firm': f'{b}, {amt} is still pending. You promised payment by {when}. Please pay today.',
            'final': f'{b}, this is the final reminder for {amt}. Please pay today or tell us when you can.'}[tone]

# ---------- conversation state machine ----------
FREE = {'greet', 'ask_amount', 'ask_buyer', 'ask_reason', 'ask_date', 'ask_phone'}  # free-speech steps (no buttons to fall back on); ask_phone is typed only

def seed_dues():  # sample data so the dues list is never empty in the demo
    n = datetime.now()
    return [{'buyer': 'Ramesh Textiles', 'alias': 'सुरेश टेक्सटाइल्स', 'amount': 25000, 'reason': 'cloth', 'date': add_days(n, -4), 'sample': True},
            {'buyer': 'Vignesh Packaging', 'alias': 'लक्ष्मी पैकेजिंग', 'amount': 8000, 'reason': 'packaging', 'date': add_days(n, -1), 'sample': True},
            {'buyer': 'Kumar Auto Parts', 'alias': 'कुमार ऑटो पार्ट्स', 'amount': 12500, 'reason': 'parts', 'date': add_days(n, 2), 'sample': True}]

QUERY = re.compile(r'\b(who|show|list|summary|pending|overdue|promises?|amounts?|how much|what)\b|दिखा|बताओ|बताइए|बताएं|किस|कितन|बकाया|पेंडिंग|वादे|सारे|सभी|कुल|\ball\b|\btotal\b')

def is_query(text):  # a question about existing dues, not a new due
    return parse_amount(text) is None and bool(QUERY.search(norm(text)))

def due_line(x, lang):
    late = x['date'].date() < datetime.now().date()
    if lang in lang_south.SOUTH:
        return lang_south.due_line(lang, x, late, inr, fmt_date(x['date'], lang))
    if lang == 'hi':
        return f"{x['buyer']}, {inr(x['amount'])} रुपये, {(x['reason'] + ', ') if x.get('reason') else ''}{'देर हो चुकी, ' if late else ''}{fmt_date(x['date'], lang)}।"
    return f"{x['buyer']}, {inr(x['amount'])} rupees, {(x['reason'] + ', ') if x.get('reason') else ''}{'overdue, ' if late else ''}{fmt_date(x['date'], lang)}."

def summary(s, lang):
    hi, dues = lang == 'hi', sorted(s['dues'], key=lambda x: x['date'])
    if not dues:
        return view(s, lang, [lang_south.T[lang]['none'] if lang in lang_south.SOUTH else 'अभी कोई dues नहीं हैं।' if hi else 'No dues yet.'], done=True)
    total = sum(x['amount'] for x in dues)
    say = [lang_south.summary_lines(lang, len(dues), inr(total)) if lang in lang_south.SOUTH else
           f'आपके {len(dues)} dues बाकी हैं, कुल {inr(total)} रुपये।' if hi else f'You have {len(dues)} dues pending, {inr(total)} rupees in total.']
    say += [due_line(x, lang) for x in dues[:3]]  # oldest promise dates first
    return view(s, lang, say, done=True)

SUGGEST = re.compile(r'suggest|recommend|first|priority|सुझाव|पहले|किसे|किसको')

def suggest(s, lang):  # who to chase first: biggest amount x days late
    today = datetime.now().date()
    if not s['dues']:
        return view(s, lang, [lang_south.T[lang]['none'] if lang in lang_south.SOUTH else 'अभी कोई dues नहीं हैं।' if lang == 'hi' else 'No dues yet.'], done=True)
    late = [x for x in s['dues'] if x['date'].date() < today]
    if not late:
        x = min(s['dues'], key=lambda y: y['date'])
        s['only'], s['due'] = x['buyer'], dict(x)
        return view(s, lang, [(lang_south.T[lang]['nolate'] if lang in lang_south.SOUTH else 'कोई देर नहीं है। अगला वादा: ' if lang == 'hi' else 'Nothing is late. Next promise: ') + due_line(x, lang)], done=True)
    x = max(late, key=lambda y: y['amount'] * ((today - y['date'].date()).days + 1))
    days = (today - x['date'].date()).days
    tone = 'final' if days >= 7 else 'firm' if days >= 3 else 'gentle'
    s['only'], s['due'] = x['buyer'], dict(x)
    line = lang_south.suggest_line(lang, x['buyer'], inr(x['amount']), days, tone) if lang in lang_south.SOUTH else f"सबसे पहले {x['buyer']} को reminder भेजिए। {inr(x['amount'])} रुपये, {days} दिन से देर। {tone} tone ठीक रहेगा।" if lang == 'hi' \
        else f"Remind {x['buyer']} first. {inr(x['amount'])} rupees, {days} days late. A {tone} reminder fits."
    return view(s, lang, [line], done=True)

def find_buyer(s, t):  # match the English or Hindi name; tolerates spelling mistakes ("laxmi packaging" -> Lakshmi Packaging)
    toks = [w for w in re.split(r'[\s,।.?!]+', t) if w]
    for x in s['dues']:
        for n in (x['buyer'], x.get('alias', '')):
            nn = norm(n) if n else ''
            words = nn.split()
            if not words:
                continue
            if len(words[0]) >= 3 and (words[0] in t or close(words[0], toks, 0.8, 3)):
                return x
            k = len(words)
            if k > 1 and any(difflib.SequenceMatcher(None, ' '.join(toks[i:i + k]), nn).ratio() >= 0.78 for i in range(len(toks) - k + 1)):
                return x
    return None

ADD_WORDS = ['add', 'new', 'create', 'entry']
ADD_RE = re.compile(r'\badd\b|\bnew\b|नया|नई|नये|जोड|दर्ज|एंट्री|एन्ट्री|ऐड|एड|न्यू|क्रिएट')

def wants_add(t):
    return bool(ADD_RE.search(t)) or any(close(w, ADD_WORDS, 0.75, 2) for w in re.split(r'[\s,।.?!]+', t) if w)

RESTART = re.compile(r'start over|restart|cancel|reset|शुरू से|फिर से शुरू|दोबारा शुरू|रद्द|कैंसल|रीस्टार्ट')

def route(s, lang, text):  # questions at the start screen; None means it is a new due
    t = norm(text)
    if SUGGEST.search(t):
        return suggest(s, lang)
    if wants_add(t):
        s['due'] = {}
        return view(s, lang, [S[lang]['addHelp']], hint=S[lang]['hintAdd'])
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
    if lang in lang_south.SOUTH:
        return lang_south.chips(lang, top)
    out = ['मेरे सारे dues दिखाओ' if hi else 'Show all dues']
    if top:
        out.append(f'{top} दिखाओ' if hi else f'Show {top}')
    return out + ['पहले किसे reminder भेजूँ?' if hi else 'Who should I remind first?', 'नया due जोड़ो' if hi else 'Add a new due']

def step_chips(s, lang):
    hi, st = lang == 'hi', s['step']
    if st == 'greet':
        return chips(s, lang)
    out = []
    if st == 'ask_date':  # one tap instead of speaking, when the date is a simple one
        out += lang_south.date_chips(lang) if lang in lang_south.SOUTH else ['कल', 'परसों', '7 दिन बाद', 'अगले सोमवार', 'महीने के अंत'] if hi else ['Tomorrow', 'In 7 days', 'Next Monday', 'End of month']
    if st in FREE:
        out.append(lang_south.T[lang]['start_over'] if lang in lang_south.SOUTH else 'शुरू से करें' if hi else 'Start over')
    return out

HINT_KEY = {'ask_amount': 'hintAmount', 'ask_buyer': 'hintBuyer', 'ask_reason': 'hintReason', 'ask_date': 'hintDate', 'ask_phone': 'hintPhone'}

def new_session(dues=None):
    return {'step': 'greet', 'due': {}, 'fails': 0, 'quiet': 0, 'retry': False, 'rem': None, 'last': None, 'seen': time.time(),
            'dues': dues if dues is not None else seed_dues()}

def tx(lang, key):  # a line that Telugu / Tamil / Kannada does not have yet is said in English
    return S[lang].get(key) or S['en'][key]

def prompt(s, lang):
    L, d, st = S[lang], s['due'], s['step']
    if st == 'confirm':
        return L['confirm'](d, lang)
    if st == 'ask_date':
        return L['askDateAmb'] if d.get('amb') else L['askDate']
    if st == 'greet':
        return L['again'] if s['retry'] else L['greet']
    return tx(lang, {'ask_amount': 'askAmount', 'ask_buyer': 'askBuyer', 'ask_reason': 'askReason', 'ask_rem': 'askRem',
                     'ask_phone': 'askPhone', 'ask_send_now': 'askSendNow', 'ask_tone': 'askTone', 'ask_send': 'askSend'}[st])

def stats(s):  # numbers for the dashboard strip: always about ALL dues
    today = datetime.now().date()
    return {'total': sum(x['amount'] for x in s['dues']), 'count': len(s['dues']), 'overdue': sum(1 for x in s['dues'] if x['date'].date() < today)}

def view(s, lang, say, **extra):
    d, L = s['due'], S[lang]
    today = datetime.now().date()
    yn = [{'label': L['yes'], 'value': 'yes'}, {'label': L['no'], 'value': 'no'}]
    opts = {'confirm': yn, 'ask_rem': yn, 'ask_send_now': yn, 'ask_send': yn, 'ask_tone': [{'label': t, 'value': t} for t in ('gentle', 'firm', 'final')]}.get(s['step'], [])
    draft = {k: d.get(k) for k in ('buyer', 'amount', 'reason')} | {'date': fmt_date(d['date'], lang) if d.get('date') else None} if any(d.get(k) for k in ('buyer', 'amount', 'reason', 'date')) else None
    rows = sorted((x for x in s['dues'] if s.get('only') in (None, x['buyer'])), key=lambda x: x['date'])  # oldest promise first = overdue ones on top
    dues = [{'buyer': x['buyer'], 'amount': x['amount'], 'reason': x.get('reason'), 'date': fmt_date(x['date'], lang),
             'newPromise': fmt_date(x['new_promise'], lang) if x.get('new_promise') else None, 'replied': x.get('replied', False),
             'overdue': x['date'].date() < today, 'late': max(0, (today - x['date'].date()).days), 'sample': x.get('sample', False)}
            for x in rows]
    out = dict(say=say, step=s['step'], opts=opts, draft=draft, reminder=s['rem'], dues=dues, stats=stats(s), hint=L.get(HINT_KEY.get(s['step'], ''), ''),
               chips=step_chips(s, lang), minWords=1 if s['step'] == 'greet' else 0)
    out.update(extra)
    return out

def advance(s, lang):
    d = s['due']
    s['fails'] = s['quiet'] = 0
    s['step'] = 'ask_amount' if not d.get('amount') else 'ask_buyer' if not d.get('buyer') else 'ask_reason' if not d.get('reason') else 'ask_date' if not d.get('date') else 'confirm'
    return view(s, lang, [prompt(s, lang)])

HELP_KEY = {'ask_amount': 'helpAmount', 'ask_date': 'helpDate', 'ask_reason': 'helpReason'}

def miss(s, lang, understood_nothing=False):
    """Nothing usable. understood_nothing=True means we DID hear words but they were not an amount/date/etc."""
    L = S[lang]
    s['fails'] += 1
    if s['fails'] >= 3 and s['step'] in FREE:  # stop listening, but keep the draft: the next tap carries on from this question
        s['fails'] = 0
        return view(s, lang, [L['giveup']], end=True)
    if s['fails'] >= 2 and s['step'] not in FREE:  # slower repeat; Yes/No buttons are on screen
        return view(s, lang, [L['unclear'], prompt(s, lang)], slow=True)
    key = HELP_KEY.get(s['step']) if understood_nothing else None
    return view(s, lang, [L[key] if key else L['unclear']])

# ---------- the buyer's phone number: the same record the Contacts page reads and writes ----------
def buyer_phone(s, buyer):
    people = dashboard_extras._ws(s).get('people') or {}
    return (people.get(dashboard_extras._thread_id(buyer)) or {}).get('phone') or ''

def save_buyer_phone(s, buyer, phone):
    people = dashboard_extras._ws(s).setdefault('people', {})
    rec = people.setdefault(dashboard_extras._thread_id(buyer), {'name': buyer, 'type': 'person', 'phone': '', 'upi': '', 'fav': False, 'manual': False})
    rec['phone'] = phone

# ---------- conversation engine (pure Python, no network, runs in microseconds) ----------
RESUME = {'ask_amount', 'ask_buyer', 'ask_reason', 'ask_date', 'confirm', 'ask_rem', 'ask_phone', 'ask_send_now', 'ask_tone', 'ask_send'}
REMIND_STEPS = {'ask_rem', 'ask_phone', 'ask_send_now', 'ask_tone', 'ask_send'}  # steps that act on the due saved in this session (s['last'])

def start(sid, lang):
    sid = dbmw.session_key(sid)  # a logged-in user always uses their own session
    old = SESSIONS.get(sid)
    if old and old['step'] in RESUME and old.get('due'):  # an entry was in progress: continue it, do not lose what was already said
        old.update(fails=0, quiet=0, seen=time.time())
        return view(old, lang, [prompt(old, lang)], resumed=True)
    s = SESSIONS[sid] = new_session(old['dues'] if old else None)
    if old and 'ws' in old:  # calendar entries, chats, paid invoices belong to the owner, not to one voice conversation
        s['ws'] = old['ws']
    return view(s, lang, [S[lang]['greet']])

def get_session(sid):
    sid = dbmw.session_key(sid)
    s = SESSIONS.get(sid)
    if s is None:
        if len(SESSIONS) > 500:  # keep memory bounded: drop the 100 least recently used sessions
            for k in sorted(SESSIONS, key=lambda k: SESSIONS[k]['seen'])[:100]:
                del SESSIONS[k]
        s = SESSIONS[sid] = new_session()
    s['seen'] = time.time()
    return s

def turn(j):
    lang, L = j['lang'], S[j['lang']]
    s = get_session(j['sid'])
    ev, text, st = j.get('event'), lang_south.canonical(lang, (j.get('text') or '').strip()), s['step']
    if ev == 'silence':
        s['quiet'] += 1
        if s['quiet'] >= 2:  # silent twice: stop listening but keep the place, the next tap carries on
            s['quiet'] = 0
            return view(s, lang, [L['quiet']], end=True)
        return view(s, lang, [L['nudge']])
    if ev == 'unclear' or not text:
        return miss(s, lang)
    s['quiet'] = 0
    if st in FREE and st != 'greet' and len(text.split()) <= 4 and RESTART.search(norm(text)):  # "start over" at any question
        s.update(step='greet', retry=True, due={}, fails=0)
        return view(s, lang, [prompt(s, lang)])
    if st == 'greet' and parse_amount(text) is None:
        r = route(s, lang, text)
        if r is not None:
            return r
    d = s['due']
    if st == 'greet':
        due = parse_due(text)
        if due['buyer']:
            due['buyer'] = canon_buyer(due['buyer'], s['dues'])  # fixes spelling: "suresh textile" -> Suresh Textiles
        s['due'], s['retry'], s['only'] = due, False, None
    elif st == 'ask_amount':
        d['amount'] = parse_amount(text)
        if not d['amount']: return miss(s, lang, True)  # never guess an amount
    elif st == 'ask_buyer':
        d['buyer'] = canon_buyer(text, s['dues'])
    elif st == 'ask_reason':
        d['reason'] = clean_reason(text) or None
        if not d['reason']: return miss(s, lang, True)
    elif st == 'ask_date':
        r = parse_date(text, bare_day=True)  # any date: 20 December, 20/12, Friday, tomorrow, in 7 days, बीस दिसंबर ...
        if r == 'ambiguous':  # "Friday" said on a Friday: ask which one instead of failing
            d['amb'] = True
            return view(s, lang, [L['askDateAmb']])
        if not isinstance(r, datetime): return miss(s, lang, True)
        d['date'], d['amb'] = r, False
    elif st == 'confirm':
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        if a == 'no':
            s.update(step='greet', retry=True, due={}, fails=0)
            return view(s, lang, [prompt(s, lang)])
        # save exactly what the owner said in "New entry": the date is stored, nothing the buyer says is kept
        due = {'buyer': d['buyer'], 'amount': d['amount'], 'reason': d.get('reason'), 'date': d['date'], 'new_promise': None, 'replied': False, 'created': datetime.now()}
        s['dues'].insert(0, due)
        dashboard_extras._prepare(s)       # gives the due its id and invoice number (the reminder and the calendar use them)
        s['last'] = due                    # the reminder questions below are about this due only
        s.update(step='ask_rem', fails=0)
        return view(s, lang, [L['saved'], prompt(s, lang)])
    elif st in REMIND_STEPS and not s.get('last'):  # nothing saved in this session any more (server restarted): start over
        s.update(step='greet', retry=True, due={}, fails=0)
        return view(s, lang, [prompt(s, lang)])
    elif st == 'ask_rem':  # "Do you want to send a reminder?"  Only a yes starts the reminder steps
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        if a == 'no':
            s.update(step='done', fails=0)
            return view(s, lang, [], done=True)
        # contact check: a saved number goes straight to the tone, otherwise the owner types the number first
        s.update(step='ask_tone' if buyer_phone(s, s['last']['buyer']) else 'ask_phone', fails=0)
        return view(s, lang, [prompt(s, lang)])
    elif st == 'ask_phone':  # typed only (the microphone is off here): digits with a country code, checked before saving
        if not re.fullmatch(r'\+?[\d\s()-]{7,20}', text):
            return view(s, lang, [tx(lang, 'badPhone'), prompt(s, lang)])
        num = whatsapp.normalize(text)     # '98765 43210' -> '+91 98765 43210'; None = not a real number
        if not num:
            return view(s, lang, [tx(lang, 'badPhone'), prompt(s, lang)])
        save_buyer_phone(s, s['last']['buyer'], num)
        s.update(step='ask_send_now', fails=0)
        return view(s, lang, [tx(lang, 'phoneSaved'), prompt(s, lang)])
    elif st == 'ask_send_now':  # "Send the reminder now?"
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        s.update(step='ask_tone' if a == 'yes' else 'done', fails=0)
        return view(s, lang, [prompt(s, lang)] if a == 'yes' else [], done=a == 'no')
    elif st == 'ask_tone':  # gentle / firm / final is chosen last, just before the final yes
        tone = parse_tone(text)
        if not tone: return miss(s, lang)
        s['rem'] = {'tone': tone, 'text': reminder_text(lang, tone, s['last']), 'sentAt': None, 'amount': s['last']['amount']}
        s.update(step='ask_send', fails=0)
        return view(s, lang, [prompt(s, lang)])
    elif st == 'ask_send':  # "Send it like this?" -- the only place a reminder is sent
        a = parse_yes_no(text)
        if not a: return miss(s, lang)
        s.update(step='done', fails=0)
        if a == 'no':
            return view(s, lang, [], done=True)
        # yes: the browser asks /api/invoices/remind to send it (WhatsApp when connected, otherwise the buyer's chat)
        return view(s, lang, [], done=True, send={'id': s['last']['id'], 'tone': s['rem']['tone']})
    return advance(s, lang)

# ---------- Sarvam plumbing ----------
# Nothing the buyer says is kept: no audio of a simulated buyer reply is written to disk.

def finish(v, lang, speak=True):
    """Remember what we are about to say (so /api/tts may speak it) and, when the page will play it, start synthesising right now.
    speak=False (voice replies switched off in the page) allows the sentences but does not spend credits on them."""
    lines = list(v.get('say') or [])
    for line in lines:
        SPOKEN[(lang, tts_text(line, lang))] = 1
        SPOKEN.move_to_end((lang, tts_text(line, lang)))
        if speak:
            sarvam.prefetch(line, lang)
    if v.get('reminder'):  # allowed to be spoken, but only synthesised when the Play button is tapped (saves credits)
        SPOKEN[(lang, tts_text(v['reminder']['text'], lang))] = 1
    while len(SPOKEN) > 3000:
        SPOKEN.popitem(last=False)
    v['engine'] = 'sarvam' if sarvam.enabled else 'browser'
    return v

def keyterms(s):  # names and words the speech model should listen for
    base = ['gentle', 'firm', 'final', 'reminder', 'Dues Desk']
    return [x['buyer'] for x in s['dues']][:20] + [x['alias'] for x in s['dues'] if x.get('alias')][:10] + base

@asynccontextmanager
async def lifespan(_):
    dbauth.check_config()
    await dbengine.init_db()  # creates missing tables; the database is PostgreSQL when DATABASE_URL is set
    await dbengine.startup_report()  # which database, how many accounts, and a warning if another dues_desk.db with accounts exists
    await dbotp.start()  # one-time codes live in Redis when REDIS_URL is set (never raises: a Redis outage must not stop the app)
    await sarvam.start()
    if sarvam.enabled:  # no start-up pre-generation any more: voice is made on demand
        log.info('Sarvam voice is ready (STT %s, TTS %s / %s). Only the buyer reply is saved to disk.', sarvam.stt_model, sarvam.tts_model, sarvam.speaker['hi'])
    else:
        log.warning('No SARVAM_API_KEY found: using the browser voice. Add the key to .env to enable Sarvam.')
    yield
    await sarvam.close()
    await dbotp.close()
    await dbengine.close()

app = FastAPI(title='Dues Desk', lifespan=lifespan)
dbauth.install(app)  # /api/auth/: sign-up, sign-in, mobile codes, forgot password, guest, /me, /logout
app.include_router(dbsocial.router)  # /api/auth/social/google|facebook: Google and Facebook sign-in (only once their keys are set)
dbmw.install(app, SESSIONS, new_session)  # logged-in users: load their data before each /api call, save after

@app.get('/api/config')
def api_config():
    return {'sarvam': sarvam.enabled, 'reason': sarvam.disabled_reason}

def lang_ok(x):
    return x if x in S else 'hi'

async def understand(lang, text):
    """Typed text in Telugu / Tamil / Kannada script: turn it into English for the parser (buttons and digits need no translation)."""
    text = (text or '').strip()
    if lang in lang_south.SOUTH and text and lang_south.canonical(lang, text) == text and lang_south.has_native_script(text) and sarvam.enabled:
        try:
            return await sarvam.translate(text, lang)
        except SarvamError as e:
            log.warning('translate failed, using the text as typed: %s', e)
    return text

@app.post('/api/start')
async def api_start(j: dict):
    j['lang'] = lang_ok(j.get('lang'))
    return finish(start(j['sid'], j['lang']), j['lang'], j.get('speak', True) is not False)

@app.post('/api/turn')
async def api_turn(j: dict):
    j['lang'] = lang_ok(j.get('lang'))
    j['text'] = await understand(j['lang'], j.get('text'))
    return finish(turn(j), j['lang'], j.get('speak', True) is not False)

@app.post('/api/voice')
async def api_voice(sid: str = Form(...), lang: str = Form('hi'), speak: str = Form('1'), file: UploadFile = File(...)):
    """One round trip per spoken turn: audio in -> Sarvam speech-to-text -> conversation engine -> reply out."""
    lang = lang_ok(lang)
    if not sarvam.enabled:
        return JSONResponse({'error': 'sarvam_disabled', 'reason': sarvam.disabled_reason}, status_code=503)
    audio = await file.read()
    if not audio or len(audio) > 4_000_000:
        return JSONResponse({'error': 'bad_audio'}, status_code=400)
    t0 = time.perf_counter()
    s = get_session(sid)
    try:
        heard = (await sarvam.transcribe(audio, lang, keyterms(s), file.filename, file.content_type))['text']
        err = None
    except SarvamError as e:
        log.warning('speech-to-text failed: %s', e)
        heard, err = '', e
    stt_ms = round((time.perf_counter() - t0) * 1000)
    v = turn({'sid': sid, 'lang': lang, 'text': heard} if heard else {'sid': sid, 'lang': lang, 'event': 'unclear'})
    v.update(heard=heard, ms=stt_ms)
    if err is not None:
        v['warn'] = 'invalid_key' if err.status in (401, 403) else 'stt_failed'
    return finish(v, lang, speak != '0')

@app.get('/api/tts')
async def api_tts(text: str, lang: str = 'hi'):
    """Speech for one sentence. Cached by Sarvam client AND by the browser (Cache-Control)."""
    lang = lang if lang in S else 'hi'
    if not sarvam.enabled:
        return JSONResponse({'error': 'sarvam_disabled'}, status_code=503)
    if (lang, tts_text(text, lang)) not in SPOKEN:
        return JSONResponse({'error': 'not_allowed'}, status_code=403)
    try:
        audio = await sarvam.speak(text, lang)
    except SarvamError as e:
        log.warning('text-to-speech failed: %s', e)
        return JSONResponse({'error': 'tts_failed', 'status': e.status, 'message': e.message[:160]}, status_code=502)  # the page shows the code, so a failure is no longer silent
    return Response(audio, media_type=sarvam.mime, headers={'Cache-Control': 'private, max-age=86400'})

# ---------- pages ----------
FRONTEND = BASE / 'frontend'  # every browser file (HTML, CSS, JS) lives in this one folder

DASHBOARD = FRONTEND / 'dashboard' / 'index.html'

PAGE_LANG = ContextVar('page_lang', default=None)  # the dd_lang cookie of the page request being served

@app.middleware('http')
async def remember_page_language(request, call_next):
    c = request.cookies.get('dd_lang')
    tok = PAGE_LANG.set(c if c in lang_south.SOUTH else None)
    try:
        return await call_next(request)
    finally:
        PAGE_LANG.reset(tok)

I18N_TAG = '<script src="/static/dashboard/js/i18n.js"></script>'

def page(path):
    if not path.exists():
        return HTMLResponse(f'<h1>{path.name} not found</h1><p>Expected at {path}. Keep the frontend folder next to app.py.</p>', status_code=500)
    lang = PAGE_LANG.get()
    if lang:  # Telugu / Tamil / Kannada words ship as their own file; put it in the page right after i18n.js so it is there before any page script runs
        html = path.read_text(encoding='utf8')
        if I18N_TAG in html:
            html = html.replace(I18N_TAG, I18N_TAG + f'\n<script src="/static/dashboard/js/i18n-{lang}.js"></script>', 1)
            return HTMLResponse(html, headers={'Cache-Control': 'no-cache'})
    return FileResponse(path, headers={'Cache-Control': 'no-cache'})

@app.get('/healthz')  # for Docker / Render / load balancers: 200 only when the database answers
async def healthz():
    try:
        await dbengine.ping()
    except Exception:
        return JSONResponse({'ok': False}, status_code=503)
    out = {'ok': True}
    if dbengine.temporary_disk_host():
        out['storage'] = 'temporary'   # accounts will be lost at the next restart: DATABASE_URL is not set on this host
    if not dbotp.enabled():
        return out
    try:  # reported, but it does not turn the check red: with Redis down only mobile-code sign-in stops, everything else works
        await dbotp.ping()
        return {**out, 'redis': 'up'}
    except dbotp.OtpUnavailable:
        return {**out, 'redis': 'down'}


@app.get('/login')  # sign in (password first, mobile code second) and sign up
def login_page():
    return page(FRONTEND / 'dashboard' / 'login.html')

@app.get('/choose-language')  # after sign-up: pick one or two languages for the dashboard
def choose_language_page():
    return page(FRONTEND / 'dashboard' / 'choose-language.html')

@app.get('/')  # home = the dashboard (totals, who owes what, where buyers pay)
def home():
    return page(DASHBOARD)

@app.get('/dashboard')  # same page, kept so old links keep working
def dashboard_page():
    return page(DASHBOARD)

@app.get('/voice')  # old link: the assistant is now Sage, on the dashboard
def voice_page():
    return RedirectResponse('/?sage=1')

@app.get('/calendar')  # promised payment dates + your own reminders on one calendar
def calendar_page():
    return page(FRONTEND / 'dashboard' / 'calendar.html')

@app.get('/messages')  # one chat per buyer
def messages_page():
    return page(FRONTEND / 'dashboard' / 'messages.html')

@app.get('/invoices')  # one invoice per due: mark as paid, remind, download
def invoices_page():
    return page(FRONTEND / 'dashboard' / 'invoices.html')

dashboard_extras.register(app, get_session, reminder_text)  # /api/calendar, /api/messages, /api/invoices
dashboard_more.register(app, get_session)  # /api/settings, /api/activity, /api/program, /api/account, /api/reports
dashboard_people.register(app, get_session)  # /api/contacts, /api/goals
whatsapp.register(app, lambda: SESSIONS)
whatsapp.wa.inbox = dbwastore.Inbox()  # buyers' replies for logged-in users go to the database inbox (db/whatsapp_store.py)  # /webhook/whatsapp (Meta calls it), /api/whatsapp/status

@app.get('/contacts')  # buyers + people you add: request a payment, note a payment you made
def contacts_page():
    return page(FRONTEND / 'dashboard' / 'contacts.html')

@app.get('/goals')  # personal savings goals with auto-save
def goals_page():
    return page(FRONTEND / 'dashboard' / 'goals.html')

@app.get('/settings')  # general, notifications, security, appearance
def settings_page():
    return page(FRONTEND / 'dashboard' / 'settings.html')

@app.get('/help')  # problems you may meet and how to fix them
def help_page():
    return page(FRONTEND / 'dashboard' / 'help.html')

@app.get('/activity')  # every invoice, payment and reminder
def activity_page():
    return page(FRONTEND / 'dashboard' / 'activity.html')

@app.get('/manage')  # where buyers pay you + reminder controls
def manage_page():
    return page(FRONTEND / 'dashboard' / 'manage.html')

@app.get('/program')  # points, tiers and challenges for collecting on time
def program_page():
    return page(FRONTEND / 'dashboard' / 'program.html')

@app.get('/account')  # profile, bank accounts, safety, usage
def account_page():
    return page(FRONTEND / 'dashboard' / 'account.html')

@app.get('/reports')  # billed vs collected, outstanding by buyer, statements
def reports_page():
    return page(FRONTEND / 'dashboard' / 'reports.html')

@app.get('/whatsapp')  # OWNER setup page (Meta keys, templates, webhook). Not linked anywhere; 404 for everyone but the owner's own computer
def whatsapp_page(request: Request):
    if not whatsapp._local(request):
        raise HTTPException(404)
    return page(FRONTEND / 'dashboard' / 'whatsapp.html')

@app.get('/api/dashboard')
def api_dashboard(sid: str):  # read-only: the dashboard shows the same dues the voice page keeps for this session id
    s = get_session(sid)
    return build_dashboard(s['dues'], payments=dashboard_more.payments(s))

class FreshStatic(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers['Cache-Control'] = 'no-cache'  # browser re-checks every time (cheap 304 if unchanged), so edited CSS/JS show up on a normal refresh
        return r

app.mount('/static', FreshStatic(directory=FRONTEND), name='static')  # /static/css/..., /static/js/... map to frontend/css, frontend/js

def _lan_ip():
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))  # UDP: nothing is sent, it only asks the OS which network card it would use
            return s.getsockname()[0]
    except OSError:
        return None


if __name__ == '__main__':
    import sys

    import uvicorn #type: ignore
    lan = bool(os.getenv('HOST_ALL')) or '--lan' in sys.argv      # python app.py --lan  ->  reachable from a phone on the same Wi-Fi
    host, port = ('0.0.0.0' if lan else '127.0.0.1'), int(os.getenv('PORT', '5000'))
    ip = _lan_ip()
    print('\n  Dues Desk')
    print(f'  on this computer : http://127.0.0.1:{port}')
    if lan and ip:
        print(f'  on your phone    : http://{ip}:{port}   (phone on the same Wi-Fi; allow Python in the Windows firewall if asked)')
    elif not lan:
        print('  on your phone    : not reachable yet. Stop this and run:  python app.py --lan')
    print('  An account lives in the database of the server it was created on: use the SAME address on every device.\n')
    uvicorn.run(app, host=host, port=port)

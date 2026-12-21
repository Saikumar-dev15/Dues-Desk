"""Accounts and sign-in for Dues Desk.

How people get in
  Sign up          POST /api/auth/otp/request {phone, purpose:'signup'}  ->  POST /api/auth/signup
                   {name, shopName, phone, code, username, password, agree, language}
  Sign in          POST /api/auth/signin {identifier, password}      identifier = username or mobile number
  Mobile code      POST /api/auth/otp/request {phone, purpose:'login'}  ->  POST /api/auth/otp/verify {phone, code}
  Forgot password  POST /api/auth/password/forgot {identifier}      -> a code goes to the registered mobile
                   POST /api/auth/otp/verify {identifier, code, purpose:'reset'}  -> resetToken (one use, 10 minutes)
                   POST /api/auth/password/reset {resetToken, password, username?}  -> signs in; username is optional
  Guest (demo)     POST /api/auth/guest   (needs ALLOW_GUEST=1; lets you look around without an account)
  Google/Facebook  db/social.py
  Session          GET/PATCH /api/auth/me, POST /api/auth/logout

Settings
  AUTH_MODE        required (default: every page and /api call needs a login) | optional (old demo for visitors)
  SESSION_HOURS    12. The login ends after this many hours. The cookie is a browser-session cookie, so closing the
                   browser also signs out (for shared phones). Nothing is kept for 30 days.
  ALLOW_GUEST      1 (default) shows the "try without an account" button. Set 0 before real users arrive.
  APP_SECRET, APP_ENV, DEV_OTP_ECHO, COOKIE_SECURE, TRUST_PROXY: as before.
  REDIS_URL        where the one-time codes and the code rate limits live (db/otp_store.py). Empty -> the old PostgreSQL table
                   auth_otps, which is only safe for one process on a laptop. Sessions and accounts stay in PostgreSQL either way.
"""
import asyncio
import hashlib
import hmac
import logging
import os
import re
import secrets
import unicodedata
import time
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Request  # type: ignore
from fastapi.responses import JSONResponse  # type: ignore
from sqlalchemy import func, select, update  # type: ignore

from . import engine, otp_store, sms
from .models import LANGS, AuditLog, AuthOtp, AuthSession, User

log = logging.getLogger('dues-desk.auth')
router = APIRouter(prefix='/api/auth')
COOKIE, GUEST = 'dd_auth', 'dd_guest'
SESSION_HOURS = int(os.getenv('SESSION_HOURS') or 12)
OTP_MINUTES, MAX_ATTEMPTS, MAX_BAD_PASSWORDS, RESET_MINUTES = 10, 5, 5, 10
MODE = (os.getenv('AUTH_MODE') or 'required').strip().lower()
ALLOW_GUEST = (os.getenv('ALLOW_GUEST') or '1').strip() == '1'
PRODUCTION = (os.getenv('APP_ENV') or 'development').strip().lower() == 'production'
PBKDF_ROUNDS = 200_000
USERNAME = re.compile(r'[a-z][a-z0-9_.]{2,19}')
_dev_secret = secrets.token_hex(32)


class Refuse(Exception):
    """Stops a request with a short error code that the page translates. install() turns it into JSON."""

    def __init__(self, error, status=400, **extra):
        super().__init__(error)
        self.error, self.status, self.extra = error, status, extra


async def _refusal(request, exc):  # noqa: ARG001  (Starlette passes the request)
    return JSONResponse({'error': exc.error, **exc.extra}, status_code=exc.status)


def install(app):
    """Called once from app.py: answers Refuse with JSON and mounts the /api/auth routes."""
    app.add_exception_handler(Refuse, _refusal)
    app.include_router(router)


def gate_closed(request):
    """True when this request must come from a signed-in person (AUTH_MODE=required, and not a guest)."""
    return MODE == 'required' and not (ALLOW_GUEST and request.cookies.get(GUEST) == '1')


def _secret():
    s = os.getenv('APP_SECRET', '')
    if s:
        return s.encode()
    if PRODUCTION:
        raise RuntimeError('APP_SECRET must be set when APP_ENV=production')
    return _dev_secret.encode()  # fine on a laptop; codes and reset links stop working after a restart


def check_config():
    """Called at start-up: fail early on a bad production setup instead of at the first login."""
    _secret()
    if MODE not in ('optional', 'required'):
        raise RuntimeError('AUTH_MODE must be optional or required')
    if PRODUCTION and not sms.can_deliver() and os.getenv('DEV_OTP_ECHO') != '1':
        log.error('APP_ENV=production but OTP_PROVIDER=%s cannot send SMS: codes will not reach people until twilio or msg91 is set up', sms.provider())
    if PRODUCTION and not otp_store.enabled():
        log.error('APP_ENV=production but REDIS_URL is empty: one-time codes use the PostgreSQL table, where simultaneous requests can reuse a code and '
                  'beat the attempt and SMS limits. Set REDIS_URL.')


_INVISIBLE = dict.fromkeys(map(ord, '\u200b\u200c\u200d\u2060\ufeff\u00ad'), None)


def clean_text(raw):
    """What a phone keyboard really typed -> plain text: full-width letters become normal ones, invisible characters and odd spaces go."""
    return unicodedata.normalize('NFKC', str(raw or '')).translate(_INVISIBLE).strip()


def ascii_digits(s):
    """Digits typed on a Hindi / Telugu / Tamil / Kannada keyboard (१२३, ౧౨౩, ௧௨௩, ೧೨೩) -> 0-9."""
    return ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s)


def normalize_phone(raw):
    """'98765 43210', '+91 98765-43210', '09876543210', '९८७६५ ४३२१०' -> '+919876543210'. None if it is not an Indian-style mobile number."""
    p = re.sub(r'[\s\-().]', '', ascii_digits(clean_text(raw)))
    if p.startswith('+'):
        return p if re.fullmatch(r'\+[1-9]\d{7,14}', p) else None
    if p.startswith('00'):
        return normalize_phone('+' + p[2:])
    p = p.lstrip('0') if len(p) == 11 and p.startswith('0') else p
    if re.fullmatch(r'91[6-9]\d{9}', p):
        return '+' + p
    if re.fullmatch(r'[6-9]\d{9}', p):
        return '+91' + p
    return None


def normalize_username(raw):
    u = clean_text(raw).lower()
    return u if USERNAME.fullmatch(u) else None


def masked(phone):
    return '•••••' + (phone or '')[-4:]


def hash_password(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, PBKDF_ROUNDS)
    return f'pbkdf2_sha256${PBKDF_ROUNDS}${salt.hex()}${dk.hex()}'


def check_password(pw, stored):
    try:
        _, rounds, salt, want = stored.split('$')
        got = hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(got.hex(), want)
    except (ValueError, AttributeError):
        return False


def new_password(raw):
    """A password being CREATED (sign-up, reset): spaces or invisible characters a phone keyboard added at the ends are dropped, so the same
    password typed on a laptop later matches. (Sign-in still tries exactly what was typed first, so older passwords keep working.)"""
    return str(raw or '').translate(_INVISIBLE).strip()


def password_candidates(pw):
    """The password as typed, then what a phone keyboard may have changed without the person noticing (a space added after the word,
    full-width characters). The exact text is always tried first, so a password that really has such characters still works."""
    pw = str(pw or '')
    out = [pw]
    for alt in (pw.strip(), unicodedata.normalize('NFKC', pw).translate(_INVISIBLE).strip()):
        if alt and alt not in out:
            out.append(alt)
    return out


async def password_ok(pw, stored):
    for cand in password_candidates(pw):
        if await asyncio.to_thread(check_password, cand, stored):
            return True
    return False


def _hash_code(phone, code, purpose):
    return hmac.new(_secret(), f'{purpose}:{phone}:{code}'.encode(), hashlib.sha256).hexdigest()


def _hash_token(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def client_ip(request: Request):
    if os.getenv('TRUST_PROXY') == '1':
        fwd = request.headers.get('x-forwarded-for', '')
        if fwd:
            return fwd.split(',')[0].strip()[:64]
    return (request.client.host if request.client else '')[:64]


def picked_languages(u: User):
    return [c for c in (u.languages or '').split(',') if c]


def user_json(u: User):
    picks = picked_languages(u)
    return {'id': str(u.id), 'phone': u.phone, 'username': u.username, 'name': u.name, 'shopName': u.shop_name,
            'language': u.language, 'languages': picks, 'needsLanguage': not picks}


async def find_user(db, identifier):
    """The account for a username or a mobile number (the sign-in box takes either, in any of the usual ways of typing it)."""
    ident = clean_text(identifier).lstrip('@')
    if re.search(r'[a-zA-Z]', ident):
        return (await db.execute(select(User).where(User.username == ident.lower()))).scalar_one_or_none()
    phone = normalize_phone(ident)
    if not phone:
        return None
    return (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()


async def current_user(request: Request):
    """The signed-in User for this request, or None. Looked up once per request."""
    if hasattr(request.state, 'dd_user'):
        return request.state.dd_user
    user = None
    tok = request.cookies.get(COOKIE)
    if tok and len(tok) < 100:
        now = datetime.utcnow()
        async with engine.session() as db:
            row = (await db.execute(select(AuthSession, User).join(User, User.id == AuthSession.user_id).where(
                AuthSession.token_hash == _hash_token(tok), AuthSession.revoked_at.is_(None), AuthSession.expires_at > now, User.is_active.is_(True)))).first()
            if row:
                sess, user = row
                request.state.dd_session_id = sess.id
                if now - sess.last_seen_at > timedelta(minutes=10):  # at most one write per 10 minutes
                    await db.execute(update(AuthSession).where(AuthSession.id == sess.id).values(last_seen_at=now))
                    await db.commit()
    request.state.dd_user = user
    return user


async def open_session(request, db, user, now):
    """Adds a login session for user (the caller commits). Returns the token the browser keeps."""
    tok = secrets.token_urlsafe(32)
    user.last_login_at = now
    db.add(AuthSession(user_id=user.id, token_hash=_hash_token(tok), user_agent=(request.headers.get('user-agent') or '')[:200],
                       ip=client_ip(request), expires_at=now + timedelta(hours=SESSION_HOURS)))
    return tok


def set_session_cookie(resp, request, tok):
    secure = os.getenv('COOKIE_SECURE') == '1' or request.url.scheme == 'https' or request.headers.get('x-forwarded-proto') == 'https'
    # no max_age: a browser-session cookie, so closing the browser signs the person out
    resp.set_cookie(COOKIE, tok, httponly=True, secure=secure, samesite='lax', path='/')


def _reset_token(user):
    exp = int(time.time()) + RESET_MINUTES * 60
    fp = (user.password_hash or '')[-16:]  # changes when the password changes, so a reset link works only once
    sig = hmac.new(_secret(), f'reset:{user.id}:{exp}:{fp}'.encode(), hashlib.sha256).hexdigest()[:40]
    return f'{user.id}.{exp}.{sig}'


async def _user_from_reset(db, token):
    try:
        uid, exp, sig = str(token or '').split('.')
        if int(exp) < time.time():
            return None
        user = await db.get(User, uuid.UUID(uid))
    except (ValueError, TypeError):
        return None
    if user is None or not user.is_active:
        return None
    fp = (user.password_hash or '')[-16:]
    want = hmac.new(_secret(), f'reset:{user.id}:{exp}:{fp}'.encode(), hashlib.sha256).hexdigest()[:40]
    return user if hmac.compare_digest(want, sig) else None


async def _check_code(db, phone, code, purpose, now):
    """(None, 0) when the code is right, and it is used up. Otherwise (error, tries left). The caller commits (PostgreSQL mode only)."""
    if otp_store.enabled():  # Redis decides atomically; `db` and `now` are not needed
        try:
            return await otp_store.verify(phone, purpose, _hash_code(phone, code, purpose), MAX_ATTEMPTS)
        except otp_store.OtpUnavailable:
            raise Refuse('otp_unavailable', 503)
    otp = (await db.execute(select(AuthOtp).where(AuthOtp.phone == phone, AuthOtp.purpose == purpose, AuthOtp.consumed_at.is_(None),
                                                  AuthOtp.expires_at > now).order_by(AuthOtp.created_at.desc()).limit(1))).scalar_one_or_none()
    if otp is None:
        return 'code_expired', 0
    if otp.attempts >= MAX_ATTEMPTS:
        return 'too_many_attempts', 0
    if not hmac.compare_digest(otp.code_hash, _hash_code(phone, code, purpose)):
        otp.attempts += 1
        return 'wrong_code', max(0, MAX_ATTEMPTS - otp.attempts)
    otp.consumed_at = now
    return None, 0


def _code_refusal(error, left):
    return Refuse(error, 429 if error == 'too_many_attempts' else 400, attemptsLeft=left)


async def _send(request, phone, purpose):
    """Rate-limit, store and send one 6-digit code. Returns what the page needs."""
    if PRODUCTION and not sms.can_deliver() and os.getenv('DEV_OTP_ECHO') != '1':
        raise Refuse('sms_not_configured', 503)
    now, ip = datetime.utcnow(), client_ip(request)
    code = f'{secrets.randbelow(10**6):06d}'
    if otp_store.enabled():  # Redis: the limits and the stored code are handled in ONE atomic step (db/otp_store.py)
        try:
            await otp_store.issue(phone, purpose, ip, _hash_code(phone, code, purpose), OTP_MINUTES * 60)
        except otp_store.RateLimited as e:
            raise Refuse('too_many_requests', 429, retryAfter=e.retry_after)
        except otp_store.OtpUnavailable:
            raise Refuse('otp_unavailable', 503)
    else:  # PostgreSQL (laptop / tests / no Redis yet)
        async with engine.session() as db:
            def count(col, val, mins):
                return db.scalar(select(func.count()).select_from(AuthOtp).where(col == val, AuthOtp.created_at > now - timedelta(minutes=mins)))
            if await count(AuthOtp.phone, phone, 10) >= 3 or await count(AuthOtp.phone, phone, 1440) >= 10 or (ip and await count(AuthOtp.ip, ip, 60) >= 20):
                raise Refuse('too_many_requests', 429)
            db.add(AuthOtp(phone=phone, purpose=purpose, code_hash=_hash_code(phone, code, purpose), ip=ip, expires_at=now + timedelta(minutes=OTP_MINUTES)))
            await db.commit()
    try:
        await sms.send_otp(phone, code)
    except sms.SmsError:
        raise Refuse('sms_failed', 502)
    out = {'ok': True, 'expiresIn': OTP_MINUTES * 60, 'maskedPhone': masked(phone)}
    if os.getenv('DEV_OTP_ECHO') == '1' and not PRODUCTION:
        out['devCode'] = code
    return out


@router.post('/otp/request')
async def otp_request(request: Request, j: dict):
    purpose = j.get('purpose') or 'login'
    if purpose not in ('login', 'signup'):
        raise Refuse('bad_purpose')
    phone = normalize_phone(j.get('phone'))
    if not phone:
        raise Refuse('bad_phone')
    async with engine.session() as db:
        user = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
    if purpose == 'signup' and user is not None:
        raise Refuse('phone_taken', 409)
    if purpose == 'login':
        if user is None:
            raise Refuse('no_account', 404)
        if not user.is_active:
            raise Refuse('account_disabled', 403)
    return await _send(request, phone, purpose)


@router.post('/otp/verify')
async def otp_verify(request: Request, j: dict):
    """Sign in with a mobile code (purpose 'login'), or get a reset token (purpose 'reset', by username or mobile)."""
    purpose = j.get('purpose') or 'login'
    if purpose not in ('login', 'reset'):
        raise Refuse('bad_purpose')
    code = re.sub(r'\D', '', str(j.get('code') or ''))
    if len(code) != 6:
        raise Refuse('bad_code')
    now = datetime.utcnow()
    async with engine.session() as db:
        if purpose == 'reset':
            user = await find_user(db, j.get('identifier'))
        else:
            phone = normalize_phone(j.get('phone'))
            if not phone:
                raise Refuse('bad_phone')
            user = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
        if user is None or not user.phone:
            raise Refuse('no_account', 404)
        if not user.is_active:
            raise Refuse('account_disabled', 403)
        error, left = await _check_code(db, user.phone, code, purpose, now)
        if error:
            await db.commit()
            raise _code_refusal(error, left)
        await db.commit()  # the code is used up
        if purpose == 'reset':
            return {'resetToken': _reset_token(user), 'expiresIn': RESET_MINUTES * 60}
        tok = await open_session(request, db, user, now)
        db.add(AuditLog(user_id=user.id, action='login', ip=client_ip(request)))
        await db.commit()
        body = {'user': user_json(user), 'new': False}
    r = JSONResponse(body)
    set_session_cookie(r, request, tok)
    return r


@router.post('/signup')
async def signup(request: Request, j: dict):
    name = str(j.get('name') or '').strip()[:120]
    shop = str(j.get('shopName') or '').strip()[:160]
    if len(name) < 2:
        raise Refuse('bad_name')
    if len(shop) < 2:
        raise Refuse('bad_shop')
    phone = normalize_phone(j.get('phone'))
    if not phone:
        raise Refuse('bad_phone')
    username = normalize_username(j.get('username'))
    if not username:
        raise Refuse('bad_username')
    password = new_password(j.get('password'))
    if not 8 <= len(password) <= 72:
        raise Refuse('weak_password')
    if j.get('agree') is not True:
        raise Refuse('must_agree')
    code = re.sub(r'\D', '', str(j.get('code') or ''))
    if len(code) != 6:
        raise Refuse('bad_code')
    # the languages are picked while creating the account (1 or 2). Leaving them out sends the person to the picker later.
    raw_picks = j.get('languages')
    picks = []
    if raw_picks is not None:
        if not isinstance(raw_picks, list):
            raise Refuse('pick_one_or_two')
        for c in raw_picks:
            if c in LANGS and c not in picks:
                picks.append(c)
        if not 1 <= len(picks) <= 2:
            raise Refuse('pick_one_or_two')
    lang = picks[0] if picks else 'en'
    now = datetime.utcnow()
    async with engine.session() as db:
        if (await db.execute(select(User.id).where(User.phone == phone))).first():
            raise Refuse('phone_taken', 409)
        if (await db.execute(select(User.id).where(User.username == username))).first():
            raise Refuse('username_taken', 409)
        error, left = await _check_code(db, phone, code, 'signup', now)
        if error:
            await db.commit()
            raise _code_refusal(error, left)
        await db.commit()
        user = User(id=uuid.uuid4(), phone=phone, username=username, password_hash=await asyncio.to_thread(hash_password, password),
                    name=name, shop_name=shop, language=lang, languages=','.join(picks), created_at=now)
        db.add(user)
        await db.flush()
        tok = await open_session(request, db, user, now)
        db.add(AuditLog(user_id=user.id, action='signup', ip=client_ip(request)))
        await db.commit()
        body = {'user': user_json(user), 'new': True}
    r = JSONResponse(body)
    set_session_cookie(r, request, tok)
    return r


@router.post('/signin')
async def signin(request: Request, j: dict):
    ident = str(j.get('identifier') or '').strip()
    password = str(j.get('password') or '')
    if not ident:
        raise Refuse('bad_identifier')
    now = datetime.utcnow()
    async with engine.session() as db:
        user = await find_user(db, ident)
        if user is None or not user.password_hash:
            raise Refuse('bad_credentials', 401, canUseOtp=True)
        if not user.is_active:
            raise Refuse('account_disabled', 403)
        failed = await db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.user_id == user.id, AuditLog.action == 'login_failed', AuditLog.created_at > now - timedelta(minutes=15)))
        if failed >= MAX_BAD_PASSWORDS:
            raise Refuse('too_many_attempts', 429, canUseOtp=True)
        if not await password_ok(password, user.password_hash):
            db.add(AuditLog(user_id=user.id, action='login_failed', ip=client_ip(request)))
            await db.commit()
            raise Refuse('wrong_password', 401, canUseOtp=True, attemptsLeft=max(0, MAX_BAD_PASSWORDS - failed - 1))
        tok = await open_session(request, db, user, now)
        db.add(AuditLog(user_id=user.id, action='login', ip=client_ip(request)))
        await db.commit()
        body = {'user': user_json(user), 'new': False}
    r = JSONResponse(body)
    set_session_cookie(r, request, tok)
    return r


@router.post('/password/forgot')
async def password_forgot(request: Request, j: dict):
    ident = str(j.get('identifier') or '').strip()
    if not ident:
        raise Refuse('bad_identifier')
    async with engine.session() as db:
        user = await find_user(db, ident)
    if user is None:
        raise Refuse('no_account', 404)
    if not user.phone:
        raise Refuse('no_phone_on_account')
    if not user.is_active:
        raise Refuse('account_disabled', 403)
    return await _send(request, user.phone, 'reset')


@router.post('/password/reset')
async def password_reset(request: Request, j: dict):
    password = new_password(j.get('password'))
    if not 8 <= len(password) <= 72:
        raise Refuse('weak_password')
    now = datetime.utcnow()
    async with engine.session() as db:
        user = await _user_from_reset(db, j.get('resetToken'))
        if user is None:
            raise Refuse('reset_expired')
        raw_name = str(j.get('username') or '').strip()
        if raw_name:
            want = normalize_username(raw_name)
            if not want:
                raise Refuse('bad_username')
            if want != user.username:
                if (await db.execute(select(User.id).where(User.username == want, User.id != user.id))).first():
                    raise Refuse('username_taken', 409)
                user.username = want
        user.password_hash = await asyncio.to_thread(hash_password, password)
        tok = await open_session(request, db, user, now)
        db.add(AuditLog(user_id=user.id, action='password_reset', ip=client_ip(request)))
        await db.commit()
        body = {'user': user_json(user), 'new': False}
    r = JSONResponse(body)
    set_session_cookie(r, request, tok)
    return r


@router.post('/guest')
async def guest():
    if not ALLOW_GUEST:
        raise Refuse('guest_off', 403)
    r = JSONResponse({'ok': True})
    r.set_cookie(GUEST, '1', httponly=True, samesite='lax', path='/')  # browser-session cookie, like the login
    return r


@router.get('/me')
async def me(request: Request):
    u = await current_user(request)
    return {'user': user_json(u) if u else None, 'mode': MODE, 'guestAllowed': ALLOW_GUEST, 'guest': request.cookies.get(GUEST) == '1'}


@router.patch('/me')
async def update_me(request: Request, j: dict):
    u = await current_user(request)
    if not u:
        raise Refuse('login_required', 401)
    vals = {}
    if 'language' in j:
        allowed = picked_languages(u) or list(LANGS)   # only the languages this person picked
        if j['language'] not in allowed:
            raise Refuse('bad_language')
        vals['language'] = j['language']
    for k, col, n in (('name', 'name', 120), ('shopName', 'shop_name', 160)):
        if k in j:
            vals[col] = str(j[k] or '').strip()[:n]
    if vals:
        async with engine.session() as db:
            await db.execute(update(User).where(User.id == u.id).values(**vals))
            await db.commit()
        for k, v in vals.items():
            setattr(u, k, v)
    return {'user': user_json(u)}


@router.post('/languages')
async def set_languages(request: Request, j: dict):
    """The picker after sign-up: one or two languages. The first one becomes the main language."""
    u = await current_user(request)
    if not u:
        raise Refuse('login_required', 401)
    raw = j.get('languages')
    if not isinstance(raw, list):
        raise Refuse('pick_one_or_two')
    picks = []
    for c in raw:
        if c in LANGS and c not in picks:
            picks.append(c)
    if not 1 <= len(picks) <= 2:
        raise Refuse('pick_one_or_two')
    async with engine.session() as db:
        await db.execute(update(User).where(User.id == u.id).values(languages=','.join(picks), language=picks[0]))
        await db.commit()
    u.languages, u.language = ','.join(picks), picks[0]
    return {'user': user_json(u)}


@router.post('/logout')
async def logout(request: Request):
    await current_user(request)
    sid = getattr(request.state, 'dd_session_id', None)
    if sid:
        async with engine.session() as db:
            await db.execute(update(AuthSession).where(AuthSession.id == sid).values(revoked_at=datetime.utcnow()))
            await db.commit()
    r = JSONResponse({'ok': True})
    r.delete_cookie(COOKIE, path='/')
    r.delete_cookie(GUEST, path='/')
    return r

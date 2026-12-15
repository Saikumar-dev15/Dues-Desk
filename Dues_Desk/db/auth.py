"""Phone + one-time-code login.   POST /api/auth/otp/request  ->  POST /api/auth/otp/verify  ->  cookie dd_auth.

AUTH_MODE   optional (default)  visitors who are not logged in still get the old in-memory demo; logged-in users are saved.
            required            every /api/* call (and every page) needs a login.
APP_SECRET  long random string; keys the OTP hashes. REQUIRED in production (APP_ENV=production).
APP_ENV     development (default) | production
DEV_OTP_ECHO=1   also return the code in the response (demo/hackathon only, ignored when APP_ENV=production)
COOKIE_SECURE=1  force the Secure flag (otherwise set automatically when the request came over https)
TRUST_PROXY=1    read the visitor IP from X-Forwarded-For (set on Render/Heroku/behind nginx)
"""
import hashlib
import hmac
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Request #type: ignore 
from fastapi.responses import JSONResponse  #type: ignore 
from sqlalchemy import func, select, update  #type: ignore 

from . import sms
from . import engine
from .models import LANGS, AuditLog, AuthOtp, AuthSession, User

log = logging.getLogger('dues-desk.auth')
router = APIRouter(prefix='/api/auth')
COOKIE = 'dd_auth'
SESSION_DAYS = 30
OTP_MINUTES = 10
MAX_ATTEMPTS = 5
MODE = (os.getenv('AUTH_MODE') or 'optional').strip().lower()
PRODUCTION = (os.getenv('APP_ENV') or 'development').strip().lower() == 'production'
_dev_secret = secrets.token_hex(32)


def _secret():
    s = os.getenv('APP_SECRET', '')
    if s:
        return s.encode()
    if PRODUCTION:
        raise RuntimeError('APP_SECRET must be set when APP_ENV=production')
    return _dev_secret.encode()  # fine on a laptop; OTPs sent before a restart stop working


def check_config():
    """Called at start-up: fail early on a bad production setup instead of at the first login."""
    _secret()
    if MODE not in ('optional', 'required'):
        raise RuntimeError('AUTH_MODE must be optional or required')
    if PRODUCTION and not sms.can_deliver() and os.getenv('DEV_OTP_ECHO') != '1':
        log.error('APP_ENV=production but OTP_PROVIDER=%s cannot send SMS: logins will fail until twilio or msg91 is set up', sms.provider())


def normalize_phone(raw):
    """'98765 43210', '+91 98765-43210', '09876543210' -> '+919876543210'. Returns None if it does not look like a phone number."""
    p = re.sub(r'[\s\-().]', '', str(raw or ''))
    if p.startswith('+'):
        return p if re.fullmatch(r'\+[1-9]\d{7,14}', p) else None
    if p.startswith('00'):
        return normalize_phone('+' + p[2:])
    p = p.lstrip('0') if len(p) == 11 and p.startswith('0') else p
    if re.fullmatch(r'91[6-9]\d{9}', p):
        return '+' + p
    if re.fullmatch(r'[6-9]\d{9}', p):  # Indian mobile numbers start with 6-9
        return '+91' + p
    return None


def _hash_code(phone, code):
    return hmac.new(_secret(), f'{phone}:{code}'.encode(), hashlib.sha256).hexdigest()


def _hash_token(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def client_ip(request: Request):
    if os.getenv('TRUST_PROXY') == '1':
        fwd = request.headers.get('x-forwarded-for', '')
        if fwd:
            return fwd.split(',')[0].strip()[:64]
    return (request.client.host if request.client else '')[:64]


def user_json(u: User):
    return {'id': str(u.id), 'phone': u.phone, 'name': u.name, 'shopName': u.shop_name, 'language': u.language}


def _bad(code, status=400, **extra):
    return JSONResponse({'error': code, **extra}, status_code=status)


async def current_user(request: Request):
    """The logged-in User for this request, or None. Looked up once per request."""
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


@router.post('/otp/request')
async def otp_request(request: Request, j: dict):
    phone = normalize_phone(j.get('phone'))
    if not phone:
        return _bad('bad_phone')
    if PRODUCTION and not sms.can_deliver() and os.getenv('DEV_OTP_ECHO') != '1':
        return _bad('sms_not_configured', 503)
    ip, now = client_ip(request), datetime.utcnow()
    async with engine.session() as db:
        def count(col, val, mins):
            return db.scalar(select(func.count()).select_from(AuthOtp).where(col == val, AuthOtp.created_at > now - timedelta(minutes=mins)))
        if await count(AuthOtp.phone, phone, 10) >= 3 or await count(AuthOtp.phone, phone, 1440) >= 10 or (ip and await count(AuthOtp.ip, ip, 60) >= 20):
            return _bad('too_many_requests', 429)
        code = f'{secrets.randbelow(10**6):06d}'
        db.add(AuthOtp(phone=phone, code_hash=_hash_code(phone, code), ip=ip, expires_at=now + timedelta(minutes=OTP_MINUTES)))
        await db.commit()
    try:
        await sms.send_otp(phone, code)
    except sms.SmsError:
        return _bad('sms_failed', 502)
    out = {'ok': True, 'expiresIn': OTP_MINUTES * 60}
    if os.getenv('DEV_OTP_ECHO') == '1' and not PRODUCTION:
        out['devCode'] = code
    return out


@router.post('/otp/verify')
async def otp_verify(request: Request, j: dict):
    phone, code = normalize_phone(j.get('phone')), re.sub(r'\D', '', str(j.get('code') or ''))
    if not phone or len(code) != 6:
        return _bad('bad_code')
    ip, now = client_ip(request), datetime.utcnow()
    async with engine.session() as db:
        otp = (await db.execute(select(AuthOtp).where(AuthOtp.phone == phone, AuthOtp.consumed_at.is_(None), AuthOtp.expires_at > now)
                                .order_by(AuthOtp.created_at.desc()).limit(1))).scalar_one_or_none()
        if otp is None:
            return _bad('code_expired', 400)
        if otp.attempts >= MAX_ATTEMPTS:
            return _bad('too_many_attempts', 429)
        if not hmac.compare_digest(otp.code_hash, _hash_code(phone, code)):
            otp.attempts += 1
            await db.commit()
            return _bad('wrong_code', 400, attemptsLeft=max(0, MAX_ATTEMPTS - otp.attempts))
        otp.consumed_at = now
        user = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
        created = user is None
        if created:
            lang = j.get('language') if j.get('language') in LANGS else 'hi'
            user = User(id=uuid.uuid4(), phone=phone, language=lang)
            db.add(user)
            await db.flush()  # the user row must exist before the session row that points at it
        elif not user.is_active:
            return _bad('account_disabled', 403)
        user.last_login_at = now
        token = secrets.token_urlsafe(32)
        db.add(AuthSession(user_id=user.id, token_hash=_hash_token(token), user_agent=(request.headers.get('user-agent') or '')[:200], ip=ip,
                           expires_at=now + timedelta(days=SESSION_DAYS)))
        db.add(AuditLog(user_id=user.id, action='signup' if created else 'login', ip=ip))
        await db.commit()
        body = {'user': user_json(user), 'new': created}
    r = JSONResponse(body)
    secure = os.getenv('COOKIE_SECURE') == '1' or request.url.scheme == 'https' or request.headers.get('x-forwarded-proto') == 'https'
    r.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, secure=secure, samesite='lax', path='/')
    return r


@router.get('/me')
async def me(request: Request):
    u = await current_user(request)
    return {'user': user_json(u) if u else None, 'mode': MODE}


@router.patch('/me')
async def update_me(request: Request, j: dict):
    u = await current_user(request)
    if not u:
        return _bad('login_required', 401)
    vals = {}
    if 'language' in j:
        if j['language'] not in LANGS:
            return _bad('bad_language')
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
    return r

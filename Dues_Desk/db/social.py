"""Google and Facebook sign-in (OAuth2, authorisation-code flow). A button only works once its keys are in .env.

GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET   Google Cloud console > APIs & Services > Credentials > OAuth client ID (Web application)
FACEBOOK_APP_ID, FACEBOOK_APP_SECRET     developers.facebook.com > your app > Facebook Login > Settings
PUBLIC_URL                               https://your-domain.example  (the address the providers send people back to;
                                         needed behind a proxy or on Render/Railway)
Register this redirect address with BOTH providers:
    {PUBLIC_URL}/api/auth/social/google/callback      and      {PUBLIC_URL}/api/auth/social/facebook/callback

A Google or Facebook account has no mobile number, so it signs in with that provider only. Forgot-password codes go to
a mobile number, so such an account cannot use them until a number is added to it.
"""
import hmac
import logging
import os
import secrets
import uuid
from datetime import datetime
from urllib.parse import urlencode

import httpx  # type: ignore
from fastapi import APIRouter, Request  # type: ignore
from fastapi.responses import RedirectResponse  # type: ignore
from sqlalchemy import select  # type: ignore

from . import auth, engine
from .models import AuditLog, User

log = logging.getLogger('dues-desk.social')
router = APIRouter(prefix='/api/auth/social')
STATE = 'dd_oauth'
PROVIDERS = {
    'google': {'id': 'GOOGLE_CLIENT_ID', 'secret': 'GOOGLE_CLIENT_SECRET', 'scope': 'openid email profile',
               'auth': 'https://accounts.google.com/o/oauth2/v2/auth', 'token': 'https://oauth2.googleapis.com/token'},
    'facebook': {'id': 'FACEBOOK_APP_ID', 'secret': 'FACEBOOK_APP_SECRET', 'scope': 'public_profile,email',
                 'auth': 'https://www.facebook.com/v19.0/dialog/oauth', 'token': 'https://graph.facebook.com/v19.0/oauth/access_token'},
}


def _base(request: Request):
    return (os.getenv('PUBLIC_URL') or str(request.base_url)).rstrip('/')


def _redirect_uri(request, provider):
    return f'{_base(request)}/api/auth/social/{provider}/callback'


@router.get('/{provider}/start')
async def start(provider: str, request: Request):
    p = PROVIDERS.get(provider)
    if not p or not os.getenv(p['id'], ''):
        return RedirectResponse('/login?social=off')  # the login page explains that it is not set up yet
    state = secrets.token_urlsafe(24)
    params = {'client_id': os.getenv(p['id']), 'redirect_uri': _redirect_uri(request, provider), 'response_type': 'code',
              'scope': p['scope'], 'state': state}
    if provider == 'google':
        params['prompt'] = 'select_account'  # always ask which Google account to use (shared phones)
    r = RedirectResponse(p['auth'] + '?' + urlencode(params))
    r.set_cookie(STATE, f'{provider}:{state}', max_age=600, httponly=True, samesite='lax', path='/')
    return r


async def _profile(provider, p, code, redirect_uri):
    """Trades the code for a token and returns {'id', 'name'} from the provider."""
    form = {'client_id': os.getenv(p['id'], ''), 'client_secret': os.getenv(p['secret'], ''), 'code': code,
            'redirect_uri': redirect_uri, 'grant_type': 'authorization_code'}
    async with httpx.AsyncClient(timeout=10) as c:
        if provider == 'google':
            t = await c.post(p['token'], data=form)
        else:
            t = await c.get(p['token'], params=form)
        t.raise_for_status()
        access = t.json()['access_token']
        h = {'Authorization': f'Bearer {access}'}
        if provider == 'google':
            u = (await c.get('https://openidconnect.googleapis.com/v1/userinfo', headers=h)).json()
            return {'id': u['sub'], 'name': u.get('name') or u.get('email') or ''}
        u = (await c.get('https://graph.facebook.com/v19.0/me', params={'fields': 'id,name'}, headers=h)).json()
        return {'id': u['id'], 'name': u.get('name', '')}


@router.get('/{provider}/callback')
async def callback(provider: str, request: Request, code: str = '', state: str = '', error: str = ''):
    p = PROVIDERS.get(provider)
    if not p or error or not code or not state:
        return RedirectResponse('/login?social=failed')
    if not hmac.compare_digest(request.cookies.get(STATE, ''), f'{provider}:{state}'):
        return RedirectResponse('/login?social=failed')  # not started from this browser: refuse (stops forged links)
    try:
        who = await _profile(provider, p, code, _redirect_uri(request, provider))
    except Exception:  # noqa: BLE001 - any provider error ends the same way for the person
        log.exception('%s sign-in failed', provider)
        return RedirectResponse('/login?social=failed')
    sid, now = f'{provider}:{who["id"]}', datetime.utcnow()
    async with engine.session() as db:
        user = (await db.execute(select(User).where(User.social_id == sid))).scalar_one_or_none()
        if user is None:
            user = User(id=uuid.uuid4(), social_id=sid, name=(who['name'] or '')[:120], language='hi', created_at=now)
            db.add(user)
            await db.flush()
            db.add(AuditLog(user_id=user.id, action='signup', detail={'via': provider}, ip=auth.client_ip(request)))
        elif not user.is_active:
            return RedirectResponse('/login?social=disabled')
        else:
            db.add(AuditLog(user_id=user.id, action='login', detail={'via': provider}, ip=auth.client_ip(request)))
        tok = await auth.open_session(request, db, user, now)
        await db.commit()
    r = RedirectResponse('/')
    auth.set_session_cookie(r, request, tok)
    r.delete_cookie(STATE, path='/')
    return r

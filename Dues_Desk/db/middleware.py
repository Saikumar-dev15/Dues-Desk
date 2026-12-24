"""Plugs the database into the existing app without touching the pages' code.

Every /api/* request from a logged-in user:   load their data -> run the normal handler -> save what changed.
Visitors who are not logged in (AUTH_MODE=optional) keep the old in-memory demo.
Requests of one user are handled one at a time (per-user lock), so two taps can never overwrite each other half-way.
"""
import asyncio
import logging
import weakref
from contextvars import ContextVar

from fastapi.responses import JSONResponse, RedirectResponse      #type: ignore 

from . import whatsapp_store as wastore
from . import auth
from . import engine
from . import store

log = logging.getLogger('dues-desk.db')
CURRENT_KEY = ContextVar('dd_session_key', default=None)  # 'u:<user id>' while a logged-in request runs
_locks = weakref.WeakValueDictionary()
SKIP = ('/api/auth/', '/api/config', '/api/tts')
WA_SEND_PATHS = ('/api/messages/send', '/api/messages/file', '/api/invoices/remind')  # the calls that can send a WhatsApp message
PICK_LANGUAGE = '/choose-language'
PAGES = {'/', '/dashboard', '/calendar', '/messages', '/invoices', '/contacts', '/goals', '/settings', '/help', '/activity', '/manage', '/program', '/account', '/reports'}


def session_key(sid):
    """app.py calls this: the session a request should use. A logged-in user always gets their own, whatever sid the browser sent."""
    return CURRENT_KEY.get() or sid


def _lock(key):
    lk = _locks.get(key)
    if lk is None:
        lk = _locks[key] = asyncio.Lock()
    return lk


def install(app, sessions, new_session):
    @app.middleware('http')
    async def database_state(request, call_next):
        path = request.url.path
        if (path in PAGES or path == PICK_LANGUAGE) and auth.gate_closed(request):  # the front door: no login (and no guest) -> the login page
            if not await auth.current_user(request):
                return RedirectResponse('/login')
        if path in PAGES:  # a signed-in person who has not picked languages yet sees the picker first
            person = await auth.current_user(request)
            if person is not None and not auth.picked_languages(person):
                return RedirectResponse(PICK_LANGUAGE)
        if not path.startswith('/api/') or path.startswith(SKIP):
            return await call_next(request)
        user = await auth.current_user(request)
        if user is None:
            if auth.gate_closed(request):
                return JSONResponse({'error': 'login_required'}, status_code=401)
            return await call_next(request)

        key = f'u:{user.id}'
        async with _lock(key):
            try:
                async with engine.session() as db:
                    dues, ws, snap = await store.load(db, user.id)
            except Exception:
                log.exception('could not load data for user %s', user.id)
                return JSONResponse({'error': 'database_unavailable'}, status_code=503)
            s = sessions.get(key)
            if s is None:
                s = sessions[key] = new_session([])  # a real user starts with an empty list, never the demo dues
            last_id = (s.get('last') or {}).get('id')
            if snap.conv is not None:  # carry on the conversation, even if another worker process started it
                for k in store.CONV_KEYS:
                    if k in snap.conv:
                        s[k] = snap.conv[k]
                last_id = snap.conv.get('last_id')
            s['dues'] = dues
            if ws is None:
                s.pop('ws', None)
            else:
                s['ws'] = ws
            import dashboard_extras as DX
            DX.seed_profile(s, user)          # name, shop and mobile typed at sign-up appear on the dashboard
            s['last'] = next((d for d in dues if d.get('id') == last_id), None) if last_id else None  # must be the freshly loaded object

            # WhatsApp: apply what buyers sent since this user's last request (the webhook only filed it), and load the sending limits
            import whatsapp as W
            applied = []
            try:
                async with engine.session() as db:
                    events = await wastore.pending_events(db, user.id)
                    counts = await wastore.sending_counts(db, user.id) if path.startswith(WA_SEND_PATHS) else None
                if events:
                    W.wa.apply_events(key, s, events)
                    applied = [e['id'] for e in events]
            except Exception:
                log.exception('could not read WhatsApp events for user %s', user.id)
                counts = None
            sent = []
            tokens = (CURRENT_KEY.set(key), W.SENT.set(sent), W.RATE.set({**counts, 'now': 0} if counts else None))
            try:
                response = await call_next(request)
            finally:
                W.RATE.reset(tokens[2]); W.SENT.reset(tokens[1]); CURRENT_KEY.reset(tokens[0])
            s = sessions.get(key)  # start() may have replaced the dict
            if s is not None:
                try:
                    async with engine.session() as db:
                        async with db.begin():
                            if W.wa.enabled and s.get('ws') is not None:      # keep "which phone belongs to whose chat" up to date for the webhook
                                fp = await wastore.sync_contacts(db, user.id, s['ws'], W.digits)
                                if fp:
                                    s['ws'][wastore.IDX_KEY] = fp
                            await store.save(db, user.id, s, snap)
                            await wastore.index_sent(db, user.id, sent)
                            await wastore.mark_processed(db, applied)
                except Exception:
                    log.exception('could not save data for user %s', user.id)
                    return JSONResponse({'error': 'save_failed'}, status_code=503)
            return response

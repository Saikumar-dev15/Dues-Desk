"""WhatsApp in the database: who owns a buyer's phone, whose chat a delivery tick belongs to, and the webhook inbox.

Flow of a buyer's reply
  Meta  --POST /webhook/whatsapp-->  whatsapp.ingest()  --owner_of_phone()-->  add_message()   (one INSERT, then answer 200)
  later: the shopkeeper's next request  -->  middleware: pending_events()  -->  whatsapp.apply_events()  -->  saved with the chat
Nothing is applied inside the webhook itself, so it cannot clash with whatever the shopkeeper is doing at that moment.
"""
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, select, update       #type: ignore 
from sqlalchemy.exc import SQLAlchemyError                      #type: ignore 
from sqlalchemy.dialects.postgresql import insert as pg_insert  #type: ignore 
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  #type: ignore 

from . import engine
from . import codec
from .models import WaContact, WaEvent, WaMessage

log = logging.getLogger('dues-desk.wa')


class InboxUnavailable(Exception):
    """The database could not take the event. The webhook then answers 503 so Meta delivers it again later (it retries for days)."""
    retry = True
IDX_KEY = '_wa_idx'  # fingerprint of the contact rows last written, kept inside the workspace JSON


def _insert(db, model):
    return (pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert)(model)


# ---------- webhook side (no login, no session) ----------
async def owner_of_phone(phone, wa_user_id=None):
    """The shopkeeper this buyer message is for: the one who wrote to this number most recently."""
    conds = []
    if phone:
        conds.append(WaContact.phone == phone)
    if wa_user_id:
        conds.append(WaContact.wa_user_id == wa_user_id)
    if not conds:
        return None
    from sqlalchemy import or_
    async with engine.session() as db:
        r = (await db.execute(select(WaContact.user_id).where(or_(*conds)).order_by(WaContact.last_out.desc()).limit(1))).first()
    return r[0] if r else None


async def owner_of_wamid(wamid):
    """-> (user_id, thread_id) of the shopkeeper chat this sent message lives in, or None."""
    async with engine.session() as db:
        r = (await db.execute(select(WaMessage.user_id, WaMessage.thread_id).where(WaMessage.wamid == wamid))).first()
    return (r[0], r[1]) if r else None


async def add_event(event_id, user_id, wamid, kind, data):
    """Store one webhook event. Returns False when we already have it (Meta repeats deliveries)."""
    async with engine.session() as db:
        st = _insert(db, WaEvent).values(id=event_id, user_id=user_id, wamid=wamid, kind=kind, data=data).on_conflict_do_nothing(index_elements=['id'])
        r = await db.execute(st)
        await db.commit()
        return (r.rowcount or 0) > 0


# ---------- shopkeeper side (inside a normal request, where the user's data is being loaded / saved) ----------
async def pending_events(db, user_id, limit=500):
    rows = (await db.execute(select(WaEvent).where(WaEvent.user_id == user_id, WaEvent.processed_at.is_(None))
                             .order_by(WaEvent.created_at, WaEvent.id).limit(limit))).scalars().all()
    return [{'id': r.id, 'kind': r.kind, 'wamid': r.wamid, 'data': r.data, 'created_at': r.created_at} for r in rows]


async def mark_processed(db, ids):
    if ids:
        await db.execute(update(WaEvent).where(WaEvent.id.in_(ids)).values(processed_at=datetime.utcnow()))


async def sending_counts(db, user_id):
    """For the sending limits: messages this user sent in the last hour, and reminders per phone in the last day."""
    now = datetime.utcnow()
    hour = await db.scalar(select(func.count()).select_from(WaMessage).where(WaMessage.user_id == user_id, WaMessage.created_at > now - timedelta(hours=1)))
    rows = (await db.execute(select(WaMessage.phone, func.count()).where(WaMessage.user_id == user_id, WaMessage.template.is_(True),
                                                                          WaMessage.created_at > now - timedelta(days=1)).group_by(WaMessage.phone))).all()
    return {'hour': hour or 0, 'tpl': {p: n for p, n in rows}}


async def index_sent(db, user_id, rows):
    """rows: [{wamid, thread, phone, template}] sent during this request. Also gives any early delivery tick its owner."""
    for r in rows:
        await db.execute(_insert(db, WaMessage).values(wamid=r['wamid'], user_id=user_id, thread_id=r['thread'], phone=r['phone'], template=r['template'])
                         .on_conflict_do_nothing(index_elements=['wamid']))
        await db.execute(update(WaEvent).where(WaEvent.wamid == r['wamid'], WaEvent.user_id.is_(None)).values(user_id=user_id))


def contact_rows(ws, digits):
    """Desired wa_contacts rows from a workspace: every person with a phone number."""
    out = {}
    chats = ws.get('chats') or {}
    for tid, p in (ws.get('people') or {}).items():
        d = digits(p.get('phone'))
        if d:
            wa = (chats.get(tid) or {}).get('wa') or {}
            out[(d, tid)] = {'last_out': wa.get('last_out') or '', 'wa_user_id': wa.get('user_id')}
    return out


async def sync_contacts(db, user_id, ws, digits):
    """Keep wa_contacts equal to the workspace. Cheap when nothing relevant changed (one fingerprint compare). Returns the new fingerprint or None."""
    want = contact_rows(ws, digits)
    fp = codec.fingerprint(sorted((k, v) for k, v in want.items()))
    if ws.get(IDX_KEY) == fp:
        return None
    await db.execute(delete(WaContact).where(WaContact.user_id == user_id))
    if want:
        await db.execute(_insert(db, WaContact), [dict(phone=d, user_id=user_id, thread_id=tid, **v) for (d, tid), v in want.items()])
    return fp


async def cleanup(db, days=14):
    """Old processed events, and orphan ticks nobody claimed. Called by `python -m db.manage cleanup`."""
    cut = datetime.utcnow() - timedelta(days=days)
    a = await db.execute(delete(WaEvent).where(WaEvent.processed_at.is_not(None), WaEvent.processed_at < cut))
    b = await db.execute(delete(WaEvent).where(WaEvent.user_id.is_(None), WaEvent.created_at < datetime.utcnow() - timedelta(days=1)))
    c = await db.execute(delete(WaMessage).where(WaMessage.created_at < datetime.utcnow() - timedelta(days=90)))
    return (a.rowcount or 0) + (b.rowcount or 0), c.rowcount or 0


def _guard(fn):
    async def wrapper(*a, **k):
        try:
            return await fn(*a, **k)
        except (SQLAlchemyError, OSError) as e:
            log.error('WhatsApp inbox: database unavailable (%s)', type(e).__name__)
            raise InboxUnavailable() from e
    wrapper.__name__ = fn.__name__
    return wrapper


class Inbox:
    """What whatsapp.py talks to (wa.inbox = Inbox()). Each method answers True when the event was stored for a logged-in shopkeeper,
    False when it is not theirs (the logged-out demo then handles it in memory, like before)."""

    @_guard
    async def add_message(self, m, phone, wa_user_id, meta, contacts):
        wamid = m.get('id')
        owner = await owner_of_phone(phone, wa_user_id) if wamid else None
        if owner is None:
            return False
        await add_event('m:' + wamid, owner, wamid, 'message', {'message': m, 'metadata': meta, 'contacts': contacts})
        return True

    @_guard
    async def add_status(self, wamid, status, err=None):
        who = await owner_of_wamid(wamid)
        if who is None:
            return False
        await add_event(f's:{wamid}:{status}', who[0], wamid, 'status', {'status': {'status': status, **({'errors': [err]} if err else {})}, 'thread': who[1]})
        return True

    @_guard
    async def add_status_event(self, st):
        """A delivery tick from Meta. If we do not know the message yet (the tick beat our save) it waits as an orphan and is claimed later."""
        wamid, status = st.get('id'), st.get('status')
        if not wamid or not status:
            return False
        who = await owner_of_wamid(wamid)
        await add_event(f's:{wamid}:{status}', who[0] if who else None, wamid, 'status', {'status': st, 'thread': who[1] if who else None})
        return who is not None

"""Load and save one user's data.

The existing pages keep a plain dict per user:  s['dues']  (open dues)  and  s['ws']  (calendar, chats, contacts, goals,
settings, paid invoices, attachments).  Nothing in those pages had to be rewritten: before a request we fill that dict
from the database, after the request we write back only what changed.

  open dues + paid invoices  ->  table dues        (one row each, indexed)
  everything else            ->  table workspaces  (one JSONB document per user)
  chat attachments           ->  table files       (bytes, loaded only when downloaded)
"""
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from . import codec
from .models import Conversation, Due, UserFile, Workspace

log = logging.getLogger('dues-desk.store')
COLUMN_KEYS = {'id', 'buyer', 'alias', 'amount', 'reason', 'date', 'new_promise', 'replied', 'sample', 'inv', 'created', 'paid_at'}
CONV_KEYS = ('step', 'due', 'fails', 'quiet', 'retry', 'rem', 'only')  # the voice conversation's own state
MAX_DUES = 20000  # per user; a hard stop against runaway loops, far above any real shop


class FileStub:
    """Stands in for the bytes of an attachment that has not been loaded; len() works, the bytes come from the database on download."""
    def __init__(self, size):
        self.size = size

    def __len__(self):
        return self.size


@dataclass
class Snapshot:
    """What the database held when the request began, so the save can tell what changed."""
    due_fp: dict = field(default_factory=dict)
    ws_fp: str | None = None
    ws_version: int | None = None
    file_ids: set = field(default_factory=set)
    conv: dict | None = None
    conv_fp: str | None = None


def _num(x):
    x = float(x)
    return int(x) if x == int(x) else x


def _to_dict(r: Due):
    d = dict(r.extra or {})
    d.update(id=r.id, buyer=r.buyer, amount=_num(r.amount), date=r.promised_on, replied=bool(r.replied))
    if r.alias:
        d['alias'] = r.alias
    if r.reason is not None:
        d['reason'] = r.reason
    if r.new_promise:
        d['new_promise'] = r.new_promise
    if r.sample:
        d['sample'] = True
    if r.inv:
        d['inv'] = r.inv
    if r.created_at:
        d['created'] = r.created_at
    if r.paid_at:
        d['paid_at'] = r.paid_at
    return d


def _to_row(user_id, d):
    return dict(user_id=user_id, id=str(d['id']), buyer=str(d['buyer'])[:200], alias=(d.get('alias') or None), amount=d['amount'],
                reason=(d.get('reason') or None), promised_on=d['date'], new_promise=d.get('new_promise'), replied=bool(d.get('replied')),
                sample=bool(d.get('sample')), inv=d.get('inv'), created_at=d.get('created'), paid_at=d.get('paid_at'),
                extra={k: v for k, v in d.items() if k not in COLUMN_KEYS}, updated_at=datetime.utcnow())


def _upsert(db, model):
    return (pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert)(model)


async def load(db, user_id):
    """-> (dues, ws_or_None, Snapshot)"""
    snap = Snapshot()
    rows = (await db.execute(select(Due).where(Due.user_id == user_id).limit(MAX_DUES))).scalars().all()
    open_, paid = [], []
    for r in rows:
        d = _to_dict(r)
        snap.due_fp[r.id] = codec.fingerprint(d)
        (paid if r.paid_at else open_).append(d)
    open_.sort(key=lambda d: (d.get('created') or d['date'], d['id']), reverse=True)  # newest first, like the in-memory list
    paid.sort(key=lambda d: d['paid_at'], reverse=True)

    w = (await db.execute(select(Workspace).where(Workspace.user_id == user_id))).scalar_one_or_none()
    ws = None
    if w is not None:
        ws = dict(w.data or {})
        snap.ws_version = w.version
        snap.ws_fp = codec.fingerprint(ws)
    c = (await db.execute(select(Conversation.data).where(Conversation.user_id == user_id))).scalar_one_or_none()
    if c is not None:
        snap.conv, snap.conv_fp = c, codec.fingerprint(c)
    files = (await db.execute(select(UserFile.id, UserFile.name, UserFile.size).where(UserFile.user_id == user_id))).all()
    if files and ws is None:
        ws = {}
    if ws is not None:
        ws['paid'] = paid
        ws['files'] = {f.id: {'name': f.name, 'data': FileStub(f.size)} for f in files}
        snap.file_ids = {f.id for f in files}
    elif paid:
        ws = {'paid': paid, 'files': {}}
    return open_, ws, snap


async def save(db, user_id, s, snap: Snapshot):
    """Write back what changed since load(). Returns a short summary (handy in logs and tests)."""
    ws = s.get('ws')
    paid = (ws or {}).get('paid', [])
    out = {'dues': 0, 'deleted': 0, 'ws': False, 'files': 0}
    seen, rows = set(), []
    for d in list(s['dues']) + list(paid):
        d.setdefault('id', 'd' + uuid.uuid4().hex[:8])
        seen.add(d['id'])
        if snap.due_fp.get(d['id']) != codec.fingerprint(d):
            rows.append(_to_row(user_id, d))
    if len(seen) > MAX_DUES:
        raise ValueError('too many dues for one user')
    if rows:
        st = _upsert(db, Due)
        cols = [c for c in rows[0] if c not in ('user_id', 'id')]
        await db.execute(st.on_conflict_do_update(index_elements=['user_id', 'id'], set_={c: st.excluded[c] for c in cols}), rows)
        out['dues'] = len(rows)
    gone = set(snap.due_fp) - seen
    if gone:
        await db.execute(delete(Due).where(Due.user_id == user_id, Due.id.in_(gone)))
        out['deleted'] = len(gone)

    conv = {k: s.get(k) for k in CONV_KEYS}
    conv['last_id'] = (s.get('last') or {}).get('id')
    cfp = codec.fingerprint(conv)
    if cfp != snap.conv_fp:
        st = _upsert(db, Conversation).values(user_id=user_id, data=conv)
        await db.execute(st.on_conflict_do_update(index_elements=['user_id'], set_={'data': st.excluded.data, 'updated_at': datetime.utcnow()}))
        out['conv'] = True

    if ws is not None:
        data = {k: v for k, v in ws.items() if k not in ('paid', 'files')}
        fp = codec.fingerprint(data)
        if fp != snap.ws_fp:
            if snap.ws_version is None:
                st = _upsert(db, Workspace).values(user_id=user_id, data=data, version=1)
                await db.execute(st.on_conflict_do_update(index_elements=['user_id'], set_={'data': st.excluded.data, 'version': Workspace.version + 1}))
            else:
                r = await db.execute(update(Workspace).where(Workspace.user_id == user_id, Workspace.version == snap.ws_version)
                                     .values(data=data, version=snap.ws_version + 1, updated_at=datetime.utcnow()))
                if r.rowcount == 0:  # another device saved in between: last writer wins, but say so
                    log.warning('workspace conflict for user %s (expected v%s)', user_id, snap.ws_version)
                    await db.execute(update(Workspace).where(Workspace.user_id == user_id)
                                     .values(data=data, version=Workspace.version + 1, updated_at=datetime.utcnow()))
            out['ws'] = True
        files = ws.get('files', {})
        for fid, f in files.items():
            if isinstance(f.get('data'), (bytes, bytearray)) and fid not in snap.file_ids:
                await db.execute(_upsert(db, UserFile).values(user_id=user_id, id=fid, name=f['name'][:120], size=len(f['data']), data=bytes(f['data']))
                                 .on_conflict_do_nothing(index_elements=['user_id', 'id']))
                out['files'] += 1
        dropped = snap.file_ids - set(files)
        if dropped:
            await db.execute(delete(UserFile).where(UserFile.user_id == user_id, UserFile.id.in_(dropped)))
    return out


async def file_bytes(db, user_id, fid):
    r = (await db.execute(select(UserFile.data).where(UserFile.user_id == user_id, UserFile.id == fid))).scalar_one_or_none()
    return bytes(r) if r is not None else None

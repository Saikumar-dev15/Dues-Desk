"""Database engine and connection pool.

DATABASE_URL            postgres://user:pass@host:5432/dbname   (Render, Neon, Supabase, RDS ... all give this)
                        empty -> a local SQLite file (dues_desk.db), fine for a laptop, NOT for real users
DB_POOL_SIZE            connections kept open per worker process        (default 10)
DB_MAX_OVERFLOW         extra connections allowed during a burst        (default 20)
DB_POOL_TIMEOUT         seconds a request waits for a free connection   (default 10)
DB_SSL                  1 / require -> encrypt the connection (managed databases outside a private network)
                        (or put ?sslmode=require in DATABASE_URL, it is understood)

Size the pool so that  workers x (pool + overflow)  stays under the database's max_connections.
For many workers put PgBouncer (transaction mode) in front, see docker-compose.yml.
"""
import logging
import os
import ssl as _ssl

from sqlalchemy import text    #type: ignore 
from sqlalchemy.engine import make_url     #type: ignore 
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine      #type: ignore 

from . import codec

log = logging.getLogger('dues-desk.db')
_engine = None
_maker = None


def _settings():
    raw = (os.getenv('DATABASE_URL') or '').strip()
    if not raw:
        return make_url('sqlite+aiosqlite:///./dues_desk.db'), False
    url = make_url(raw)
    if url.drivername in ('postgres', 'postgresql'):
        url = url.set(drivername='postgresql+asyncpg')
    want_ssl = (os.getenv('DB_SSL') or '').lower() in ('1', 'true', 'require', 'yes')
    q = dict(url.query)
    if q.pop('sslmode', '') in ('require', 'verify-ca', 'verify-full'):
        want_ssl = True
    q.pop('ssl', None)
    return url.set(query=q), want_ssl


def is_sqlite():
    return get_engine().dialect.name == 'sqlite'


def get_engine():
    global _engine, _maker
    if _engine is None:
        url, want_ssl = _settings()
        kw = dict(json_serializer=codec.dumps, json_deserializer=codec.loads, pool_pre_ping=True)
        if url.get_backend_name() == 'postgresql':
            kw.update(pool_size=int(os.getenv('DB_POOL_SIZE', 10)), max_overflow=int(os.getenv('DB_MAX_OVERFLOW', 20)),
                      pool_timeout=float(os.getenv('DB_POOL_TIMEOUT', 10)), pool_recycle=1800)
            args = {'command_timeout': 30, 'server_settings': {'application_name': 'dues-desk', 'statement_timeout': '30000'}}
            if want_ssl:  # like libpq sslmode=require: encrypted, certificate not verified
                ctx = _ssl.create_default_context()
                ctx.check_hostname, ctx.verify_mode = False, _ssl.CERT_NONE
                args['ssl'] = ctx
            kw['connect_args'] = args
        _engine = create_async_engine(url, **kw)
        _maker = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
        log.info('database: %s (pool %s)', url.render_as_string(hide_password=True), kw.get('pool_size', 'n/a'))
    return _engine


def session() -> AsyncSession:
    get_engine()
    return _maker()


async def init_db():
    """Create missing tables (safe to run on every start). Real schema changes: use Alembic, see README."""
    from .models import Base
    async with get_engine().begin() as c:
        if c.dialect.name == 'postgresql':  # several workers start together: only one may create tables at a time
            await c.execute(text('select pg_advisory_xact_lock(727274)'))
        await c.run_sync(Base.metadata.create_all)


async def ping():
    async with session() as s:
        await s.execute(text('select 1'))
    return True


async def close():
    global _engine, _maker
    if _engine is not None:
        await _engine.dispose()
        _engine = _maker = None

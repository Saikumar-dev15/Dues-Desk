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
import sqlite3
import ssl as _ssl
from pathlib import Path

from sqlalchemy import inspect, text    #type: ignore 
from sqlalchemy.engine import URL, make_url     #type: ignore 
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine      #type: ignore 

from . import codec

log = logging.getLogger('dues-desk.db')
_engine = None
_maker = None
BASE = Path(__file__).resolve().parent.parent   # the Dues_Desk folder, wherever the app is started from


def sqlite_file():
    """The SQLite file this app uses when DATABASE_URL is empty. It sits in the app folder, NOT in the folder you happened to start the app from:
    ('./dues_desk.db' used to mean 'a new empty database in whatever folder python was run from', so an account made on Monday was gone on Tuesday
    when the app was started from VS Code instead of the terminal.)"""
    return BASE / 'dues_desk.db'


# options a PostgreSQL connection string may carry for psql / libpq that asyncpg does not accept (hosts such as Neon add channel_binding=require)
_LIBPQ_ONLY = ('channel_binding', 'sslrootcert', 'sslcert', 'sslkey', 'sslcrl', 'target_session_attrs', 'gssencmode', 'connect_timeout', 'options',
               'application_name', 'keepalives', 'keepalives_idle', 'keepalives_interval', 'keepalives_count')


def parse_url(raw):
    """A DATABASE_URL as the host gives it (postgres://, postgresql://, ?sslmode=require ...) -> (SQLAlchemy URL for asyncpg, wants_ssl)."""
    url = make_url(raw)
    if url.drivername in ('postgres', 'postgresql'):
        url = url.set(drivername='postgresql+asyncpg')
    want_ssl = False
    q = dict(url.query)
    if q.pop('sslmode', '') in ('require', 'verify-ca', 'verify-full'):
        want_ssl = True
    q.pop('ssl', None)
    for k in _LIBPQ_ONLY:
        q.pop(k, None)
    return url.set(query=q), want_ssl


def _settings():
    raw = (os.getenv('DATABASE_URL') or '').strip()
    if not raw:
        return URL.create('sqlite+aiosqlite', database=str(sqlite_file())), False
    url, want_ssl = parse_url(raw)
    return url, want_ssl or (os.getenv('DB_SSL') or '').lower() in ('1', 'true', 'require', 'yes')


def describe():
    """One readable line saying which database this process is using (no password)."""
    url, _ = _settings()
    if url.get_backend_name() == 'sqlite':
        return f'SQLite file {url.database}'
    return f'PostgreSQL {url.host}:{url.port or 5432}/{url.database}'


def _accounts_in(path):
    try:
        c = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
        try:
            return c.execute('select count(*) from users').fetchone()[0]
        finally:
            c.close()
    except Exception:  # noqa: BLE001  (not a Dues Desk database, or locked: just skip it)
        return None


def stray_databases():
    """Other dues_desk.db files that hold accounts but are NOT the one in use: [(path, accounts)]. Only when the app uses its local SQLite file."""
    url, _ = _settings()
    if (os.getenv('DATABASE_URL') or '').strip() or url.get_backend_name() != 'sqlite' or not url.database:
        return []   # only the default local file: someone who points DATABASE_URL somewhere chose that on purpose
    active, seen, out = Path(url.database).resolve(), set(), []
    for d in (Path.cwd(), Path.cwd() / 'Dues_Desk', BASE, BASE.parent):
        f = (d / 'dues_desk.db')
        if f.exists() and f.resolve() != active and f.resolve() not in seen:
            seen.add(f.resolve())
            n = _accounts_in(f)
            if n:
                out.append((f.resolve(), n))
    return out


_EPHEMERAL_HOSTS = {'RENDER': 'Render', 'RAILWAY_ENVIRONMENT': 'Railway', 'FLY_APP_NAME': 'Fly.io', 'DYNO': 'Heroku', 'K_SERVICE': 'Google Cloud Run'}


def temporary_disk_host():
    """Name of the host (Render, Railway ...) when the database is the local SQLite file on a disk that host erases at every deploy and restart, else None."""
    url, _ = _settings()
    if url.get_backend_name() != 'sqlite':
        return None
    return next((name for var, name in _EPHEMERAL_HOSTS.items() if os.getenv(var)), None)


async def startup_report():
    """Said once at every start, so 'my account vanished' is visible in the terminal instead of a mystery."""
    n = None
    try:
        async with session() as db:
            n = await db.scalar(text('select count(*) from users'))
    except Exception:  # noqa: BLE001
        pass
    log.info('database in use: %s  (%s account%s)', describe(), '?' if n is None else n, '' if n == 1 else 's')
    host = temporary_disk_host()
    if host:
        log.error('This server runs on %s but stores accounts in a local SQLite file. %s erases that disk at every deploy and restart (a free service also '
                  'when it goes to sleep), so every account made here WILL disappear. Set DATABASE_URL to a PostgreSQL database: see docs/DEPLOY_RENDER.md.', host, host)
    for f, k in stray_databases():
        log.warning('ANOTHER database file with %s account(s) exists at %s, but this app is using %s. If an account you made earlier is missing, it is in that '
                    'other file: stop the app, copy it over the one in use, and start again.', k, f, describe().replace('SQLite file ', ''))


def is_sqlite():
    return get_engine().dialect.name == 'sqlite'


def build_engine(url, want_ssl):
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
    return create_async_engine(url, **kw), kw


def default_ssl(url):
    """Encrypt the connection to a hosted PostgreSQL (a dotted host name such as dpg-x.oregon-postgres.render.com); not to localhost or docker names like `db`."""
    return url.get_backend_name() == 'postgresql' and '.' in (url.host or '') and url.host not in ('localhost', '127.0.0.1')


def engine_for(raw_url, ssl=None):
    """An engine for any database URL (used by scripts/copy_database.py). ssl=None decides by default_ssl()."""
    url, want = parse_url(raw_url)
    return build_engine(url, (want or default_ssl(url)) if ssl is None else ssl)[0]


def get_engine():
    global _engine, _maker
    if _engine is None:
        url, want_ssl = _settings()
        _engine, kw = build_engine(url, want_ssl)
        _maker = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
        log.info('database: %s (pool %s)', url.render_as_string(hide_password=True), kw.get('pool_size', 'n/a'))
    return _engine


def session() -> AsyncSession:
    get_engine()
    return _maker()


# Columns added after the first release. create_all() makes missing TABLES only, so an existing database gets these by hand here.
_ADD_COLUMNS = [
    ('users', 'username', 'VARCHAR(40)'),
    ('users', 'password_hash', 'VARCHAR(255)'),
    ('users', 'social_id', 'VARCHAR(80)'),
    ('auth_otps', 'purpose', "VARCHAR(12) NOT NULL DEFAULT 'login'"),
    ('users', 'languages', "VARCHAR(40) NOT NULL DEFAULT ''"),
]
_INDEXES = ['CREATE UNIQUE INDEX IF NOT EXISTS ux_users_username ON users (username)',
            'CREATE UNIQUE INDEX IF NOT EXISTS ux_users_social ON users (social_id)']


def _upgrade(conn):
    insp = inspect(conn)
    tables = insp.get_table_names()
    added = []
    for table, col, ddl in _ADD_COLUMNS:
        if table in tables and col not in {c['name'] for c in insp.get_columns(table)}:
            conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}'))
            added.append((table, col))
    if ('users', 'languages') in added:  # accounts that existed before the language picker keep all five languages
        conn.execute(text("UPDATE users SET languages = 'hi,en,te,ta,kn' WHERE languages = ''"))
    if conn.dialect.name == 'postgresql':  # phone may now be empty (Google / Facebook accounts)
        conn.execute(text('ALTER TABLE users ALTER COLUMN phone DROP NOT NULL'))
    for stmt in _INDEXES:
        conn.execute(text(stmt))


async def init_db():
    """Create missing tables and columns (safe to run on every start). Bigger schema changes: use Alembic, see README."""
    from .models import Base
    async with get_engine().begin() as c:
        if c.dialect.name == 'postgresql':  # several workers start together: only one may create tables at a time
            await c.execute(text("SET LOCAL lock_timeout = '15s'"))  # give up (and fail loudly) instead of waiting for ever
            await c.execute(text('select pg_advisory_xact_lock(727274)'))  # the actual lock: lock_timeout alone only limits a wait, it takes no lock
        await c.run_sync(Base.metadata.create_all)
        await c.run_sync(_upgrade)


async def ping():
    async with session() as s:
        await s.execute(text('select 1'))
    return True


async def close():
    global _engine, _maker
    if _engine is not None:
        await _engine.dispose()
        _engine = _maker = None

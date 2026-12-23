#!/usr/bin/env python3
"""Copy the accounts and everything in them from one Dues Desk database to another: typically your laptop's SQLite file -> the PostgreSQL database
your Render (or Neon, Railway ...) server uses. Afterwards the same username / number and password sign in on the deployed site.

    python scripts/copy_database.py --to "postgresql://USER:PASSWORD@HOST/DBNAME"

--to      the database to copy INTO. On Render use the EXTERNAL database URL (Render dashboard -> your database -> Connect -> External).
--from    the database to copy FROM. Default: the local file Dues_Desk/dues_desk.db (or DATABASE_URL when that is set in your .env).
--dry-run show what would be copied, change nothing
--yes     do not ask before copying
--ssl / --no-ssl   force or forbid an encrypted connection (default: on for hosted names such as xxx.render.com, off for localhost)

Safe to run again: rows that are already there are left alone, nothing is ever deleted or overwritten, and temporary data (login sessions, one-time
codes) is not copied. Passwords are not stored in readable form, they are copied as the hashes they already are.
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv(ROOT / '.env')
except ImportError:
    pass

from sqlalchemy import func, select, text  # noqa: E402  #type: ignore
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402  #type: ignore
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402  #type: ignore

from db import engine as E  # noqa: E402
from db.models import Base  # noqa: E402

TEMPORARY = {'auth_sessions', 'auth_otps'}   # people simply sign in again; codes expire in 10 minutes
CHUNK = 200


def label(eng):
    return eng.url.render_as_string(hide_password=True)


async def prepare(eng):
    """Make sure the tables exist (exactly what starting the app does)."""
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
        await c.run_sync(E._upgrade)


async def count(eng, table):
    async with eng.connect() as c:
        return await c.scalar(select(func.count()).select_from(table))


async def main(a):
    src_raw = a.source or os.getenv('DATABASE_URL') or ('sqlite+aiosqlite:///' + E.sqlite_file().as_posix())
    if src_raw.startswith('sqlite') and not E.sqlite_file().exists() and not a.source and not os.getenv('DATABASE_URL'):
        print(f'No local database found at {E.sqlite_file()}. Nothing to copy. (Start the app once and create an account first.)')
        return 1
    src, dst = E.engine_for(src_raw, a.ssl), E.engine_for(a.to, a.ssl)
    if label(src) == label(dst):
        print('The source and the target are the same database. Nothing to do.')
        return 1
    print(f'copy FROM  {label(src)}\n     INTO  {label(dst)}')
    try:
        await prepare(src)
        await prepare(dst)
    except Exception as e:  # noqa: BLE001
        print(f'\nCould not open a database: {type(e).__name__}: {str(e)[:300]}')
        print('Check the URL (user, password, host, database name) and, for Render, that you used the EXTERNAL url.')
        return 1

    plan = []
    for t in Base.metadata.sorted_tables:
        if t.name not in TEMPORARY:
            plan.append((t, await count(src, t), await count(dst, t)))
    users = next(n for t, n, _ in plan if t.name == 'users')
    print(f'\n{users} account(s) in the source.')
    if a.dry_run:
        for t, n, m in plan:
            print(f'  {t.name:<16} {n:>6} in the source, {m:>6} already in the target')
        print('\n(dry run: nothing was changed)')
        return 0
    if not a.yes and input('\nCopy now? Existing rows in the target are never changed or deleted. [y/N] ').strip().lower() not in ('y', 'yes'):
        print('Cancelled.')
        return 1

    ins = pg_insert if dst.dialect.name == 'postgresql' else sqlite_insert
    print()
    for t, n, before in plan:
        if n:
            async with src.connect() as sc:
                rows = [dict(r) for r in (await sc.execute(select(t))).mappings()]
            async with dst.begin() as dc:
                for i in range(0, len(rows), CHUNK):
                    await dc.execute(ins(t).on_conflict_do_nothing(), rows[i:i + CHUNK])
                if dst.dialect.name == 'postgresql' and t.name == 'audit_log':   # its id counts up by itself: continue after the copied numbers
                    await dc.execute(text("select setval(pg_get_serial_sequence('audit_log', 'id'), coalesce((select max(id) from audit_log), 1))"))
        after = await count(dst, t)
        print(f'  {t.name:<16} {n:>6} in the source -> {after - before:>6} added ({after} now in the target)')
    now = await count(dst, next(t for t, _, _ in plan if t.name == 'users'))
    print(f'\nDone. The target now has {now} account(s). Open your deployed site and sign in with the same username / number and password.')
    await src.dispose()
    await dst.dispose()
    return 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Copy a Dues Desk database into another one (laptop SQLite -> Render PostgreSQL).')
    ap.add_argument('--to', required=True, help='target database URL, e.g. postgresql://user:password@host/dbname')
    ap.add_argument('--from', dest='source', help='source database URL (default: your local dues_desk.db)')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--yes', action='store_true')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--ssl', dest='ssl', action='store_true', default=None)
    g.add_argument('--no-ssl', dest='ssl', action='store_false')
    sys.exit(asyncio.run(main(ap.parse_args())))

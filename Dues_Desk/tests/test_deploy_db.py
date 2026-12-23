"""Moving an account to the deployed database, and noticing a deployment that would lose accounts."""
import argparse
import asyncio
import importlib.util
import os
import sqlite3
from pathlib import Path

import pytest  # type: ignore
from sqlalchemy import text  # type: ignore

from db import auth as A
from db import engine as E

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('copy_database', ROOT / 'scripts' / 'copy_database.py')
copy_database = importlib.util.module_from_spec(spec)
spec.loader.exec_module(copy_database)

PG = os.getenv('TEST_PG_URL') or 'postgresql://dues:testpw@127.0.0.1:5432/dues_desk_copytest'


def pg_up():
    try:
        import psycopg2  # type: ignore  # noqa: F401
    except ImportError:
        pass
    import socket
    try:
        socket.create_connection(('127.0.0.1', 5432), timeout=1).close()
        return True
    except OSError:
        return False


# ---- database URLs as hosts hand them out -------------------------------------------------------------------------------------------------

def test_a_render_or_neon_url_is_understood():
    url, ssl = E.parse_url('postgres://user:pw@dpg-abc123.oregon-postgres.render.com/dues?sslmode=require&channel_binding=require&options=endpoint%3Dx')
    assert url.drivername == 'postgresql+asyncpg' and url.host == 'dpg-abc123.oregon-postgres.render.com' and ssl is True
    assert dict(url.query) == {}                                   # channel_binding / options would make asyncpg fail with "unexpected keyword"
    url, ssl = E.parse_url('postgresql://user:pw@dpg-abc123/dues')   # Render's internal url: no ssl
    assert ssl is False and url.drivername == 'postgresql+asyncpg'


def test_hosted_names_get_ssl_and_local_names_do_not():
    for raw, want in [('postgresql://u:p@dpg-x.oregon-postgres.render.com/x', True), ('postgresql://u:p@ep-1.neon.tech/x', True), ('postgresql://u:p@localhost/x', False),
                      ('postgresql://u:p@127.0.0.1/x', False), ('postgresql://u:p@db/x', False), ('sqlite+aiosqlite:///x.db', False)]:
        assert E.default_ssl(E.parse_url(raw)[0]) is want, raw


def test_a_host_that_erases_its_disk_is_detected_only_when_the_database_is_the_local_file(monkeypatch):
    for v in ('RENDER', 'RAILWAY_ENVIRONMENT', 'FLY_APP_NAME', 'DYNO', 'K_SERVICE'):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.delenv('DATABASE_URL', raising=False)
    assert E.temporary_disk_host() is None                          # a laptop
    monkeypatch.setenv('RENDER', 'true')
    assert E.temporary_disk_host() == 'Render'                      # Render + SQLite file: accounts will vanish
    monkeypatch.setenv('DATABASE_URL', 'postgresql://u:p@dpg-x/dues')
    assert E.temporary_disk_host() is None                          # Render + PostgreSQL: fine


def test_healthz_says_so_when_storage_is_temporary(client, monkeypatch):
    assert 'storage' not in client.get('/healthz').json()
    monkeypatch.setattr(E, 'temporary_disk_host', lambda: 'Render')
    j = client.get('/healthz').json()
    assert j['ok'] is True and j['storage'] == 'temporary'


# ---- copying an account to the deployed database -------------------------------------------------------------------------------------------

_n = [0]


@pytest.fixture()
def laptop_account(client):
    _n[0] += 1
    k = (os.getpid() * 7 + _n[0] * 131) % 100000
    phone, ip = f'7{k:05d}{k % 9999:04d}', {'x-forwarded-for': f'10.77.{k % 250}.1'}
    code = client.post('/api/auth/otp/request', json={'phone': phone, 'purpose': 'signup'}, headers=ip).json()['devCode']
    r = client.post('/api/auth/signup', json={'name': 'Sai Kumar', 'shopName': 'Sai Textiles', 'phone': phone, 'code': code, 'username': f'laptop{k}',
                                              'password': 'MyPass@123', 'agree': True, 'languages': ['en', 'hi']}, headers=ip)
    assert r.status_code == 200, r.text
    return f'laptop{k}', '+91' + phone


def run_copy(src, dst, **kw):
    args = argparse.Namespace(to=dst, source=src, dry_run=False, yes=True, ssl=False, **kw)
    return asyncio.run(copy_database.main(args))


async def users_in(url):
    eng = E.engine_for(url, ssl=False)
    try:
        async with eng.connect() as c:
            return [dict(r) for r in (await c.execute(text('select username, phone, password_hash, language from users'))).mappings()]
    finally:
        await eng.dispose()


def test_the_laptop_account_is_copied_and_its_password_still_works_there(laptop_account, tmp_path, capsys):
    username, phone = laptop_account
    src = os.environ['DATABASE_URL']
    dst = 'sqlite+aiosqlite:///' + (tmp_path / 'render.db').as_posix()
    assert run_copy(src, dst) == 0
    rows = [r for r in asyncio.run(users_in(dst)) if r['username'] == username]
    assert len(rows) == 1 and rows[0]['phone'] == phone
    assert A.check_password('MyPass@123', rows[0]['password_hash'])          # the hash travels as it is: no APP_SECRET needed on the new server
    out = capsys.readouterr().out
    assert 'auth_sessions' not in out and 'auth_otps' not in out             # temporary data is not copied
    first = asyncio.run(users_in(dst))
    assert run_copy(src, dst) == 0                                           # again: nothing is duplicated or changed
    assert asyncio.run(users_in(dst)) == first


def test_dry_run_and_same_database_change_nothing(laptop_account, tmp_path):
    src = os.environ['DATABASE_URL']
    dst = 'sqlite+aiosqlite:///' + (tmp_path / 'never.db').as_posix()
    args = argparse.Namespace(to=dst, source=src, dry_run=True, yes=True, ssl=False)
    assert asyncio.run(copy_database.main(args)) == 0
    assert asyncio.run(users_in(dst)) == []                                  # tables were created, no account was copied
    assert run_copy(src, src) == 1                                           # refuses to copy a database onto itself


@pytest.mark.skipif(not pg_up(), reason='no PostgreSQL on 127.0.0.1:5432')
def test_copy_into_postgresql_and_the_audit_log_counter_continues(laptop_account):
    import subprocess
    admin = PG.rsplit('/', 1)[0] + '/postgres'
    name = PG.rsplit('/', 1)[1]

    async def reset():
        eng = E.engine_for(admin, ssl=False)
        async with eng.connect() as c:
            c = await c.execution_options(isolation_level='AUTOCOMMIT')
            await c.execute(text(f'drop database if exists {name}'))
            await c.execute(text(f'create database {name}'))
        await eng.dispose()
    try:
        asyncio.run(reset())
    except Exception as e:  # noqa: BLE001
        pytest.skip(f'cannot create the scratch database: {e}')
    username, phone = laptop_account
    assert run_copy(os.environ['DATABASE_URL'], PG) == 0
    assert [r['phone'] for r in asyncio.run(users_in(PG)) if r['username'] == username] == [phone]

    async def new_audit_row():                                                 # would fail with a duplicate key if the counter had not been moved
        eng = E.engine_for(PG, ssl=False)
        async with eng.begin() as c:
            n = await c.scalar(text('select count(*) from audit_log'))
            mx = await c.scalar(text('select coalesce(max(id), 0) from audit_log'))
            nxt = await c.scalar(text("select nextval(pg_get_serial_sequence('audit_log', 'id'))"))
        await eng.dispose()
        return n, mx, nxt
    n, mx, nxt = asyncio.run(new_audit_row())
    assert nxt > mx

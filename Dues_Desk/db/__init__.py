"""Dues Desk database layer (PostgreSQL in production, SQLite for quick local runs).

engine.py   connection pool + sessions          models.py   tables
codec.py    JSON that understands dates/bytes   store.py    load / save one user's data
auth.py     phone + OTP login, cookies, /api/auth/*   middleware.py  plugs the database into the existing app
manage.py   python -m db.manage init | schema | check
"""

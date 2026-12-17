import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# PostgreSQL if TEST_DATABASE_URL is set, otherwise a throw-away SQLite file
os.environ['DATABASE_URL'] = os.getenv('TEST_DATABASE_URL') or f"sqlite+aiosqlite:///{tempfile.mkdtemp()}/test.db"
os.environ['DEV_OTP_ECHO'] = '1'
os.environ['APP_ENV'] = 'development'
os.environ['AUTH_MODE'] = 'optional'
os.environ['TRUST_PROXY'] = '1'   # lets each test login come from its own IP, so the 20-codes-per-hour-per-IP limit does not hit the suite
# The tests must never talk to the real services, even when a real .env sits next to app.py (load_dotenv does not overwrite what is already set here)
for _k in ('SARVAM_API_KEY', 'WHATSAPP_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID', 'WHATSAPP_WABA_ID', 'WHATSAPP_APP_SECRET'):
    os.environ[_k] = ''
os.environ['WHATSAPP_DEMO'] = '1'

import pytest  # noqa: E402     #type: ignore 
from fastapi.testclient import TestClient  # noqa: E402    #type: ignore 


@pytest.fixture(scope='session')
def app_module():
    import app
    return app


@pytest.fixture()
def client(app_module):
    with TestClient(app_module.app) as c:
        yield c


_n = [0]


def login(client, language='hi'):
    """Make a fresh random account (sign-up with a mobile code, as the real page does) and return its user dict."""
    _n[0] += 1
    phone = f'9{(os.getpid() * 1000 + _n[0]) % 10**9:09d}'
    ip = {'x-forwarded-for': f'10.{(os.getpid() + _n[0]) % 250}.{_n[0] // 250 % 250}.{_n[0] % 250}'}
    code = client.post('/api/auth/otp/request', json={'phone': phone, 'purpose': 'signup'}, headers=ip).json()['devCode']
    return client.post('/api/auth/signup', json={'name': 'Test Owner', 'shopName': 'Test Stores', 'phone': phone, 'code': code,
                                                 'username': f'tester{_n[0]}x', 'password': 'secret123', 'agree': True,
                                                 'language': language}, headers=ip).json()['user']

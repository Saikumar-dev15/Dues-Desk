"""One-time WhatsApp setup for Dues Desk. Run from the Dues_Desk folder (after filling .env):

    python scripts/whatsapp_setup.py status      # who you are on WhatsApp, and the approval state of every template
    python scripts/whatsapp_setup.py profile     # logo, About, description, website, e-mail, category (what the buyer sees)
    python scripts/whatsapp_setup.py templates   # submit the 15 reminder templates (3 tones x English/Hindi/Telugu/Tamil/Kannada) to Meta for approval
    python scripts/whatsapp_setup.py subscribe   # make Meta send buyer replies and delivery ticks to your webhook
    python scripts/whatsapp_setup.py all         # profile + templates + subscribe

What it cannot do: the DISPLAY NAME ("Dues Desk") is chosen when the phone number is registered in Meta WhatsApp Manager and
Meta reviews it (usually 1-3 working days). See docs/WHATSAPP_SETUP.md.
"""
import json
import mimetypes
import os
import sys
from pathlib import Path

import httpx          #type: ignore 
from dotenv import load_dotenv     #type: ignore 

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / '.env')
import whatsapp as W  # noqa: E402  (the template texts live there, so the app and this script can never disagree)

LOGO = ROOT / 'frontend' / 'dashboard' / 'assets' / 'dues-desk-logo.png'
env = lambda k, d='': (os.getenv(k) or d).strip()  # noqa: E731
BASE = f"https://graph.facebook.com/{env('WHATSAPP_API_VERSION', 'v25.0')}"
TOKEN = env('WHATSAPP_TOKEN')


def need(*names):
    missing = [n for n in names if not env(n)]
    if missing:
        sys.exit('Missing in .env: ' + ', '.join(missing))


def call(method, path, **kw):
    r = httpx.request(method, f'{BASE}/{path}', headers={'Authorization': f'Bearer {TOKEN}'}, timeout=60, **kw)
    try:
        j = r.json()
    except ValueError:
        j = {'raw': r.text[:300]}
    if r.status_code >= 400:
        e = j.get('error', {})
        raise RuntimeError(f"{e.get('message') or j} (code {e.get('code')}, subcode {e.get('error_subcode')})")
    return j


def status():
    need('WHATSAPP_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID', 'WHATSAPP_WABA_ID')
    p = call('GET', env('WHATSAPP_PHONE_NUMBER_ID') + '?fields=display_phone_number,verified_name,name_status,quality_rating,messaging_limit_tier,code_verification_status')
    print('Phone number :', p.get('display_phone_number'))
    print('Display name :', p.get('verified_name'), '| review status:', p.get('name_status'))
    print('Quality      :', p.get('quality_rating'), '| messaging tier:', p.get('messaging_limit_tier'))
    ts = call('GET', env('WHATSAPP_WABA_ID') + '/message_templates?fields=name,language,status,category&limit=100')
    mine = {t['name'] + '/' + t['language']: t for t in ts.get('data', [])}
    print('\nTemplates (a reminder can only be sent when its status is APPROVED):')
    for d in W.template_defs():
        t = mine.get(d['name'] + '/' + d['language'])
        print(f"  {d['name']:<26} {d['language']}  {t['status'] if t else 'NOT SUBMITTED'}")


def profile():
    need('WHATSAPP_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID', 'WHATSAPP_APP_ID')
    data = LOGO.read_bytes()
    mime = mimetypes.guess_type(LOGO.name)[0] or 'image/png'
    # 1) resumable upload of the logo -> a "handle"
    up = call('POST', f"{env('WHATSAPP_APP_ID')}/uploads", params={'file_length': len(data), 'file_type': mime, 'file_name': LOGO.name})
    r = httpx.post(f"{BASE}/{up['id']}", headers={'Authorization': 'OAuth ' + TOKEN, 'file_offset': '0'}, content=data, timeout=60)
    handle = r.json().get('h')
    if r.status_code >= 400 or not handle:
        raise RuntimeError('logo upload failed: ' + r.text[:300])
    # 2) the business profile the buyer sees when they tap the name
    body = {'messaging_product': 'whatsapp', 'profile_picture_handle': handle,
            'about': env('WHATSAPP_PROFILE_ABOUT', 'Payment reminders and invoices, sent for your supplier via Dues Desk')[:139],
            'description': env('WHATSAPP_PROFILE_DESCRIPTION', 'Dues Desk helps small suppliers send clear, polite payment reminders and invoices. '
                               'Messages you get from this number are sent on behalf of a supplier you do business with.')[:512],
            'vertical': env('WHATSAPP_PROFILE_VERTICAL', 'PROF_SERVICES')}
    if env('WHATSAPP_PROFILE_EMAIL'):
        body['email'] = env('WHATSAPP_PROFILE_EMAIL')
    if env('WHATSAPP_PROFILE_WEBSITE'):
        body['websites'] = [env('WHATSAPP_PROFILE_WEBSITE')]
    call('POST', env('WHATSAPP_PHONE_NUMBER_ID') + '/whatsapp_business_profile', json=body)
    print('Profile updated: logo, About, description and category are set.')


def templates():
    need('WHATSAPP_TOKEN', 'WHATSAPP_WABA_ID')
    for d in W.template_defs():
        try:
            call('POST', env('WHATSAPP_WABA_ID') + '/message_templates', json=d)
            print(f"  submitted  {d['name']} ({d['language']})")
        except RuntimeError as e:
            msg = str(e)
            print(f"  {'exists   ' if 'already exists' in msg or '2388023' in msg else 'FAILED   '}  {d['name']} ({d['language']}): {msg[:160]}")
    print('\nMeta reviews templates, usually within minutes to a day. Check with:  python scripts/whatsapp_setup.py status')


def subscribe():
    need('WHATSAPP_TOKEN', 'WHATSAPP_WABA_ID')
    call('POST', env('WHATSAPP_WABA_ID') + '/subscribed_apps')
    print('This app is now subscribed to your WhatsApp Business Account.')
    print('Still to do in the Meta app dashboard (WhatsApp > Configuration): set the Callback URL to https://YOUR-DOMAIN/webhook/whatsapp,')
    print('the Verify token to the value of WHATSAPP_VERIFY_TOKEN, press "Verify and save", then subscribe to the "messages" field.')


if __name__ == '__main__':
    cmds = {'status': [status], 'profile': [profile], 'templates': [templates], 'subscribe': [subscribe], 'all': [profile, templates, subscribe]}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    try:
        for fn in cmds[sys.argv[1]]:
            fn()
    except RuntimeError as e:
        sys.exit(f'WhatsApp said no: {e}')

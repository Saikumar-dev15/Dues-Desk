"""Pretend a buyer wrote to you on WhatsApp, to try the Messages page without a real phone (works with WHATSAPP_DEMO=1).

    python scripts/simulate_reply.py "98765 43210" "Sir, I will send the payment on Friday"
    python scripts/simulate_reply.py "98765 43210" --button ALREADY_PAID      # tap on a reminder's quick-reply button
    python scripts/simulate_reply.py "98765 43210" "hello" --url http://localhost:3000

The number must be saved on a contact (Contacts page) of the browser session that is open. It posts to your own server's
/webhook/whatsapp, exactly like Meta would. Against a live setup the call is refused unless it is signed, which is the point.
"""
import argparse
import re
import sys
import time

import httpx   #type: ignore 

ap = argparse.ArgumentParser()
ap.add_argument('phone')
ap.add_argument('text', nargs='?', default='')
ap.add_argument('--button', choices=['PAY_TODAY', 'NEED_TIME', 'ALREADY_PAID'])
ap.add_argument('--url', default='http://localhost:5000')
a = ap.parse_args()
d = re.sub(r'\D', '', a.phone)
d = d if len(d) > 10 else '91' + d
titles = {'PAY_TODAY': "I'll pay today", 'NEED_TIME': 'Need more time', 'ALREADY_PAID': 'Already paid'}
msg = {'from': d, 'id': f'wamid.sim{time.time_ns()}', 'timestamp': str(int(time.time()))}
if a.button:
    msg.update(type='button', button={'text': titles[a.button], 'payload': a.button})
elif a.text:
    msg.update(type='text', text={'body': a.text})
else:
    sys.exit('Give a text or --button.')
body = {'object': 'whatsapp_business_account', 'entry': [{'changes': [{'field': 'messages', 'value': {
    'messaging_product': 'whatsapp', 'metadata': {}, 'contacts': [{'wa_id': d, 'profile': {'name': 'Buyer'}}], 'messages': [msg]}}]}]}
r = httpx.post(a.url.rstrip('/') + '/webhook/whatsapp', json=body, timeout=10)
print(r.status_code, r.text)

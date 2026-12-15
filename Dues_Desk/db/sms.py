"""Sends the login code. Pick a provider with OTP_PROVIDER = console | twilio | msg91.

console  prints the code in the server log. Development only (see auth.py: it is refused when APP_ENV=production
         unless DEV_OTP_ECHO=1 is also set for a demo).
twilio   TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM (or TWILIO_MESSAGING_SERVICE_SID)
msg91    MSG91_AUTH_KEY, MSG91_TEMPLATE_ID. Indian SMS needs a DLT-approved template; MSG91 handles that registration.
         (written from MSG91's public API description and not run against a live account: test it before launch)
"""
import logging
import os

import httpx

log = logging.getLogger('dues-desk.sms')
TEXT = 'Dues Desk: your login code is {code}. It is valid for 10 minutes. Do not share it with anyone.'


class SmsError(Exception):
    pass


def provider():
    return (os.getenv('OTP_PROVIDER') or 'console').strip().lower()


def can_deliver():
    return provider() in ('twilio', 'msg91')


async def send_otp(phone, code):
    p = provider()
    if p == 'console':
        log.warning('OTP for %s is %s  (OTP_PROVIDER=console: development only)', phone, code)
        return
    async with httpx.AsyncClient(timeout=10) as c:
        if p == 'twilio':
            sid, tok = os.getenv('TWILIO_ACCOUNT_SID', ''), os.getenv('TWILIO_AUTH_TOKEN', '')
            data = {'To': phone, 'Body': TEXT.format(code=code)}
            if os.getenv('TWILIO_MESSAGING_SERVICE_SID'):
                data['MessagingServiceSid'] = os.environ['TWILIO_MESSAGING_SERVICE_SID']
            else:
                data['From'] = os.getenv('TWILIO_FROM', '')
            r = await c.post(f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json', data=data, auth=(sid, tok))
        elif p == 'msg91':
            r = await c.post('https://control.msg91.com/api/v5/otp', params={
                'template_id': os.getenv('MSG91_TEMPLATE_ID', ''), 'mobile': phone.lstrip('+'), 'authkey': os.getenv('MSG91_AUTH_KEY', ''), 'otp': code})
        else:
            raise SmsError(f'unknown OTP_PROVIDER {p!r}')
    if r.status_code >= 300:
        log.error('SMS provider %s answered %s: %s', p, r.status_code, r.text[:200])
        raise SmsError('sms_failed')

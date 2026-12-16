"""Sage's reminder steps.

* The buyer's simulated voice reply is gone: nothing the buyer says is kept, only the date the owner entered.
* That date is on the Calendar.
* After a new due: "Do you want to send a reminder?" -> if the buyer has no saved number, the owner types it,
  it is checked and saved to the same contact the Contacts page uses -> "Send the reminder now?" ->
  gentle / firm / final is chosen last -> "Send it like this?" -> only then the reminder goes out.
"""
from datetime import date, timedelta


def turn(client, sid, text, lang='en'):
    return client.post('/api/turn', json={'sid': sid, 'lang': lang, 'text': text}).json()


def add_due(client, sid, buyer='Meena Stores', amount='7000', reason='packaging', when='Tomorrow'):
    client.post('/api/start', json={'sid': sid, 'lang': 'en'})
    turn(client, sid, f'{buyer} owes me {amount} for {reason}')
    turn(client, sid, when)
    return turn(client, sid, 'yes')          # saved: the reminder question comes next


def test_the_buyer_simulation_and_its_audio_are_gone(client, app_module):
    assert client.post('/api/reply', json={'sid': 'x', 'lang': 'en'}).status_code == 404
    assert not hasattr(app_module.sarvam, 'keep')          # nothing is ever written to disk for a buyer's words


def test_only_the_entered_date_is_kept_and_it_is_on_the_calendar(client):
    sid = 'rm-cal'
    assert add_due(client, sid, buyer='Asha Traders', amount='5000')['step'] == 'ask_rem'
    cal = client.get('/api/calendar', params={'sid': sid}).json()['items']
    mine = [i for i in cal if i['title'] == 'Asha Traders']
    assert len(mine) == 1 and mine[0]['source'] == 'due'
    assert mine[0]['date'] == (date.today() + timedelta(days=1)).isoformat()
    assert not any(i['source'] == 'promise' for i in cal)


def test_no_reminder_unless_the_owner_says_yes(client):
    sid = 'rm-no'
    add_due(client, sid)
    assert turn(client, sid, 'no')['step'] == 'done'


def test_phone_is_typed_checked_then_saved_to_contacts(client):
    sid = 'rm-phone'
    add_due(client, sid, buyer='Meena Stores')
    assert turn(client, sid, 'yes')['step'] == 'ask_phone'
    bad = turn(client, sid, 'hello')
    assert bad['step'] == 'ask_phone' and 'not valid' in bad['say'][0]
    assert turn(client, sid, '12345')['step'] == 'ask_phone'           # too short
    assert turn(client, sid, '1234567890')['step'] == 'ask_phone'      # not an Indian mobile number
    assert turn(client, sid, '98765 43210')['step'] == 'ask_send_now'
    contacts = client.get('/api/contacts', params={'sid': sid}).json()['contacts']
    meena = next(c for c in contacts if c['name'] == 'Meena Stores')
    assert meena['phone'] == '+91 98765 43210'


def test_a_saved_number_is_used_and_the_phone_question_is_skipped(client):
    sid = 'rm-saved'
    add_due(client, sid, buyer='Meena Stores')
    turn(client, sid, 'yes')
    turn(client, sid, '98765 43210')
    turn(client, sid, 'yes')
    turn(client, sid, 'gentle')
    turn(client, sid, 'no')
    add_due(client, sid, buyer='Meena Stores', amount='2000')
    assert turn(client, sid, 'yes')['step'] == 'ask_tone'


def test_the_tone_is_chosen_last_and_the_send_uses_it(client):
    sid = 'rm-send'
    add_due(client, sid, buyer='Meena Stores')
    turn(client, sid, 'yes')
    turn(client, sid, '98765 43210')
    turn(client, sid, 'yes')
    v = turn(client, sid, 'final')
    assert v['step'] == 'ask_send' and v['reminder']['tone'] == 'final'
    v = turn(client, sid, 'yes')
    assert v['step'] == 'done' and v['send']['tone'] == 'final' and v['send']['id']
    r = client.post('/api/invoices/remind', json={'sid': sid, 'id': v['send']['id'], 'lang': 'en', 'tone': v['send']['tone']})
    assert r.status_code == 200 and r.json()['via'] in ('demo', 'whatsapp', 'chat')

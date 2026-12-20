# Dues Desk: real-user database + Telugu / Tamil / Kannada

## 1. What changed in one picture

```
Browser ──► FastAPI (app.py) ──► db/middleware.py ──► PostgreSQL
                                   before each /api call: load this user's data
                                   after  each /api call: save only what changed
```

The pages and the voice assistant are unchanged: they still work on a plain Python dict per user. `db/` fills that dict
from the database before the request and writes back the differences afterwards. Nothing important lives in server memory
any more (even the voice conversation's "which question am I on" is stored), so you can restart the server or run several
workers / servers and nobody loses anything.

| Data | Table | Notes |
|---|---|---|
| Users (phone, name, shop, language) | `users` | phone is the login; UUID ids |
| Login sessions | `auth_sessions` | only a hash of the token is stored |
| One-time codes + code rate limits | **Redis** (`db/otp_store.py`); `auth_otps` only when `REDIS_URL` is empty | only a keyed hash of the code is stored; codes expire by themselves, see docs/REDIS_OTP.md |
| Open dues **and** paid invoices | `dues` | one row each; indexed by user, status, date, buyer |
| Calendar, chats, contacts, goals, settings, points | `workspaces` | one JSONB document per user, `version` column for conflict detection |
| Chat attachments | `files` | bytes stay out of the JSON; loaded only on download |
| Voice conversation state | `conversations` | lets any worker continue any conversation |
| Audit trail | `audit_log` | logins / sign-ups |
| WhatsApp: which phone belongs to whose chat | `wa_contacts` | how the webhook finds the owner of a buyer's reply |
| WhatsApp: sent messages | `wa_messages` | gives delivery ticks their chat; the hourly/daily sending limits count these |
| WhatsApp: inbox | `wa_events` | the webhook files buyer replies and ticks here; the owner's next request applies them |

`db/schema.sql` is the exact PostgreSQL schema (generated from `db/models.py` with `python -m db.manage schema`).

## 2. Run it

**Laptop (SQLite, no setup):** `pip install -r requirements.txt && python app.py`  
Visitors who are not logged in still get the old demo. Logged-in users are saved in `dues_desk.db`.
With no SMS provider the OTP is printed in the server log; set `DEV_OTP_ECHO=1` to also show it on the login page.

**Docker + PostgreSQL (recommended for real users):**
```
cp .env.example .env      # fill SARVAM_API_KEY, APP_SECRET, OTP provider ...
docker compose up --build
```
Starts PostgreSQL 16, the app (2 workers, login required) and a nightly `pg_dump` backup into `./backups`.

**Render / Railway / Fly:** create a managed PostgreSQL, copy its URL into `DATABASE_URL`, set `APP_ENV=production`,
`APP_SECRET`, `AUTH_MODE=required`, `TRUST_PROXY=1`, an OTP provider, and use `/healthz` as the health check.

Useful commands: `python -m db.manage init | check | schema | cleanup` (run `cleanup` daily).

## 3. Settings (all in `.env.example`)

`DATABASE_URL`, `DB_POOL_SIZE` (10), `DB_MAX_OVERFLOW` (20), `DB_SSL`, `APP_ENV`, `APP_SECRET`, `AUTH_MODE` (`optional` | `required`),
`OTP_PROVIDER` (`console` | `twilio` | `msg91`), `TRUST_PROXY`, `WEB_CONCURRENCY`.

Pool maths: `workers × (DB_POOL_SIZE + DB_MAX_OVERFLOW)` must stay under PostgreSQL's `max_connections`. Past ~10 workers put PgBouncer
(transaction mode) in front.

## 4. What was tested here (and what was not)

Tested against a real PostgreSQL 16 and SQLite: login, data surviving a restart, user isolation, paid invoices, attachments,
calendar, goals, voice conversation continuing across "workers", 4 workers starting at once, 60 users writing/reading
at the same time (no lost writes; about 100 requests/second on one worker, one small machine), all 14 pages in all 5 languages
in a simulated browser with no script errors. `python -m pytest tests` runs 19 tests (`TEST_DATABASE_URL=postgresql://... pytest tests` for PostgreSQL).

**Not tested:** real SMS delivery (Twilio / MSG91 code is written to their public API but needs your account), Sarvam's `/translate`
endpoint and Sarvam speech in Telugu/Tamil/Kannada (needs your API key), real phones and real browsers (fonts, voice).

## 5. Languages

Five languages now: `hi`, `en`, `te`, `ta`, `kn`. The language buttons show `हिन्दी · English · తె · த · ಕ`.

* **Dashboard text:** all 669 UI strings are translated (`tools/translations/*.txt`, one line per string: `key|Telugu|Tamil|Kannada`).
  Edit those files, then `python tools/build_language_packs.py` regenerates `js/i18n-te.js / -ta.js / -kn.js` and refuses to
  write anything if a key is missing or a `{placeholder}` was lost.
* **Loading:** the three packs are separate files; the server adds the right one to a page (cookie `dd_lang`), so Hindi/English
  users download nothing extra. Fonts (Noto Sans Telugu/Tamil/Kannada) load only when chosen.
* **Missing words:** any key without a translation shows English (`I18N.missing('te')` in the browser console lists them).
* **Voice assistant** (`lang_south.py`): speaks, writes reminders and formats dates in the language. It *understands* through English:
  microphone speech goes through Sarvam in `translate` mode, buttons/chips map back to English commands, native digits (౪౦౦౦౦ / ௪௦௦௦௦ / ೪೦೦೦೦) work,
  and typed sentences in native script are translated by Sarvam first (needs the key).
* **Not translated yet:** the Help Center articles (`help-data.js`) show English for te/ta/kn, and the server's text in error responses is English.
* **Saved per user:** the chosen language is stored on the account and follows the user to another phone.

**Please have a native speaker read the translations before launch.** I wrote them carefully, with everyday business words
(బకాయి / நிலுவை / ಬಾಕಿ for "due"), but wording for money and reminders matters to real shopkeepers.

## 6. Adding another language later

1. Add a line to `LANGS` in `js/i18n.js`, add the code to `LANGS` in `db/models.py`, `LANG` in `sarvam.py`.
2. Add a column to the translation `.txt` files, a block to `lang_south.py`, and a pack name to the builder.

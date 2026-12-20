# Dues Desk (Python / FastAPI + Sarvam AI voice)

Voice-first receivables recovery for micro and small suppliers in India.
Python (`app.py`) runs all the logic: parsing Hindi/English speech, the conversation state machine, the reminder steps and reminder text.
**Sarvam AI** (`sarvam.py`) provides the voice: speech-to-text (Saaras) and text-to-speech (Bulbul). The browser only records, plays and draws.

**Core flow:** speak a due -> read back -> confirm yes/no -> save -> "Do you want to send a reminder?" yes/no -> if the buyer has no saved number, type it and it is checked and saved -> "Send the reminder now?" yes/no -> pick tone (gentle, firm or final) -> reminder preview -> confirm -> sent. Nothing the buyer says is stored: only the date you entered.

## Run
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env   then paste your SARVAM_API_KEY inside
python app.py               # or: uvicorn app:app --port 5000 --reload
```
Open http://localhost:5000 and allow the microphone (works on `localhost` or HTTPS only).
Without a key the app still works using the browser's own voice (Chrome only) and the header badge says "Browser voice".
With a key the badge says "Sarvam voice".

## Docker
```bash
docker compose up --build     # reads SARVAM_API_KEY from .env at run time; the key is not baked into the image
```
Open http://localhost:3000.

## Files
- `app.py` parsing, state machine, API: `/api/start`, `/api/turn`, `/api/voice` (audio in), `/api/tts` (audio out), `/api/config`
- `sarvam.py` Sarvam client: retries, keep-alive connection, memory + disk cache, background warm-up
- `frontend/` everything the browser loads (HTML, CSS, JS). See `frontend/README.md` for the 3D scene, Genie Scroll and Clip Path Reveal
- `.env.example` copy to `.env` and add your key. Never commit `.env`.

## Calendar, Messages and Invoices (v3)
Open them from the left rail or the top tabs of the dashboard: `/calendar`, `/messages`, `/invoices`.
- **Calendar** every unpaid due appears on the date you entered for it. Nothing the buyer says is stored, so no second date is added. Add your own bills and reminders; the bell in the header shows what is due today or overdue and reminds you on the day (browser notification if you allow it, only while Dues Desk is open in a tab).
- **Messages** one chat per buyer plus a "Dues Desk" notifications chat. Text, emoji and files up to 1.5 MB. Chats are stored inside Dues Desk; they reach the buyer's phone through WhatsApp once it is connected (see WhatsApp below).
- **Invoices** one invoice per due. *Mark as paid* moves it out of the dashboard totals and stamps it PAID (Undo is offered); *Remind* posts a reminder in that buyer's chat; *Download* opens a clean receipt in the print dialog, choose "Save as PDF". Invoice totals are tax-inclusive (`TAX_RATE` in `dashboard_extras.py`).
- Code: `dashboard_extras.py` (API) and `frontend/dashboard/` (`calendar|messages|invoices.html`, `js/`, `css/features.css`). Like the dues, all of it lives in memory and resets when the server restarts.

## WhatsApp (v4)
Reminders and chat messages now reach the buyer's real **WhatsApp**, from a business profile called **Dues Desk** (name + logo), and the buyer's replies and delivery ticks (✓ sent, ✓✓ delivered, blue ✓✓ read) come back into the same chat in **Messages**.
- The buyer's number is the **WhatsApp number** on the Contact. Your own number and shop name (Account page) are written inside the message.
- First message = an approved template with three quick-reply buttons; free text works for 24 hours after the buyer replies (WhatsApp's rule).
- Try it without Meta: `WHATSAPP_DEMO=1` in `.env`, then `python scripts/simulate_reply.py "98765 43210" "I will pay Friday"`.
- Go live: open **http://localhost:5000/whatsapp** (Connect WhatsApp page: paste your Meta keys, test them, submit the templates, set up the webhook). Full guide: **`docs/WHATSAPP_SETUP.md`**.
- Code: `whatsapp.py` (Cloud API client, templates, webhook), `dashboard_extras.py` (routes), `frontend/dashboard/js/messages.js`, `css/whatsapp.css`, `js/i18n-whatsapp.js`. Tests: `python -m pytest tests -q`.

## Why it is faster than before
| Before | Now |
|---|---|
| Waited 1.6 s of silence (0.8 s for short answers) before accepting speech, plus 0.25 s pause and a new mic start every turn | Mic stays open all session; stops 0.6 s (yes/no) or 0.8 s after you finish; trailing silence trimmed before upload |
| Hindi/English speech recognition ran in Chrome only, through Google | Sarvam Saaras (Indian accents, Hindi/English mixing), one request per turn: audio in, reply out |
| Every sentence was spoken only after the previous one finished, with a device voice that is often missing for Hindi | All sentences are fetched in parallel, the first plays as soon as it is ready; static prompts are pre-generated and cached on disk, so most replies cost 0 ms and 0 credits |
| Server searched the whole project folder (including `.venv`) for `index.html` on every page load | Fixed path |
| Tapping Yes/No while the app was still talking was ignored | Tapping cuts the speech and moves on at once |
| Google Font blocked first paint | Font loads without blocking |

Open the browser console (F12) to see the timing of each spoken turn, or hover the "Sarvam voice" badge.

## Dates, spelling and "add new due" (v2)
- **Any date works:** 20 November, 20th of Dec, December 20 2026, 20/12, 20-12-2026, 20 दिसंबर, बीस दिसंबर, Friday, tomorrow, परसों, in 7 days, 3 दिन बाद, next week, end of month, "the 20th". Dates in the past are accepted too.
- **Spelling and mis-hearing are corrected:** "Decmber", "fryday", "gentel", "yess", "suresh textile" -> Suresh Textiles. A date can never be mistaken for an amount.
- **Add new due is faster:** the app now answers with one short prompt (the example sentence is shown on screen, not read out), listens the moment it stops talking, and waits longer (1.2 s) for a full sentence.
- **Nothing is lost:** if a step fails, the message says what is missing ("I did not catch the date. Say it like 20 December...") and your draft is kept; tap the mic to continue from that question. One-tap date chips and a "Start over" chip appear on screen.

## Settings (all optional, in `.env`)
See `.env.example`. You can change the voice (`SARVAM_TTS_SPEAKER`), speed (`SARVAM_TTS_PACE`) and models.

## Notes
- Sarvam speech-to-text accepts clips up to 30 s; the app records at most 14 s per answer.
- `/api/tts` only speaks sentences this server produced itself, so strangers cannot use your credits to synthesise arbitrary text. There is still no login: add authentication before putting this on the public internet.
- Sessions and dues are kept in memory (no database), as before: restarting the server resets them.

## Real users, database and more languages

Logged-in shopkeepers are stored in PostgreSQL (with phone + OTP login), WhatsApp replies reach them even after a restart, and the
app speaks English, Hindi, Telugu, Tamil and Kannada. How it works, how to run it, what was tested: **[DATABASE_AND_LANGUAGES.md](DATABASE_AND_LANGUAGES.md)**,
WhatsApp specifics: [docs/WHATSAPP_SETUP.md](docs/WHATSAPP_SETUP.md).



# Dues Desk: one-time codes in Redis (PostgreSQL stays the main database)

Built and tested on top of your commit `4d98470` ("Set local lock timeout for table creation").

## Apply
Either, from the repo root:
```
git apply redis-otp.patch
```
or copy the files in `Dues_Desk/` over your project (same paths). Then:
```
pip install -r Dues_Desk/requirements.txt
```
Set `REDIS_URL=redis://:PASSWORD@HOST:6379/0` (docker compose already wires it: set `REDIS_PASSWORD`). Empty `REDIS_URL` = old PostgreSQL behaviour (rollback).

## What is in it
| file | what |
|---|---|
| `Dues_Desk/db/otp_store.py` | NEW. Redis store: atomic Lua scripts for "rate-limit + save code" and "check code + use it up" |
| `Dues_Desk/db/auth.py` | `_send` and `_check_code` use Redis when `REDIS_URL` is set (old PostgreSQL code kept as the fallback) |
| `Dues_Desk/app.py` | start/close Redis in the lifespan; `/healthz` reports `redis: up/down` (only when enabled) |
| `Dues_Desk/db/engine.py` | **bug fix in your last commit**: `init_db` set a lock timeout but no longer took the lock, so 4 workers on an empty database crashed at start-up about half the time. Both lines are back |
| `Dues_Desk/db/manage.py` | `python -m db.manage check` also pings Redis |
| `Dues_Desk/docker-compose.yml`, `requirements.txt` | Redis service (password, no disk, not published), `redis` package |
| `Dues_Desk/scripts/load_test_otp.py` | the 20-agent live test |
| `Dues_Desk/tests/test_otp_store.py` | 14 tests (skipped when no Redis); `tests/test_database.py` healthz assertion relaxed |
| `Dues_Desk/docs/REDIS_OTP.md`, `DATABASE_AND_LANGUAGES.md` | how it works, settings, what happens when Redis is down |
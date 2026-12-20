# One-time login codes in Redis

**PostgreSQL** keeps everything that must last: users, sessions, dues, chats, audit log.
**Redis** keeps only what lives for minutes: the login / sign-up / password-reset codes and the "how many codes did this phone / IP ask for" counters.

## Why
The PostgreSQL version read the `auth_otps` table, decided in Python, then wrote. When requests arrive together (several workers, or an attacker),
they all read the same old state. Measured with the same test (`scripts/load_test_otp.py`, 20 simultaneous clients, 4 workers), 8 runs on PostgreSQL only and 6 runs on Redis:

| check (simultaneous requests) | PostgreSQL only: runs that broke the limit | what happened | Redis |
|---|---|---|---|
| one code, 20 verifies at once (must log in once) | 4 of 8 (timing dependent) | one code logged in 2 to 5 times | 1 login, 6 of 6 runs |
| 20 wrong guesses at once (limit 5) | 8 of 8 | 8 to 20 guesses counted; in one run the right code still worked afterwards | 5 counted, locked, 6 of 6 |
| 10 code requests for one phone (limit 3) | 7 of 8 | 4 to 6 SMS sent | 3 sent, 6 of 6 |
| 25 code requests from one IP (limit 20) | 6 of 8 | 21 to 24 sent | 20 sent, 6 of 6 |

Redis runs one Lua script at a time, so "check the limit + store the code" and "check the code + use it up" are single steps nobody can squeeze between.

## Turn it on
1. `pip install -r requirements.txt` (adds `redis`)
2. Set `REDIS_URL=redis://:PASSWORD@HOST:6379/0` (`rediss://` for TLS). With `docker compose up --build` it is already wired (service `redis`, set `REDIS_PASSWORD`).
3. Check: `python -m db.manage check` prints `redis (one-time codes) up`. `/healthz` shows `"redis": "up"`.

Leave `REDIS_URL` empty and the app uses the old PostgreSQL table exactly as before (laptop, tests). **That is the rollback:** unset the variable and restart.
In production (`APP_ENV=production`) an empty `REDIS_URL` logs an error at start-up.

## What happens when Redis is down
* Mobile-code requests and verifies answer **503 `otp_unavailable`** immediately (the page shows its generic server error).
* Everything else keeps working: people already logged in, password sign-in, dues, WhatsApp. `/healthz` stays 200 and says `"redis": "down"`.
* When Redis returns, codes work again without restarting the app.
* There is deliberately **no fallback to PostgreSQL** while Redis is down: codes would be split between two stores and the races above would come back.

## Settings
`REDIS_URL`, `REDIS_PREFIX` (default `dd`), `REDIS_MAX_CONNECTIONS` (50 per worker),
`OTP_LIMIT_PHONE_10MIN` (3), `OTP_LIMIT_PHONE_DAY` (10), `OTP_LIMIT_IP_HOUR` (20). Code lifetime is still `OTP_MINUTES` in `db/auth.py` (10).
Single Redis node or a managed non-cluster Redis (Upstash, Redis Cloud, Render, ElastiCache without cluster mode).

## Tests
```
docker run -d -p 6379:6379 redis:7-alpine
pytest tests/test_otp_store.py                      # 14 tests, skipped when no Redis is reachable (TEST_REDIS_URL to point elsewhere)

# live, with real workers: 20 agents sign up and log in together, then the race / brute-force / rate-limit checks
DEV_OTP_ECHO=1 APP_ENV=development AUTH_MODE=required TRUST_PROXY=1 REDIS_URL=redis://127.0.0.1:6379/0 \
  uvicorn app:app --port 3000 --workers 4
python scripts/load_test_otp.py --base http://127.0.0.1:3000 --agents 20
```
Run the load test against a server **without** `REDIS_URL` to see the PostgreSQL numbers in the table above.

## Before real users
* Put the app behind a proxy that **overwrites** `X-Forwarded-For` (`TRUST_PROXY=1` trusts it). The compose file publishes port 3000 directly, so anyone can send a fake header there and dodge the per-IP limit. The per-phone limits do not depend on it.
* Set a real `REDIS_PASSWORD` and `APP_SECRET`. Do not publish Redis' port.

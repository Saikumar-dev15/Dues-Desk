# Deploying on Render so accounts survive (and moving your laptop account there)

## Why the phone said "No account ... on this server (xxx.onrender.com)"
Two separate reasons, and you need to fix both:
1. **The account was made on the laptop.** The laptop has its own database file. The Render server has its own. They never meet.
2. **A Render web service has a temporary disk.** Files written to it are deleted at every deploy and restart (a persistent disk is a paid extra). Without `DATABASE_URL` this app keeps accounts in a SQLite *file*, so even an account made on the Render site is gone after the next deploy or sleep.
   The app now says so: the Render log shows an `ERROR ... accounts WILL disappear`, and `https://YOUR-SITE.onrender.com/healthz` shows `"storage":"temporary"` until `DATABASE_URL` is set.

## Step 1: a permanent PostgreSQL database
* **Neon (free, no expiry):** neon.com -> new project -> copy the **direct** connection string (not the one with `-pooler` in the host). Free: 1 GB; it sleeps after 5 idle minutes and wakes on the next request.
* **Render PostgreSQL:** works with the same steps, but a *free* Render database is deleted 30 days after it is created. Fine for a demo, not for users.

## Step 2: settings on the Render service (Environment tab)
| name | value |
|---|---|
| `DATABASE_URL` | Neon: the connection string. Render PostgreSQL: its **Internal** URL (same region as the service) |
| `APP_SECRET` | a long random text, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `OTP_PROVIDER`, `DEV_OTP_ECHO`, `APP_ENV` | **to try sign-up without paying for SMS:** `console`, `1`, `development`. The sign-up page then shows the code ("Demo code"). Never leave this on for real users |
| real SMS | `APP_ENV=production`, `OTP_PROVIDER=twilio` with `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM` (or `TWILIO_MESSAGING_SERVICE_SID`), or `OTP_PROVIDER=msg91` with `MSG91_AUTH_KEY`, `MSG91_TEMPLATE_ID` |
| `REDIS_URL` (optional) | a Render Key Value instance's Internal URL, see `docs/REDIS_OTP.md` |
| `SARVAM_API_KEY` | for the Sage voice |

Save, let it deploy, then open the **Logs**: you must see `database in use: PostgreSQL ...` and no `ERROR ... accounts WILL disappear`.
Never paste a database URL into GitHub or a chat: it contains the password. Keep it in Render's Environment tab only.

## Step 3: bring your laptop account to the deployed database (or simply sign up on the Render site)
On the laptop, in the `Dues_Desk` folder with the virtual environment active. Use the database URL that works **from outside** (Neon's string, or Render's **External** URL):
```
python scripts/copy_database.py --to "postgresql://USER:PASSWORD@HOST/DBNAME" --dry-run     # shows what would be copied
python scripts/copy_database.py --to "postgresql://USER:PASSWORD@HOST/DBNAME"               # asks, then copies
```
It copies accounts and their data from your local `dues_desk.db`; passwords travel as the hashes they already are. It is safe to run again: nothing is deleted, overwritten or duplicated. Login sessions and one-time codes are not copied.

## Step 4: the phone
Open the **Render address** (the same one every time) and sign in with the username or the mobile number and the password. Always use that one address.
The first request after a quiet period is slow on a free service while it wakes up.

## Quick reading of the messages
| message | meaning |
|---|---|
| No account with this username / number and password on this server (host) | that server has no such account: wrong address, an account made somewhere else, or a database that was erased |
| Wrong password. N tries left | the account exists, the password is different (capitals matter) |
| too many attempts | wait a while or use "Log in with a code" |

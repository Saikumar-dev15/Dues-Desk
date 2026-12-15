# WhatsApp setup for Dues Desk

## Who does what

* **Your users (the suppliers)** never set anything up. They open *Messages*, press **Send payment reminder**, and the
  message goes to the buyer's WhatsApp. Buyer replies show up in the same chat. That is all they ever see.
* **You, the owner of Dues Desk,** connect WhatsApp **once** for the whole product, below. It is a hidden page
  (`/whatsapp`) that only opens on the computer that runs Dues Desk. It is not linked from any screen, so users cannot find it.

## Owner setup (once, about 20 minutes)

You do **not** need to edit any file. Dues Desk has a page that does it for you.

1. Start Dues Desk on your computer (`cd Dues_Desk` then `python app.py`) and open **http://localhost:5000/whatsapp**.
2. **Create the Meta app (once).** Go to developers.facebook.com → *My apps* → *Create app* → choose **Business** → add the
   **WhatsApp** product. Meta gives you a free *test number* and a page called **WhatsApp → API Setup**.
3. **Copy 4 things into the Dues Desk page** and press **Save and test connection**:

   | Dues Desk asks for | Where to find it in Meta |
   |---|---|
   | Access token | API Setup → *Generate access token* |
   | Phone number ID | API Setup, under *From* (a long number, not a phone number) |
   | WhatsApp Business Account ID | API Setup, just below it |
   | App secret | *App settings → Basic → App secret → Show* |

   A green **Connected** box means Meta accepted the keys. The page saves them for you.
4. **Allow your own phone to receive.** In Meta → API Setup → *To*, add your phone number and type the code WhatsApp sends
   you. (While you use Meta's test number, only phones on this list can receive messages.)
5. On the Dues Desk page press **Submit templates to Meta**, then **Refresh** until all six say *Approved*
   (minutes to a day).
6. **Try it.** In *Contacts* save that same phone as a buyer's WhatsApp number. Open *Invoices* (or *Messages*) and press
   **Send reminder**. It arrives in your WhatsApp.
7. **To get the buyer's replies back into Dues Desk** (optional but this is what makes it a real conversation): run
   `ngrok http 5000`, paste the https address it prints into card 3 of the page, then copy the *Callback URL* and
   *Verify token* into Meta → WhatsApp → Configuration → Webhook → *Verify and save*, and subscribe to **messages**.

(Running Dues Desk in Docker? The page only opens for the computer itself, so add `WHATSAPP_SETUP_OPEN=1` to `.env` while you
set up, then remove it.)

If something is wrong the page tells you in plain words (wrong token, wrong ID, template waiting for approval...).
The access token on the API Setup page expires after 24 hours; for longer use make a permanent *System User* token
(Business settings → Users → System users).

**If Meta refuses to create the templates on a test account**, paste the red message the page shows and we will adjust.
Messages cannot be sent automatically until at least one reminder template is approved.

---

# The details (you can skip this)

Goal: when a supplier presses **Remind** or types in Messages, the buyer receives it on **WhatsApp** from a trusted
business profile called **Dues Desk** (with the Dues Desk logo), and the buyer's reply shows up in the same chat.

## How it works

```
Supplier (browser)            Dues Desk server                 Meta WhatsApp Cloud API          Buyer's phone
 Remind / type  ───────────▶  whatsapp.py  ───────────────────▶  "Dues Desk" business number ──▶ WhatsApp
                                  ▲                                         │
 Messages page  ◀── ticks, replies ┴──────  POST /webhook/whatsapp  ◀───────┘   (✓ ✓✓ blue ✓✓, replies)
```

* **One sender for everyone: the Dues Desk business number.** Every buyer sees the same name and logo, which is what
  makes the message look official instead of spam. The text itself names the supplier's shop and phone number
  (taken from *Account → profile*), so the buyer knows who the reminder is for.
* **The supplier's own number** is used inside the message ("For help, contact +91 …"). It is never the sender.
* **The buyer's number** comes from *Contacts → WhatsApp number* and is saved as `+91 98765 43210`.

### WhatsApp's rules (they decide how the screens behave)

| Situation | What WhatsApp allows | What Dues Desk does |
|---|---|---|
| You message first (a reminder) | Only a **pre-approved template** | Sends one of 15 templates (gentle / firm / final × English / Hindi / Telugu / Tamil / Kannada), with 3 quick-reply buttons: *I'll pay today*, *Need more time*, *Already paid* |
| The buyer replied in the last 24 h | Any free text, images, PDFs | Composer is enabled; the buyer's replies appear in the chat |
| 24 h passed with no reply | Templates only | The message box is replaced by one **Send payment reminder** button. The box returns when the buyer replies |

Quick-reply taps arrive in the chat and also drop a note in the *Dues Desk* notifications chat
("Ramesh says the payment is already made…").

## What you need

1. A **Meta developer account** and a **Meta business portfolio** (business.facebook.com).
2. An **app** of type *Business* with the **WhatsApp** product added.
3. A **phone number for Dues Desk** that is not already used on a personal WhatsApp account. Register it in
   *WhatsApp Manager → Account tools → Phone numbers* and set the **display name to `Dues Desk`**.
4. A **permanent token**: Business settings → Users → *System users* → add a system user (Admin) → assign your app and
   WhatsApp account → *Generate token* with `whatsapp_business_messaging` and `whatsapp_business_management`.
   (The temporary token on the *API Setup* page expires in 24 hours.)
5. A public **HTTPS address** for the webhook. For testing: `ngrok http 5000` (or a Cloudflare tunnel). For real use: your server's domain.

## Doing it by hand instead (same result as the Connect page)

1. Copy `.env.example` to `.env` and fill in `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID`,
   `WHATSAPP_APP_ID`, `WHATSAPP_APP_SECRET`, and invent a long random `WHATSAPP_VERIFY_TOKEN`.
2. Start the server: `python app.py` (or `docker compose up --build`).
3. Set the profile (logo, About, category) and submit the templates:
   ```bash
   python scripts/whatsapp_setup.py profile
   python scripts/whatsapp_setup.py templates
   ```
4. In the Meta app dashboard → **WhatsApp → Configuration → Webhook**: Callback URL
   `https://YOUR-DOMAIN/webhook/whatsapp`, Verify token = your `WHATSAPP_VERIFY_TOKEN`, **Verify and save**, then
   subscribe to the **messages** field. Then run `python scripts/whatsapp_setup.py subscribe`.
5. Wait until `python scripts/whatsapp_setup.py status` shows every template as **APPROVED** (minutes to a day) and the
   display name as **APPROVED**.
6. In Dues Desk: *Contacts → edit a buyer → WhatsApp number*, make sure *Settings → Notifications → WhatsApp* is on, then
   open *Invoices → Remind*. The reminder shows ✓ → ✓✓ → blue ✓✓ as it is delivered and read.

### Trying it before Meta approves anything

Set `WHATSAPP_DEMO=1` in `.env` and leave the token empty. Nothing leaves your computer, the chat header says *Test mode*, and
ticks advance by themselves. To act as the buyer:

```bash
python scripts/simulate_reply.py "98765 43210" "Sir, I will send the payment on Friday"
python scripts/simulate_reply.py "98765 43210" --button ALREADY_PAID
```

While Meta's *test number* is in use, you can only message phone numbers you added to the **To** list on the API Setup page.

## The name and logo the buyer sees

| Part | Where it is set | Notes |
|---|---|---|
| Logo | `scripts/whatsapp_setup.py profile` uploads `frontend/dashboard/assets/dues-desk-logo.png` (640×640) | Shown in the chat header and the business profile. WhatsApp crops it to a circle. |
| Name `Dues Desk` | WhatsApp Manager → Phone numbers → Profile (display name) | Meta reviews it (about 1–3 working days). It shows in the business profile, and in the chat header and chat list once Meta approves the display name. Until then the buyer may see just the phone number. |
| About / description / website / e-mail | `profile` command (`WHATSAPP_PROFILE_*` in `.env`) | Shown when the buyer taps the business name. Add your real website and e-mail: it builds trust. |
| Green tick | Meta Business verification + an *Official Business Account* request | Optional, decided by Meta. You cannot force it from code. |

A buyer who has **saved your number** under their own name sees their own name, not yours. Ask buyers to save "Dues Desk".

## Rules you must follow (these protect your number)

* Only message buyers who **agreed** to get WhatsApp messages from the supplier (Meta's opt-in rule). The contact form says so.
  Many "block" or "report spam" taps lower your quality rating, and Meta can then limit or pause the number or a template.
* Reminders are *utility* messages about an existing debt. Keep the tone polite; do not use them for offers.
* Business-initiated messages are **charged per message** by Meta (see Meta's current pricing for India). Check it before launch.
* A new business is limited to 250 unique buyers per rolling 24 hours until it is verified and its quality is good.
* Dues Desk stops at 3 reminders per buyer per day and 40 messages per user per hour (`.env` can change this).

## Known limits of this version

* **No login and no database yet.** Sessions live in memory. If the server restarts, the link between a buyer's phone and a
  supplier's chat is lost, and replies to older reminders are ignored. Add accounts and a database before real customers use it.
* When two suppliers have the same buyer number, a reply is routed to the supplier who wrote to that buyer **last**.
* Photos, voice notes and documents sent by buyers appear as a placeholder line ("📷 Photo… open WhatsApp to view it").
* WhatsApp is rolling out **usernames**. A buyer who hides their number is identified by an id instead; Dues Desk learns that id
  from the first delivery tick it receives for that buyer and matches later replies with it.

## Troubleshooting

| Message under a reminder / toast | Meaning |
|---|---|
| The reminder template is not approved yet | Run `scripts/whatsapp_setup.py status`; wait for APPROVED |
| This number does not seem to be on WhatsApp | Wrong number, or the buyer has no WhatsApp |
| Test numbers can only message people added in Meta's "To" list | Add the buyer there, or use a real number |
| The access token has expired | Create a permanent system-user token |
| No reply appears in the chat | Webhook not verified, `messages` field not subscribed, wrong `WHATSAPP_APP_SECRET` (the server log says `bad signature`), or the buyer's number is not saved on the contact |

## Database mode, languages, and more than one server

* **Logged-in shopkeepers are stored in PostgreSQL** (see `DATABASE_AND_LANGUAGES.md`). Buyers' replies and delivery ticks are filed in
  the `wa_events` table by the webhook and applied to the shopkeeper's chat on their next request, so nothing is lost on a restart and
  any worker can receive the webhook. If the database is down the webhook answers **503**, so Meta delivers the message again later.
* The webhook decides who a reply belongs to from the `wa_contacts` table: the shopkeeper who wrote to that phone number most recently.
* The hourly / daily limits (`WHATSAPP_MAX_PER_HOUR`, `WHATSAPP_MAX_REMINDERS_PER_DAY`) are counted per **account**, from the database.
* **Reminder templates now exist in 5 languages**: `dd_reminder_<gentle|firm|final>_<en|hi|te|ta|kn>` = 15 templates. Run
  `python scripts/whatsapp_setup.py templates` again: it only submits the ones Meta does not have yet (the 6 English/Hindi ones stay as they are).
  A shopkeeper using Telugu / Tamil / Kannada sends the reminder in that language; a template that is not approved yet gives the usual
  "template not approved" message for that language only.
* **Please read the Telugu / Tamil / Kannada template texts in `whatsapp.py` (`BODY['te']` ...) with a native speaker before submitting.**
  Meta approves a template as written, and an approved template cannot be edited (a new name/version is needed).
* Only the Meta setup page (`/whatsapp`, for the person running the server) is English/Hindi; everything a shopkeeper sees is in all 5 languages.

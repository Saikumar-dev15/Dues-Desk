# Signing in from any device

An account lives in the **database of the server it was created on**. The password works everywhere that server (and that database) is reached;
a different server, or the same program started in a different folder, is a different database that has never heard of you.
That is what "Wrong username or password" with a correct password means: the page now says *which* server answered, e.g. `(192.168.1.7:5000)`.

## Which database am I on?
* Every start prints a line like `database in use: SQLite file C:\...\Dues_Desk\dues_desk.db  (3 accounts)`.
* `python -m db.manage users` (run inside the `Dues_Desk` folder) lists the accounts in the database in use.
* If another `dues_desk.db` with accounts exists (for example in the folder you used to start the app before), the start-up prints a **WARNING** with its path.
  Stop the app, copy that file over `Dues_Desk\dues_desk.db`, start again.
* The SQLite file now always sits in the `Dues_Desk` folder, whichever folder you start the app from (it used to be created in the current folder).
  Do not keep it inside OneDrive: syncing a database file that is open can corrupt it.

## Three ways to open the same app on a phone
1. **Same Wi-Fi (testing):** `python app.py --lan`. The banner prints `http://192.168.x.x:5000`: open exactly that on the phone.
   Allow Python in the Windows firewall (private networks) when it asks. `localhost` or `127.0.0.1` on a phone means the phone itself.
2. **Anywhere while testing:** a tunnel such as cloudflared or ngrok pointed at port 5000 gives a public https address. Use that same address on every device.
3. **Real users:** deploy the app (Render, Railway, a VPS ...) with PostgreSQL (`DATABASE_URL`) and Redis (`REDIS_URL`), see `docs/REDIS_OTP.md`.
   Every device then opens the same https address, and accounts never depend on your laptop being switched on.

## Ways of typing that now work
Username in any case, with spaces, with a leading `@`, full-width letters. Mobile number as `98765 43210`, `+91 98765-43210`, `098765 43210`, or in Hindi / Telugu /
Tamil / Kannada digits. A space the phone keyboard adds after the password is ignored; capital letters in a password still matter.

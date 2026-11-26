# Voice Panel

A personal web dashboard for keeping Discord accounts sitting in a voice
channel, from any device. You open a Render URL, log in with your own
password, add your account tokens once, and start/stop/join from a phone,
laptop, whatever.

Only you can reach it: there is a single password, set by you, as an
environment variable. Nobody can add a token unless they already have your
password.

## Deploy to Render (free, no card)

1. Put this folder in a **private** GitHub repo (don't make it public —
   even though tokens aren't committed, keep the whole project private).
2. On [render.com](https://render.com), sign up with GitHub (no card needed).
3. **New +** → **Web Service** → pick your repo.
4. Settings:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app`
   - **Instance type**: Free
5. Add environment variables (under *Environment*):
   - `PANEL_PASSWORD` = a password only you know
   - `SECRET_KEY` = any random long string (used to sign your login session)
6. Deploy. Render gives you a URL like `https://yourname.onrender.com` —
   open it from any device and log in with `PANEL_PASSWORD`.

## Using it

1. On the dashboard, add an account: a label, its token, and the server
   (guild) ID you want it to sit in.
2. Click **Start** — it logs the account in. Once it says "Connected",
   the channel dropdown fills in automatically with that server's voice
   channels.
3. Pick a channel, choose mute/deafen, click **Join selected channel**.
4. It stays there and rejoins automatically if moved or disconnected
   (checked every 30 seconds), same as the original script.
5. **Stop** logs the account out completely. **Leave voice** just steps
   out of the channel but keeps the account logged in.

## Things worth knowing

- **Free Render web services sleep after inactivity** and spin back up
  on the next visit — but once *you* open the dashboard and click Start,
  the account stays connected in the background as long as the service
  itself stays up. Free services still get periodically recycled/restarted
  by Render; when that happens you'll need to reopen the dashboard and
  press Start again for any account that isn't already showing "In voice".
  There's no cron/ping trick that avoids this on the free tier without
  adding a paid disk or instance.
- **Saved accounts don't survive a redeploy** on the free tier (no persistent
  disk) — your tokens live in `accounts.json` on the running instance. If
  you redeploy, you'll need to re-add accounts. If that's annoying, Render's
  paid persistent disk add-on fixes it, or you can keep a private backup of
  your tokens somewhere safe and re-paste them.
- Using self-bot tokens like this is against Discord's Terms of Service,
  and accounts can be locked or banned for it, especially several logging
  in from the same server IP. Test with a throwaway account first.
- Never share your Render URL or `PANEL_PASSWORD` — whoever has both can
  log in and see/add your tokens.

# Setup (Windows)

About 30 to 45 minutes, once. Everything here is free. Do steps 0 to 6 first. Step 7 turns on phase 2 (finding jobs). Step 8 can wait until phase 4.

After each step, run `uv run jobagent doctor`: it shows what's done (OK), what's left (TODO) and what's broken (FAIL).

## 0. Install and check

Open PowerShell in `C:\Projects\job-agent` and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

This installs uv (the Python package manager), Python 3.12 and the dependencies, creates `.env` from `.env.example`, and runs the doctor.

Your private files live in `private/`, which git never uploads:
- `private/profile.yaml`: preferences, score weights and the answer bank
- `private/resume/master.yaml`: your master resume as text
- `private/resume/original.pdf`: your original PDF, used by the layout test

Check the resume renders: `uv run jobagent resume render`, then open `output\master\Anshul_Kandari_PM_Master.pdf`.

## 1. Supabase (database and file storage)

1. Go to https://supabase.com, sign in with GitHub or Google, and create a new project. Name it `job-agent`, pick the **Mumbai (ap-south-1)** region, and save the database password somewhere safe (you won't need it day to day).
2. In the project, open **SQL Editor > New query**, paste the whole of `supabase/migrations/0001_init.sql`, and click **Run**. You should see "Success. No rows returned".
3. Open **Project Settings > API Keys**. Copy the **Project URL** and the **secret** key (on the "Legacy API keys" tab this is the `service_role` key; either works).
4. Put them in `.env`:
   ```
   SUPABASE_URL=https://xxxx.supabase.co
   SUPABASE_KEY=...
   ```
5. Upload your profile, resume and company list: `uv run jobagent profile push`

Keep the secret key private: it can read and write everything. It goes only in `.env` and in the dashboard's secrets (step 5), never in git.

## 2. Fill in the answer bank

`uv run jobagent profile validate` lists the blank answers (CTC, notice period, visa needs and so on). Fill them in `private/profile.yaml` and run `uv run jobagent profile push`, or fill them on the dashboard's Profile page once it's running. A blank answer is fine: the applicator will stop and ask you instead of guessing.

## 3. Run the worker

```powershell
uv run jobagent worker
```

Leave it running. In a second PowerShell window, run `uv run jobagent task ping`. The worker window should log the ping within a few seconds.

To start the worker automatically whenever you log in to Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
```

Logs go to `logs\worker.log`.

## 4. Telegram alerts

1. In Telegram, open a chat with **@BotFather**, send `/newbot`, and follow the prompts. Copy the token it gives you.
2. Open a chat with your new bot and send it any message (for example "hi").
3. In a browser, open `https://api.telegram.org/bot<TOKEN>/getUpdates` (with your token in place of `<TOKEN>`). Find `"chat":{"id":123456789` and copy that number.
4. Put both in `.env`:
   ```
   TELEGRAM_BOT_TOKEN=...
   TELEGRAM_CHAT_ID=123456789
   ```
5. Test it: `uv run jobagent telegram test`

## 5. Dashboard with Google sign-in

### 5a. Google sign-in (Google Cloud, free)

1. Go to https://console.cloud.google.com and create a project called `job-agent`.
2. Open **APIs & Services > OAuth consent screen** (or **Google Auth Platform**). Choose **External**, fill in the app name and your email, and under **Audience / Test users** add `anshul4194@gmail.com`.
3. Open **Clients** (or **Credentials > Create credentials > OAuth client ID**). Choose **Web application**. Under **Authorized redirect URIs** add both:
   - `http://localhost:8501/oauth2callback`
   - `https://<your-app-name>.streamlit.app/oauth2callback` (you choose this name in step 5c; you can add it later)
4. Copy the **Client ID** and **Client secret**.

### 5b. Try it on your laptop

Copy `.streamlit\secrets.example.toml` to `.streamlit\secrets.toml` and fill it in. For local use set `redirect_uri = "http://localhost:8501/oauth2callback"`. For `cookie_secret`, use any long random string, for example the output of `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`.

```powershell
uv run streamlit run dashboard/app.py
```

Sign in with Google. You should see the Jobs page, and the Profile page should show your answer bank.

### 5c. Put it online for your phone (Streamlit Community Cloud)

1. Go to https://share.streamlit.io and sign in with GitHub. Allow it to access the `job-agent` repo.
2. Click **Create app** and choose to deploy from GitHub: repository `job-agent`, branch `main`, main file `dashboard/app.py`. Pick an app URL, for example `anshul-job-agent`.
3. Under **Advanced settings**, choose Python **3.12** and paste your `secrets.toml` content into **Secrets**, with `redirect_uri = "https://anshul-job-agent.streamlit.app/oauth2callback"`.
4. Deploy. Add that redirect URI in Google Cloud (step 5a.3) if you haven't yet.
5. On your phone, open the URL, sign in, and use **Add to Home screen**.

The page address is public, but only the emails in `allowed_emails` can get past sign-in, and the data needs the secret key that only the app holds.

## 6. Accounts the agents will use (before phase 2)

- **Gemini API key** (free): https://aistudio.google.com > Get API key. Put it in `.env` as `GEMINI_API_KEY`.
- **Anthropic API key**: https://console.anthropic.com > API keys. Put it in `.env` as `ANTHROPIC_API_KEY`. Set a monthly spend limit (for example $10) under Billing.
- **Gmail API**: in the same Google Cloud project, enable the **Gmail API**, then create an OAuth client of type **Desktop app** and download its JSON to `private/gmail_client.json`. Phase 2 walks you through the one-time sign-in.

## 7. Phase 2: let the agents look for jobs

After step 6:

1. **Database update.** In Supabase, open **SQL Editor > New query**, paste the whole of `supabase/migrations/0002_seen_postings.sql`, and click **Run**.
2. **Safe Browsing** (checks links against Google's list of phishing and malware sites). Gemini keys from AI Studio don't work for this, so make a separate key:
   1. In https://console.cloud.google.com, pick your `job-agent` project, open **APIs & Services > Library**, search for **Safe Browsing API** and click **Enable**.
   2. Open **APIs & Services > Credentials > Create credentials > API key**. Click **Edit API key**, under **API restrictions** choose **Restrict key > Safe Browsing API**, and save.
   3. Put it in `.env` as `SAFE_BROWSING_API_KEY=...`, then check it:
      ```powershell
      uv run jobagent link check https://example.com
      ```
      It should end with `Safe Browsing: reachable`. Without a working key, links are still checked by the rules (look-alike domains, IP addresses, file types, short links), just not against Google's list.
3. **The agents' Chrome.** The agents use their own Chrome profile (in `browser-profile/`, never committed), separate from your everyday Chrome. Sign in once:
   ```powershell
   uv run jobagent browser login
   ```
   A Chrome window opens with LinkedIn and Naukri. Sign in to both (tick "remember me"), then close the window. Do this again if a scan reports "wants a sign-in".
4. **Gmail.** `uv run jobagent gmail auth` opens your browser. Choose your account and allow **read-only** access. Google may warn that the app is unverified: that's your own app, so click **Advanced > Go to job-agent**. Phase 3 will ask once more, to add drafts.
5. **Check:** `uv run jobagent doctor` should show OK under "Phase 2".
6. **Try each source** (this prints what it finds and saves nothing):
   ```powershell
   uv run jobagent scout try protocoljobs
   uv run jobagent scout try iimjobs
   uv run jobagent scout try naukri
   uv run jobagent scout try gmail
   uv run jobagent scout try linkedin_jobs     # uses about 4 of today's 60 LinkedIn page views
   uv run jobagent scout try linkedin_posts    # about 2 more
   ```
   A Chrome window opens and browses at human speed. Leave it alone until it closes. To keep it out of your way, set `BROWSER_OFFSCREEN=true` in `.env`.
7. **First full scan:** with the worker running, press **Scan now** on the dashboard (or send `/scan` to your bot). Parsing and scoring take a few minutes (Gemini's free tier allows about 13 calls a minute), then the top 10 arrive on Telegram.

From then on the worker queues a scan every morning at 8 AM IST, or as soon as the laptop wakes after 8.

## 8. Bitwarden (before phase 4)

Create a free account at https://bitwarden.com and install the phone app and browser extension. Phase 4 installs the Bitwarden command-line tool so the applicator can save the logins it creates. You'll see them in the Bitwarden app on any device.

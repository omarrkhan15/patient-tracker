# Deploying Patient Tracker on Vercel

Read the limits first.

## Limits of Vercel for this project
1. **Uploads are capped at 4.5 MB.** Vercel rejects larger request bodies (error 413) before the app sees them. Milestone 1 says P3 accepts JPG and PDF up to 10 MB, so files between 4.5 and 10 MB will fail here.
2. **No background worker.** Vercel cannot run `manage.py reminders`. Reminders (P6) are sent by an endpoint, `/cron/reminders`, that an outside scheduler must call every minute. Vercel's own cron on the Hobby plan runs once a day at most, so use the free scheduler in step 8.
3. **No persistent disk.** The database must be an external PostgreSQL (step 2) and the secret keys come from environment variables (step 4).
4. **Booking needs demo mode.** Doctors' free slots are only created by the demo seed, so the deployment runs with `DEMO_MODE=1`. That creates demo accounts with the public password `ClinicDemo!2026`. Keep the link private and take the site down after your demo.

This setup was tested locally (keys from environment variables, HTTPS header, reminder endpoint). It has not been run on Vercel itself.

## 1. Put the project on GitHub
Create a private repository and push the project folder (the one containing `manage.py`).

## 2. Create the PostgreSQL database
Create a free Postgres database at neon.tech (or through the Vercel Marketplace). Name the database exactly **patient_tracker_demo**. Note the host, user and password, and use the **pooled** host if Neon offers one.

## 3. Get an email account for verification codes
Vercel cannot print codes to a terminal. Use real SMTP, for example Gmail: turn on 2-step verification, create an **App password**, and use host `smtp.gmail.com`, port `587`, TLS on.

## 4. Generate the secret keys
In the VS Code terminal (venv active):
```
python scripts/make_vercel_env.py
```
Keep the five lines it prints. Run it only once: the same values must be used for the database setup and for Vercel. Changing `CLINICAL_KEY` later makes saved records unreadable.

## 5. Set up the database from your PC
Paste your own values into these PowerShell lines (all of them, each time you open a new terminal):
```
$env:DEMO_MODE = "1"
$env:PGHOST = "your-neon-host"
$env:PGPORT = "5432"
$env:PGDATABASE = "patient_tracker_demo"
$env:PGUSER = "your-user"
$env:PGPASSWORD = "your-password"
$env:PGSSLMODE = "require"
$env:SESSION_KEY = "..."
$env:CLINICAL_KEY = "..."
$env:VAPID_PRIVATE_PEM_B64 = "..."
$env:VAPID_PUBLIC_KEY = "..."
python manage.py migrate
python manage.py seed_demo --if-empty
```

## 6. Add the environment variables in Vercel
Project Settings → Environment Variables. Add every `$env:` variable from step 5, plus:

| Name | Value |
|---|---|
| DEMO_MODE | 1 |
| HTTPS_ONLY | 1 |
| CRON_SECRET | the value from step 4 |
| ALLOWED_HOSTS | your-project.vercel.app |
| CSRF_TRUSTED_ORIGINS | https://your-project.vercel.app |
| EMAIL_HOST | smtp.gmail.com |
| EMAIL_PORT | 587 |
| EMAIL_USE_TLS | 1 |
| EMAIL_HOST_USER | your Gmail address |
| EMAIL_HOST_PASSWORD | the app password |
| DEFAULT_FROM_EMAIL | Patient Tracker <your Gmail address> |
| CLINIC_TIME_ZONE | Asia/Karachi |
| VAPID_SUBJECT | mailto:your Gmail address |

Set these **before** the first deploy, because Vercel loads the settings during the build. If you don't know your final domain yet, deploy once, read the domain Vercel shows, then fix `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` and redeploy.

## 7. Deploy
In Vercel choose **Add New → Project**, import the GitHub repository, leave the settings as detected (Django, Python 3.12) and click **Deploy**. Open `https://your-project.vercel.app/login`.

## 8. Send reminders every minute
1. Create a free account at cron-job.org.
2. New cron job: URL `https://your-project.vercel.app/cron/reminders`, schedule every 1 minute.
3. In the advanced settings add the header `Authorization` with the value `Bearer ` followed by your `CRON_SECRET`.
4. A successful run returns `{"processed": 0}` (or a higher number when reminders were sent).

## 9. Keep free slots available
Booking shows only future slots, and the seed creates slots for the next 7 days. Before your demo run, from the PC with the step 5 variables set:
```
python manage.py seed_slots
```

## Test after deploying
1. Sign in as `admin@demo.test`, `noor@demo.test` and `mira@demo.test` (password `ClinicDemo!2026`).
2. Sign up a new patient and check that the code arrives by email.
3. Upload a PDF under 4 MB as the patient and open it as the doctor.
4. Book a checkup, then enable reminders in Chrome.

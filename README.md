# Patient Tracker

A responsive classroom application for the patient → assigned doctor → patient handoff. A doctor saves a dated checkup with notes and a prescription. The patient opens the same visit from **Past visits**. The hospital administrator verifies doctors and manages assignments.

## Start the clinic

Install Docker Desktop with Linux containers, or Docker Engine with the Compose v2 plugin. Start Docker, open a terminal in the directory containing `compose.yaml`, and run:

```sh
docker compose up --build -d
docker compose ps
```

Open the [clinic](http://localhost:8086/login) and [local email inbox](http://127.0.0.1:8026). The first build needs internet for packages and images. Core records, email verification, and booking then work locally. Browser push requires an internet connection to the browser's push service. Both published ports bind to loopback.

The setup service initializes random deployment keys, migrates PostgreSQL, and seeds an empty demo once. The web and reminder services share database state. The database stores authenticated ciphertext for clinical histories, visit contents, report filenames, private report bytes, and subscription details. Report bytes and metadata commit together. Identity and assignment fields support authorized lookup. Separate persistent volumes hold the database and keys.

| Workspace | Demo email | Starting point |
| --- | --- | --- |
| Patient | mira@demo.test | Mira Khan · PT-1001 |
| Doctor | noor@demo.test | Two scheduled patients and one unscheduled patient |
| Other doctor | sami@demo.test | Omar Aziz · PT-1004 |
| Spare doctor | spare@demo.test | Dr Rana · deactivation rehearsal |
| Admin | admin@demo.test | Overview, doctors, assignments, usage |

All **fictional demo** accounts use **ClinicDemo!2026**. Use separate browser profiles for different roles. Email codes and newly issued doctor credentials arrive in Mailpit. Newly registered patients can complete their history before assignment.

## Run on your PC without Docker (simplest)

Needs Python 3.12 only. Open PowerShell in the project folder (the one containing `manage.py`):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python bootstrap.py
$env:DEMO_MODE = "1"
$env:EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
python manage.py migrate
python manage.py seed_demo --if-empty
python manage.py runserver 8086
```

Open http://localhost:8086/login. Without Docker there is no Mailpit inbox: the six-digit verification code and any new doctor's password are printed in this PowerShell window. For reminders, open a second PowerShell window in the same folder, activate `.venv`, set the same three `$env:` values, and run `python manage.py reminders`. If the booking page shows no free times, run `python manage.py seed_slots`. To start over, stop the server, delete `.runtime\patient_tracker_demo.sqlite3`, and repeat the `migrate` and `seed_demo` lines. Each new PowerShell window needs the `$env:` lines again. This mode uses SQLite, which is fine for the demo. The 10,000-patient evidence was measured on PostgreSQL through Docker.

## Run the demonstration

1. **Entry.** Sign in as the admin. Open **Doctors → Create doctor**, enter a fictional registration reference, perform the manual check, and confirm it. Open the issued credentials in Mailpit. In another browser profile create a patient account, try an incorrect verification code, then use the emailed six-digit code. After verification, a permanent patient ID appears on the profile. Sign out to demonstrate wrong-password rejection.
2. **Patient submission.** Enter the patient’s name and medical history. Save, refresh, and revise one field. Upload the supplied [fictional lab PDF](docs/fixtures/fictional-lab.pdf). In the admin workspace assign the new ID to Dr Noor. Refresh the patient’s profile to see the assignment.
3. **Booking.** Select an available time under **Appointments**, review it, and confirm. Show the saved checkup and its clinic time zone. Use a time more than 24 hours away for the reminder rehearsal below.
4. **Doctor review.** As Noor, search the new patient's name or part of the ID. Open their report, return to the report list, and refresh. Its New marker clears. Their unopened history retains its marker. Open Mira’s record to show older entries in History, Reports, and Medicines. As Sami, open a copied Mira record or file URL to demonstrate denial.
5. **Handoff.** As Noor, add a visit to the new patient. Save a distinctive fictional note and explicit prescription. Switch to the patient profile, open **Past visits**, and read the same date, author, note, and prescription. The [doctor](docs/evidence/doctor-saved-visit.png) and [patient](docs/evidence/patient-same-visit-360.png) screenshots capture this handoff.
6. **Hospital controls.** Apply the seed's three-day window in **Usage**. Expect three registrations and daily visits of 1, 0, 2. The middle day alone returns one registration and zero visits. Deactivate Dr Rana and retry the spare login. Finish with the [story and quality evidence](docs/story-evidence.md).

## Stop, restart, reset, and verify

```sh
docker compose stop
docker compose start
docker compose logs --tail=50 setup
docker compose exec web python manage.py seed_slots
docker compose exec web python manage.py test clinic.tests -v 2
docker compose exec web python manage.py test clinic.benchmark -v 1
```

The running classroom seed uses 14–16 November 2026. The setup log prints the inclusive reporting dates for each new seed. The seed uses clinic-local today minus ten days for the first reporting day. Refresh slots without changing prior records using `seed_slots`. The tests create and remove their own test database. The benchmark adds 10,000 patients in that disposable database and times eight real HTTP operations three times per dataset. It takes longer than the story suite.

**Reset the classroom database** when you are ready to discard the demo’s accounts, sessions, uploads, bookings, visits, and reminder state:

```sh
docker compose stop worker web
docker compose run --rm --no-deps web python manage.py seed_demo --reset
docker compose start web worker
```

Reset requires demo mode, the dedicated database name, and a demo seed marker on an occupied database. Mailpit has its own inbox. For a persistent scale demonstration on a separate Compose project, run `python manage.py seed_demo --scale` in that project's web container. Repeating the command preserves the same 10,000 synthetic accounts. The classroom seed remains small by default.

## Rehearse the two real reminders

1. Use a supported browser on localhost or HTTPS. Sign in as the patient, choose **Appointments → Enable reminders**, grant permission, and check that the page reports enrollment. Keep this browser profile available and allow notifications in the OS. The local VAPID key pair is generated automatically by `bootstrap.py` during first setup. The public key is supplied to the browser. The private key stays in the deployment key volume.
2. Stop continuous polling so the clock boundaries can be inspected one at a time. Book at time T more than 24 hours ahead and identify the two jobs for that patient and booking.

```sh
docker compose stop worker
docker compose exec web python manage.py demo_clock
```

3. Substitute the printed numeric 24-hour job ID for `JOB_ID`. The first cycle should leave that job pending. At the exact boundary, the worker attempts one delivery to each enabled subscription. The next cycle should add no duplicate delivery. Repeat these four commands for the 1-hour job ID.

```sh
docker compose exec web python manage.py demo_clock JOB_ID --before
docker compose exec web python manage.py reminders --once
docker compose exec web python manage.py demo_clock JOB_ID
docker compose exec web python manage.py reminders --once
```

```sh
docker compose exec web python manage.py reminders --once
docker compose exec web python manage.py demo_clock
docker compose exec web python manage.py demo_clock real
docker compose start worker
```

Record the browser/OS notification, its time, and the corresponding job’s provider status at each boundary. Other fixtures may have jobs due during the jump. A provider acceptance is recorded per subscription. The service worker uses one stable notification tag per booking and offset. A network interruption after provider acceptance can require a retry with the same tag. The scheduler clock affects availability and reminders only. Login and OTP expiration continue using real time.

## Configuration and persistence

Copy `.env.example` to `.env` to change `APP_PORT`, `INBOX_PORT`, `CLINIC_TIME_ZONE`, or `VAPID_SUBJECT` before starting. The default is **Asia/Karachi**. PostgreSQL stores instants and Django renders clinic-local dates. Review the [Compose services](compose.yaml), [settings](tracker/settings.py), [schema migrations](clinic/migrations), and [reminder worker](clinic/worker.py).

A clean hosted installation needs a persistent PostgreSQL database with the `pg_trgm` extension available, the web process, a separately supervised worker, HTTPS, and a working SMTP service. Configure the actual environment of both processes. Set `DEMO_MODE=0`, `HTTPS_ONLY=1`, `ALLOWED_HOSTS`, database connection variables, `KEY_DIR`, SMTP host/port/user/password/TLS, a sender, and a reachable VAPID contact. Terminate TLS at a trusted proxy and configure Django's proxy SSL setting for that proxy if it forwards HTTP. Provision the first admin with `python manage.py provision_admin EMAIL "Hospital Admin"`. Keep demo accounts and Mailpit confined to the local demo. Persist all secret files across deploys and retain their access controls. The local Compose file is configured for the classroom.

The recovery helper encrypts a PostgreSQL dump and the deployment key bundle together under a separately held passphrase. It keeps unencrypted backup content in process memory and is sized for classroom datasets. With Python 3.12+ and the dependencies installed on the Docker host, run:

```sh
python scripts/recovery.py backup backups/classroom.ptbak
python scripts/recovery.py verify backups/classroom.ptbak
```

Verification restores to a fresh temporary PostgreSQL database and a separate application process using the recovered keys. It decrypts the clinical records and reports, prints a digest, and removes that temporary database. Compare it to `docker compose exec web python manage.py record_digest`. Keep the encrypted backup and passphrase in separate protected locations. The original classroom volumes survive a normal `docker compose down` and subsequent `up -d`.

## Repeat the browser and recovery evidence

The browser rehearsal creates fictional records. For isolation, set different ports and start a second Compose project. In PowerShell:

```powershell
$env:APP_PORT = "18086"
$env:INBOX_PORT = "18026"
docker compose -p pt-classroom-qa up --build -d
```

In a host-side Python virtual environment install `pip install -r requirements.txt playwright`. The script defaults to an installed Google Chrome. Pass `--channel msedge` for Microsoft Edge. It runs full browser sessions at 1440 and 360 CSS pixels and reads the local Mailpit inbox.

```sh
python scripts/browser_rehearsal.py --base http://localhost:18086 --inbox http://127.0.0.1:18026 --evidence rehearsal
python scripts/restart_drill.py --project pt-classroom-qa --base http://localhost:18086 --output rehearsal/recovery.json
python scripts/health_window.py http://localhost:18086 --output rehearsal/health.json
docker compose -p pt-classroom-qa down
```

On a rerun, use a clean QA seed so there is one rehearsal patient with that display name. See the evidence guide for browser versions, actual results, the phone/device checklist, and open course decisions.


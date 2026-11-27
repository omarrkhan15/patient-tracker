# Changes made to match Milestone 1 exactly

Removed (not in Milestone 1):
- Demo-credential buttons on the login page, the "Demo clinic" badge, and the demo-credential script.
- Admin dashboard statistic cards and the "awaiting assignment" counter, link and filter.
- "Next appointment" column in the doctor's patient list (D2 lists name, ID and last visit date). The list is still sorted by appointment (D1).
- The "Resend code" button on the verification page.
- Side effects of deactivating a doctor and reassigning a patient (patients unassigned, future bookings cancelled, "rebook" notice). A3 now only deactivates the account; A2 only changes the assigned doctor.

Added (stated in Milestone 1 but missing):
- P2 personal details: date of birth, gender, phone number and address, next to full name. They are stored encrypted with the medical history and shown on the patient profile and to the assigned doctor.

Kept on purpose (support a stated story, no extra screen):
- OTP expiry (10 minutes), 5-attempt limit and a 60-second wait between codes.
- Search on the admin Assignments page, needed to find a patient to assign.
- Upcoming checkups list on the patient's Appointments page (shows the booking made in P4).
- Demo seeding (DEMO_MODE) for demonstration accounts and free slots.

Tests: 19 pass and 1 is skipped on SQLite (it needs PostgreSQL).

Vercel support (infrastructure only, see VERCEL_DEPLOY.md):
- Secret keys can come from environment variables instead of files.
- HTTPS proxy header, CSRF trusted origins and PostgreSQL pooling settings.
- `/cron/reminders` endpoint (secret-protected) so an outside scheduler can send the 24-hour and 1-hour reminders.
- `scripts/make_vercel_env.py` to generate the secret values, and `.vercelignore`.

# Response and scale measurements

The slowest of the 48 timed application requests was a **661.7 ms sign-in** on the classroom dataset. At scale the slowest was a **649.0 ms sign-in**. Each of the eight specified operations completed within the two-second target in all three trials at both sizes.

| Operation | Small median, ms | Small worst, ms | Large median, ms | Large worst, ms | Difference in worst, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sign in | 658.4 | 661.7 | 626.3 | 649.0 | -12.7 |
| Profile save | 112.0 | 123.6 | 144.3 | 163.9 | +40.3 |
| Live search | 37.3 | 47.8 | 48.6 | 50.8 | +3.0 |
| Record open | 84.2 | 96.6 | 85.0 | 94.8 | -1.8 |
| Report upload (1 MB) | 172.1 | 211.6 | 188.2 | 192.4 | -19.2 |
| Booking | 183.9 | 207.3 | 218.2 | 225.0 | +17.7 |
| Visit save | 120.0 | 120.1 | 148.0 | 160.1 | +40.0 |
| Usage query | 30.2 | 31.3 | 32.0 | 35.3 | +4.0 |

The large dataset showed higher worst times for profile save, live search, booking, visit save and usage. Visit save rose by 40.0 ms, and profile save by 40.3 ms. Three samples per scenario support a classroom comparison. They do not establish zero slowdown or a production percentile.

## Setup and boundaries

- **Host.** Intel Core i5-9300H at 2.40 GHz, Windows NT 10.0.26300, Docker Desktop Linux containers on WSL2. Python 3.12.16, Django 5.2.19 and PostgreSQL 16. Both runs used the same machine, image, database service and authentication settings.
- **Network and clock.** The Django live HTTP test server and the requests client ran inside the web container, with PostgreSQL on the Compose network. Each measurement began immediately before sending the named HTTP request and ended after reading the entire response, including redirects. The test then checked the saved result. Browser rendering, human input and search debounce were outside these timings. Run date was 25 November 2026 in Asia/Karachi.
- **Small dataset.** Began with 4 patients, 4 visits, 2 bookings, and the three fictional doctors. Every iteration used new sessions and a new token and slot. Authentication used the normal password hasher.
- **Large dataset.** Began with 10,004 patients, 10,007 visits and 2,005 bookings. The first three iterations had added three visits and bookings, followed by the opt-in synthetic seed. Two active doctors split the additional patients equally. The search for `ira` matched the same fixture at both sizes.
- **Actions.** Sign-in includes redirect to the profile. Profile save includes the refreshed summary. Live search ends when the HTML fragment arrives. Record open fetches the first history page. Upload submits a valid 1,000,000-byte JPEG and follows through to the saved list. Booking and visit save include the confirmation page. Usage queries the seeded reporting day and renders counts.
- **Upload transfer component.** Instrumenting the HTTP client’s socket write for the multipart body yielded 2.031 / 1.584 / 1.294 ms on the small run and 0.703 / 1.292 / 1.612 ms at scale. That measures the local socket write, including kernel buffering. The table retains the full HTTP time including validation, encryption, storage, and redirect.
- **Local email.** One SMTP send to Mailpit returned acceptance in 23.3 ms. In the independent Chrome rehearsal, signup click to verification page took 1,581.4 ms. The subsequent two Mailpit API reads took **4,094.8 ms, above two seconds**. The end-to-end automated signup-to-inbox-read observation was 5,676.2 ms. This includes host HTTP lookups and is an additional observation outside the eight application scenarios. A repeat of the same two inbox lookups took 4,109.9 ms through localhost and 34.1 ms through 127.0.0.1. The runbook uses the faster IPv4 loopback address for the inbox. [Paired lookup results](evidence/inbox-timing.json). No external Web Push provider accepted a message during the device probe.
- **Reproduction.** Run `docker compose exec web python manage.py test clinic.benchmark -v 1`. The test creates an independent database and prints all the measurements. Inspect the [benchmark source](../clinic/benchmark.py), [48 raw request timings](evidence/benchmark.json), and [browser observations](evidence/browser.json).


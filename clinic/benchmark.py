"""Opt-in HTTP benchmark in a disposable PostgreSQL test database."""

import io
import http.client
from unittest.mock import patch
import json
import platform
import time
import uuid
import requests
from PIL import Image
from django.test import LiveServerTestCase, override_settings
from django.utils import timezone
from .demo import DEMO_PASSWORD, load_patients, seed
from .models import Booking, Patient, Visit
from .services import free_slots


@override_settings(DEMO_MODE=True)
class ResponseTimes(LiveServerTestCase):
    def test_NFR1_NFR6_http(self):
        start = seed()
        # A deterministic 1 MB JPEG with standards-compliant comment segments.
        buffer = io.BytesIO()
        Image.new("RGB", (800, 600), "white").save(buffer, "JPEG")
        original = buffer.getvalue()
        chunks = []
        left = 1_000_000 - len(original)
        while left:
            size = min(left, 64000)
            chunks.append(b"\xff\xfe" + (size - 2).to_bytes(2, "big") + b"x" * (size - 4))
            left -= size
        upload = original[:-2] + b"".join(chunks) + original[-2:]
        results = {}

        def get(client, path):
            return client.get(self.live_server_url + path, timeout=15)

        def post(client, path, data=None, files=None):
            return client.post(
                self.live_server_url + path,
                data=data,
                files=files,
                headers={"X-CSRFToken": client.cookies["csrftoken"]},
                timeout=15,
            )

        for scale in ("classroom", "scale"):
            if scale == "scale":
                load_patients()
            # Same witnesses and endpoint inputs on both runs; each sample uses a new session.
            timings = {}
            socket_writes = []
            send = http.client.HTTPConnection.send

            def timed_send(conn, data):
                begin = time.perf_counter()
                result = send(conn, data)
                if isinstance(data, (bytes, bytearray)) and len(data) >= len(upload):
                    socket_writes.append(round((time.perf_counter() - begin) * 1000, 3))
                return result
            counts = [Patient.objects.count(), Visit.objects.count(), Booking.objects.count()]

            def measure(label, operation, expected):
                before = time.perf_counter()
                response = operation()
                elapsed = (time.perf_counter() - before) * 1000
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected, response.text)
                timings.setdefault(label, []).append(round(elapsed, 1))
                return response

            for iteration in range(3):
                patient, doctor, admin = [requests.Session() for _ in range(3)]
                for alias, client in [("mira", patient), ("noor", doctor), ("admin", admin)]:
                    get(client, "/login")
                    action = lambda: post(
                        client, "/login", {"email": alias + "@demo.test", "password": DEMO_PASSWORD}
                    )
                    if alias == "mira":
                        measure("Sign in", action, "Edit medical history")
                    else:
                        self.assertEqual(action().status_code, 200)
                measure(
                    "Profile save",
                    lambda: post(
                        patient,
                        "/patient/profile/edit",
                        {"name": "Mira Khan", "medicines": f"Benchmark {scale} {iteration}"},
                    ),
                    "Medical history saved",
                )
                measure(
                    "Live search",
                    lambda: doctor.get(
                        self.live_server_url + "/doctor/patients?q=ira",
                        headers={"X-Fragment": "patients"},
                    ),
                    "PT-1001",
                )
                measure(
                    "Record open", lambda: get(doctor, "/doctor/patients/PT-1001"), "Record history"
                )
                with patch.object(http.client.HTTPConnection, "send", timed_send):
                    measure(
                        "Report upload (1 MB)",
                        lambda: post(
                            patient,
                            "/patient/reports",
                            files={"file": ("Synthetic.jpg", upload, "image/jpeg")},
                        ),
                        "Lab report uploaded",
                    )
                slot = free_slots(Patient.objects.get(code="PT-1001")).first()
                measure(
                    "Booking",
                    lambda: post(patient, f"/patient/appointments/{slot.pk}/confirm"),
                    "Checkup booked",
                )
                measure(
                    "Visit save",
                    lambda: post(
                        doctor,
                        "/doctor/patients/PT-1001/add-visit",
                        {
                            "date": timezone.localdate(),
                            "token": str(uuid.uuid4()),
                            "notes": "Synthetic timed visit",
                            "diagnosis": "Benchmark",
                            "prescription": "None prescribed",
                        },
                    ),
                    "Visit saved",
                )
                measure(
                    "Usage query",
                    lambda: get(admin, f"/admin/usage?start={start}&end={start}"),
                    "Daily saved visits",
                )
                for client in (patient, doctor, admin):
                    client.close()
            self.assertEqual(len(socket_writes), 3)
            results[scale] = {
                "upload_body_socket_write_ms": socket_writes,
                "starting_counts_patients_visits_bookings": counts,
                "milliseconds": timings,
            }
        print(
            "BENCHMARK "
            + json.dumps(
                {
                    "platform": platform.platform(),
                    "python": platform.python_version(),
                    "runs": results,
                }
            ),
            flush=True,
        )

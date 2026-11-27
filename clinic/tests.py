import io
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import Mock
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image
from .demo import DEMO_PASSWORD, sample_pdf, seed
from .models import (
    Account,
    Booking,
    Delivery,
    Doctor,
    History,
    Job,
    Patient,
    Pending,
    Receipt,
    Report,
    Slot,
    Subscription,
    Visit,
    encode,
    unseal,
)
from .services import assign, book, clinic_now, deactivate, free_slots
from .worker import dispatch_one
from .models import DemoState

FAST = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(DEMO_MODE=True, PASSWORD_HASHERS=FAST)
class Stories(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.start = seed()

    def setUp(self):
        self.mira = Patient.objects.get(code="PT-1001")
        self.noor = self.mira.doctor
        self.sami = Doctor.objects.get(account__email="sami@demo.test")
        self.record = "/doctor/patients/PT-1001"
        self.report = Report.objects.get(patient=self.mira)
        self.file = f"/records/PT-1001/reports/{self.report.pk}"

    def user(self, alias):
        self.client.force_login(Account.objects.get(email=alias + "@demo.test"))

    def test_P1_email_verification(self):
        credentials = {"email": "New@Example.org", "password": "Local-Demo-1234"}
        self.client.post("/signup", credentials)
        self.assertFalse(Account.objects.filter(email="new@example.org").exists())
        self.assertContains(self.client.post("/login", credentials), "incorrect")
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]
        self.assertTrue(check_password(code, Pending.objects.get().code_hash))
        self.assertContains(
            self.client.post("/verify", {"code": "111111" if code != "111111" else "222222"}),
            "Incorrect verification code",
        )
        self.assertRedirects(self.client.post("/verify", {"code": code}), "/patient/profile/edit")
        patient = Patient.objects.get(account__email="new@example.org")
        self.assertTrue(patient.code.startswith("PT-"))
        self.assertFalse(Pending.objects.exists())
        self.client.post("/logout")
        self.assertContains(
            self.client.post("/login", {**credentials, "password": "invalid"}), "incorrect"
        )
        self.assertRedirects(self.client.post("/login", credentials), "/patient/profile")
        self.assertEqual(self.client.post("/verify", {"code": code}).status_code, 302)

    def test_P1_attempt_limit_and_expiry(self):
        self.client.post("/signup", {"email": "p@test.org", "password": "DemoPassword123"})
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]
        for _ in range(5):
            self.client.post("/verify", {"code": "000001" if code != "000001" else "000002"})
        self.assertContains(self.client.post("/verify", {"code": code}), "locked")
        Pending.objects.update(attempts=0, expires=timezone.now() - timedelta(seconds=1))
        self.assertContains(self.client.post("/verify", {"code": code}), "expired")

    def test_P2_versioned_profile(self):
        self.user("mira")
        for medicine in ("First synthetic entry", "Revised synthetic entry"):
            self.client.post(
                "/patient/profile/edit",
                {
                    "name": "Mira Revised",
                    "date_of_birth": "1990-05-17",
                    "gender": "Female",
                    "phone": "0300-1234567",
                    "address": "12 Example Street",
                    "allergies": "None reported",
                    "illnesses": "",
                    "medicines": medicine,
                },
            )
        self.client.logout()
        self.client.post("/login", {"email": "mira@demo.test", "password": DEMO_PASSWORD})
        resp = self.client.get("/patient/profile")
        for term in (
            "Mira Revised",
            "1990-05-17",
            "0300-1234567",
            "12 Example Street",
            "Revised synthetic entry",
            "Not provided",
            "None reported",
            "PT-1001",
        ):
            self.assertContains(resp, term)
        self.user("noor")
        item = History.objects.filter(patient=self.mira).first()
        self.assertContains(
            self.client.get(self.record + f"/history/{item.pk}"), "Revised synthetic entry"
        )

    def test_P3_report_content_and_boundaries(self):
        self.user("mira")
        buffer = io.BytesIO()
        Image.new("RGB", (16, 16), "white").save(buffer, "JPEG")
        jpg = buffer.getvalue()
        # Insert legal JPEG comment segments before the final end marker.
        remaining = 10_000_000 - len(jpg)
        chunks = []
        while remaining:
            length = min(65000, remaining)
            chunks.append(b"\xff\xfe" + (length - 2).to_bytes(2, "big") + b"x" * (length - 4))
            remaining -= length
        full = jpg[:-2] + b"".join(chunks) + jpg[-2:]
        for name, data in [("result.jpg", full), ("result.pdf", sample_pdf())]:
            response = self.client.post(
                "/patient/reports", {"file": SimpleUploadedFile(name, data)}
            )
            self.assertEqual(response.status_code, 302)
            item = Report.objects.filter(patient=self.mira).first()
            self.assertEqual(item.size, len(data))
            self.user("noor")
            self.assertEqual(
                b"".join(self.client.get(f"/records/PT-1001/reports/{item.pk}").streaming_content),
                data,
            )
            self.user("mira")
        count = Report.objects.count()
        for data, message in [
            (full + b"x", "exceeds 10 MB"),
            (b"this is not a PDF", "readable JPEG"),
            (b"%PDF-1.4 broken %%EOF", "readable JPEG"),
        ]:
            self.assertContains(
                self.client.post(
                    "/patient/reports", {"file": SimpleUploadedFile("fake.pdf", data)}
                ),
                message,
            )
        self.assertEqual(Report.objects.count(), count)

    def test_P4_free_slot_booking(self):
        self.user("mira")
        available = list(free_slots(self.mira))
        self.assertTrue(all(s.start > clinic_now() and s.doctor == self.noor for s in available))
        self.assertFalse(
            set(s.pk for s in available) & set(Booking.objects.values_list("slot_id", flat=True))
        )
        slot = available[-1]
        url = f"/patient/appointments/{slot.pk}/confirm"
        self.assertContains(self.client.get(url), "Review checkup")
        self.assertContains(self.client.post(url, follow=True), "Checkup booked")
        self.assertContains(self.client.post(url, follow=True), "no longer available")
        self.assertFalse(
            free_slots(Patient.objects.get(code="PT-1002")).filter(pk=slot.pk).exists()
        )
        self.assertEqual(Job.objects.filter(booking__slot=slot).count(), 2)
        for bad in [
            Slot.objects.filter(doctor=self.sami).first(),
            Slot.objects.filter(start__lt=clinic_now()).first(),
        ]:
            with self.assertRaises(ValidationError):
                book(self.mira, bad.pk)

    def test_P5_order_and_detail(self):
        self.user("mira")
        res = self.client.get("/patient/visits")
        self.assertLess(
            res.content.index(b"Follow-up review"), res.content.index(b"Initial consultation")
        )
        old = Visit.objects.filter(patient=self.mira).last()
        response = self.client.get(f"/records/PT-1001/visits/{old.pk}")
        for value in [*old.data.values(), "Dr Noor", str(old.at.year)]:
            self.assertContains(response, value)
        self.user("leena")
        self.assertContains(self.client.get("/patient/visits"), "No visits recorded yet")

    def test_D1_assigned_list_order(self):
        self.user("noor")
        res = self.client.get("/doctor/patients")
        self.assertEqual([p.code for p in res.context["page"]], ["PT-1001", "PT-1002", "PT-1003"])
        self.assertNotContains(res, "Omar Aziz")
        self.assertNotContains(res, "Next appointment")
        self.assertContains(res, "No past visit")

    def test_D2_live_search_and_historical_tabs(self):
        self.user("noor")
        for text in ("iRa", "-1001"):
            res = self.client.get("/doctor/patients", {"q": text}, HTTP_X_FRAGMENT="patients")
            for v in ("Mira Khan", "PT-1001", "Last visit"):
                self.assertContains(res, v)
            self.assertNotContains(res, "Ayaan")
        self.assertContains(self.client.get("/doctor/patients", {"q": "Omar"}), "No matching")
        for tab, terms in [
            ("history", ["Initial consultation"]),
            ("reports", ["Baseline lab report.pdf"]),
            (
                "medicines",
                ["Fictional medicine A", "Fictional medicine B", "Fictional prescription A"],
            ),
        ]:
            res = self.client.get(self.record, {"tab": tab})
            for value in terms:
                self.assertContains(res, value)
        for i in range(21):
            History.objects.create(patient=self.mira, payload=encode({"medicines": str(i)}))
        self.assertContains(
            self.client.get(self.record, {"tab": "medicines", "page": 2}), "Fictional medicine A"
        )

    def test_D3_receipts_are_per_item_version_and_doctor(self):
        self.user("noor")
        item = History.objects.filter(patient=self.mira).first()
        self.client.get(self.record)
        self.client.get(self.record, {"tab": "reports"})
        self.assertFalse(Receipt.objects.exists())
        self.assertEqual(b"".join(self.client.get(self.file).streaming_content), sample_pdf())
        self.assertTrue(Receipt.objects.filter(doctor=self.noor, report=self.report).exists())
        self.assertNotContains(self.client.get(self.record, {"tab": "reports"}), ">New</span>")
        self.assertContains(self.client.get(self.record), ">New</span>")
        self.client.get(self.record + f"/history/{item.pk}")
        self.user("mira")
        self.client.post("/patient/profile/edit", {"name": "Mira Khan", "medicines": "Revision"})
        new = History.objects.filter(patient=self.mira).first()
        self.assertNotEqual(new.pk, item.pk)
        self.assertFalse(Receipt.objects.filter(history=new).exists())
        self.user("noor")
        self.assertContains(self.client.get(self.record), ">New</span>")
        assign(self.mira, self.sami)
        self.user("sami")
        self.assertContains(self.client.get(self.record, {"tab": "reports"}), ">New</span>")

    def test_D4_save_once_and_patient_handoff(self):
        self.user("noor")
        data = {
            "token": uuid.uuid4(),
            "date": timezone.localdate(),
            "diagnosis": "Fictional review",
            "notes": "Matched note 476",
            "prescription": "None prescribed",
        }
        url = self.record + "/add-visit"
        first = self.client.post(url, data)
        again = self.client.post(url, data)
        self.assertEqual(first.url, again.url)
        self.assertEqual(Visit.objects.filter(token=data["token"]).count(), 1)
        self.assertContains(self.client.get(self.record), "Fictional review")
        for alias in ("noor", "mira"):
            self.user(alias)
            res = self.client.get(first.url)
            for term in ("Matched note 476", "None prescribed", "Dr Noor", "Fictional review"):
                self.assertContains(res, term)

    def test_A1_admin_verified_doctor(self):
        self.client.post(
            "/signup", {"email": "fake@demo.test", "password": DEMO_PASSWORD, "role": "doctor"}
        )
        self.assertFalse(Account.objects.filter(email="fake@demo.test").exists())
        self.user("admin")
        data = {"name": "Dr Elm", "email": "elm@example.org", "registration": "REG-900"}
        self.assertContains(self.client.post("/admin/doctors/create", data), "required")
        self.client.post("/admin/doctors/create", {**data, "verified": "on"})
        password = re.search(r"password ([\w-]+)", mail.outbox[-1].body)[1]
        self.client.logout()
        self.assertRedirects(
            self.client.post("/login", {"email": "elm@example.org", "password": password}),
            "/doctor/patients",
        )

    def test_A2_assignment_and_direct_file_access(self):
        self.user("sami")
        self.assertEqual(self.client.get(self.record).status_code, 404)
        self.assertEqual(self.client.get(self.file).status_code, 404)
        self.user("noor")
        self.assertEqual(self.client.get(self.record).status_code, 200)
        self.assertEqual(b"".join(self.client.get(self.file).streaming_content), sample_pdf())
        self.user("admin")
        self.client.post("/admin/assignments/PT-1001", {"doctor": self.sami.pk})
        self.user("noor")
        self.assertEqual(self.client.get(self.file).status_code, 404)
        self.assertEqual(self.client.get(self.record).status_code, 404)
        self.user("sami")
        self.assertEqual(self.client.get(self.record).status_code, 200)
        self.assertEqual(self.client.get(self.file).status_code, 200)

    def test_A3_deactivation_revokes_open_session(self):
        spare = Doctor.objects.get(account__email="spare@demo.test")
        visit = Visit.objects.create(
            patient=self.mira,
            doctor=spare,
            at=timezone.now(),
            payload=encode(
                {
                    "notes": "Archive",
                    "diagnosis": "Earlier visit",
                    "prescription": "None prescribed",
                }
            ),
        )
        self.user("spare")
        manager = Client()
        manager.force_login(Account.objects.get(role="admin"))
        manager.post(f"/admin/doctors/{spare.pk}/deactivate", {"confirm": spare.pk})
        self.assertRedirects(self.client.get("/doctor/patients"), "/login")
        self.assertContains(
            self.client.post("/login", {"email": spare.account.email, "password": DEMO_PASSWORD}),
            "deactivated",
        )
        self.user("mira")
        self.assertContains(self.client.get(f"/records/PT-1001/visits/{visit.pk}"), "Dr Rana")
        manager.post(f"/admin/assignments/PT-1001", {"doctor": self.sami.pk})
        self.assertEqual(Patient.objects.get(code="PT-1001").doctor, self.sami)

    def test_A4_inclusive_local_counts(self):
        self.user("admin")
        end = self.start + timedelta(days=2)
        response = self.client.get("/admin/usage", {"start": self.start, "end": end})
        self.assertEqual(response.context["total"], 3)
        self.assertEqual([n for _, n in response.context["page"]], [1, 0, 2])
        middle = self.start + timedelta(days=1)
        response = self.client.get("/admin/usage", {"start": middle, "end": middle})
        self.assertEqual(response.context["total"], 1)
        self.assertEqual(response.context["page"][0][1], 0)
        self.assertContains(
            self.client.get("/admin/usage", {"start": end, "end": self.start}), "on or after"
        )

    def test_A5_workspace_and_public_role(self):
        self.assertRedirects(
            self.client.post("/login", {"email": "admin@demo.test", "password": DEMO_PASSWORD}),
            "/admin/overview",
        )
        for alias in ("mira", "noor"):
            self.user(alias)
            self.assertEqual(self.client.get("/admin/overview").status_code, 403)
        self.client.logout()
        self.client.post(
            "/signup", {"email": "try@demo.test", "password": DEMO_PASSWORD, "role": "admin"}
        )
        self.client.post("/verify", {"code": re.search(r"\b\d{6}\b", mail.outbox[-1].body)[0]})
        self.assertEqual(Account.objects.get(email="try@demo.test").role, "patient")

    def test_P6_boundary_delivery_per_subscription(self):
        booking = Booking.objects.filter(patient=self.mira).first()
        jobs = list(Job.objects.filter(booking=booking).order_by("due"))
        Job.objects.exclude(booking=booking).delete()
        for i in range(2):
            Subscription.objects.create(
                patient=self.mira, fingerprint=str(i), payload=encode({"endpoint": "mock"})
            )
        sender = Mock(return_value=SimpleNamespace(status_code=201))
        for n, job in enumerate(jobs, 1):
            DemoState.objects.update(clock=job.due - timedelta(seconds=1))
            self.assertFalse(dispatch_one(sender))
            DemoState.objects.update(clock=job.due)
            self.assertTrue(dispatch_one(sender))
            self.assertFalse(dispatch_one(sender))
            self.assertEqual(sender.call_count, n * 2)
            self.assertEqual(Delivery.objects.filter(job=job, status="accepted").count(), 2)
        self.assertEqual([job.hours for job in jobs], [24, 1])

    def test_P6_retry_expiry_and_skip_elapsed_offsets(self):
        slot = Slot.objects.create(
            doctor=self.noor,
            start=timezone.now() + timedelta(hours=4),
            end=timezone.now() + timedelta(hours=5),
        )
        booking = book(self.mira, slot.pk)
        job = Job.objects.get(booking=booking)
        self.assertEqual(job.hours, 1)
        Job.objects.exclude(pk=job.pk).delete()
        DemoState.objects.update(clock=job.due)
        for i in range(3):
            Subscription.objects.create(
                patient=self.mira, fingerprint=str(i), payload=encode({"endpoint": str(i)})
            )

        class ProviderError(Exception):
            def __init__(self, code):
                self.response = SimpleNamespace(status_code=code)

        def provider(**kw):
            idx = kw["subscription_info"]["endpoint"]
            if idx in ("1", "2"):
                raise ProviderError(410 if idx == "1" else 503)
            return SimpleNamespace(status_code=201)

        dispatch_one(provider)
        job.refresh_from_db()
        self.assertEqual(job.status, "retry")
        self.assertFalse(Subscription.objects.get(fingerprint="1").active)
        DemoState.objects.update(clock=job.next_attempt)
        dispatch_one(lambda **kw: SimpleNamespace(status_code=201))
        self.assertEqual(sorted(Delivery.objects.values_list("attempts", flat=True)), [1, 1, 2])

    def test_NFR2_ciphertext_and_role_denials(self):
        self.assertNotIn(b"Fictional", bytes(History.objects.first().payload))
        self.assertNotIn(b"%PDF", bytes(self.report.content))
        self.assertEqual(unseal(self.report.content), sample_pdf())
        for alias in ("admin", "omar", "sami"):
            self.user(alias)
            for url in (self.record, self.file):
                res = self.client.get(url)
                self.assertIn(res.status_code, (403, 404))
                self.assertNotIn(b"%PDF", res.content)
        self.user("noor")
        deactivate(self.noor)
        self.assertEqual(self.client.get(self.file).status_code, 302)

    def test_NFR2_csrf_required_for_writes(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.mira.account)
        self.assertEqual(client.post("/patient/profile/edit", {"name": "Blocked"}).status_code, 403)


@skipUnless(connection.vendor == "postgresql", "Concurrent row-lock acceptance requires PostgreSQL")
@override_settings(DEMO_MODE=True, PASSWORD_HASHERS=FAST)
class BookingRace(TransactionTestCase):
    def test_P4_concurrent_last_slot(self):
        seed()
        patients = list(Patient.objects.filter(code__in=["PT-1001", "PT-1002"]))
        slot = free_slots(patients[0]).last()
        ready = Barrier(2)

        def book_one(patient):
            close_old_connections()
            try:
                ready.wait(timeout=5)
                book(patient, slot.pk)
                return True
            except ValidationError:
                return False
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(book_one, patients))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(Booking.objects.filter(slot=slot, status="booked").count(), 1)

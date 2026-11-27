from datetime import timedelta
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from .models import (
    Account,
    Booking,
    DemoState,
    Doctor,
    History,
    Patient,
    Report,
    Slot,
    Visit,
    encode,
    seal,
)
from .services import book, local_time

DEMO_PASSWORD = "ClinicDemo!2026"


def sample_pdf():
    # A small self-contained, readable one-page PDF. Offsets are computed in bytes.
    lines = [
        "BT /F1 23 Tf 54 735 Td (Patient Tracker) Tj 0 -44 Td /F1 15 Tf (Fictional lab report) Tj",
        "0 -35 Td /F1 11 Tf (Sample collection completed. For classroom demonstration only.) Tj ET",
    ]
    stream = "\n".join(lines).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 6\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return bytes(data)


def seed():
    today = timezone.localdate()
    start = today - timedelta(days=10)
    DemoState.objects.create(range_start=start)
    password = make_password(DEMO_PASSWORD)

    def user(alias, name, role):
        return Account.objects.create(
            email=alias + "@demo.test", name=name, role=role, password=password
        )

    user("admin", "Hospital Admin", "admin")
    doctors = [
        Doctor.objects.create(account=user(alias, name, "doctor"), registration=ref)
        for alias, name, ref in [
            ("noor", "Dr Noor", "REG-4108"),
            ("sami", "Dr Sami", "REG-4226"),
            ("spare", "Dr Rana", "REG-4381"),
        ]
    ]
    patients = []
    for i, (alias, name, di, day) in enumerate(
        [
            ("mira", "Mira Khan", 0, start - timedelta(days=580)),
            ("ayaan", "Ayaan Ali", 0, start),
            ("leena", "Leena Shah", 0, start),
            ("omar", "Omar Aziz", 1, start + timedelta(days=1)),
        ]
    ):
        patients.append(
            Patient.objects.create(
                account=user(alias, name, "patient"),
                code=f"PT-{1001 + i}",
                doctor=doctors[di],
                registered=local_time(day, 8),
            )
        )
    mira = patients[0]
    for age, med in [(500, "Fictional medicine A"), (14, "Fictional medicine B")]:
        History.objects.create(
            patient=mira,
            at=local_time(today - timedelta(days=age), 10),
            payload=encode(
                {
                    "name": "Mira Khan",
                    "allergies": "None reported",
                    "illnesses": "Seasonal allergies",
                    "medicines": med,
                }
            ),
        )
    pdf = sample_pdf()
    Report.objects.create(
        patient=mira,
        name_cipher=seal(b"Baseline lab report.pdf"),
        content=seal(pdf),
        size=len(pdf),
        mime="application/pdf",
        at=local_time(today - timedelta(days=480), 11),
    )
    for p, day, dx, rx in [
        (mira, start - timedelta(days=470), "Initial consultation", "Fictional prescription A"),
        (mira, start, "Routine review", "None prescribed"),
        (mira, start + timedelta(days=2), "Follow-up review", "Fictional prescription B"),
        (patients[1], start + timedelta(days=2), "Annual checkup", "None prescribed"),
    ]:
        Visit.objects.create(
            patient=p,
            doctor=doctors[0],
            at=local_time(day, 12),
            payload=encode(
                {
                    "diagnosis": dx,
                    "notes": "Fictional visit. Reviewed the submitted history.",
                    "prescription": rx,
                }
            ),
        )
    for doctor in doctors[:2]:
        for offset in [-1, 1, 2, 3, 5, 7]:
            for hour in [9, 11, 14]:
                at = local_time(today + timedelta(days=offset), hour)
                Slot.objects.create(doctor=doctor, start=at, end=at + timedelta(minutes=30))
    for p, hour in [(mira, 9), (patients[1], 11)]:
        book(
            p,
            Slot.objects.get(
                doctor=doctors[0], start=local_time(today + timedelta(days=2), hour)
            ).pk,
        )
    return start


def load_patients(count=10000):
    doctors = list(Doctor.objects.order_by("pk")[:2])
    now = timezone.now()
    # These accounts cannot log in. The small seed provides all interactive roles.
    for base in range(0, count, 500):
        ids = range(base, min(base + 500, count))
        accounts = Account.objects.bulk_create(
            [
                Account(
                    email=f"scale{i}@load.invalid",
                    name=f"Sample patient {i:05}",
                    role="patient",
                    password="!",
                )
                for i in ids
            ]
        )
        pts = Patient.objects.bulk_create(
            [
                Patient(
                    account=a,
                    code=f"LOAD-{i:05}",
                    doctor=doctors[i % 2],
                    registered=now - timedelta(days=90),
                )
                for i, a in zip(ids, accounts)
            ]
        )
        Visit.objects.bulk_create(
            [
                Visit(
                    patient=p,
                    doctor=doctors[i % 2],
                    at=now - timedelta(days=i % 38 + 15),
                    payload=encode(
                        {
                            "notes": "Synthetic visit",
                            "diagnosis": "Demo review",
                            "prescription": "None prescribed",
                        }
                    ),
                )
                for i, p in zip(ids, pts)
            ]
        )
        scheduled = [(i, p) for i, p in zip(ids, pts) if i % 5 == 0]
        slots = []
        for i, p in scheduled:
            at = local_time(timezone.localdate() + timedelta(days=30)) + timedelta(minutes=30 * i)
            slots.append(Slot(doctor=doctors[i % 2], start=at, end=at + timedelta(minutes=30)))
        slots = Slot.objects.bulk_create(slots)
        Booking.objects.bulk_create(
            [Booking(patient=p, slot=s) for (_, p), s in zip(scheduled, slots)]
        )

from datetime import datetime, time, timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone
from .models import Booking, DemoState, Doctor, Job, Patient, Slot


def clinic_now():
    if settings.DEMO_MODE:
        clock = DemoState.objects.values_list("clock", flat=True).first()
        if clock:
            return clock
    return timezone.now()


def local_time(day, hour=0):
    return timezone.make_aware(datetime.combine(day, time(hour)))


def assignment_guard(exclusive=False):
    # Normal bookings can run in parallel. Assignment changes exclude allocations.
    if connection.vendor == "postgresql":
        sql = (
            "SELECT pg_advisory_xact_lock(721620)"
            if exclusive
            else "SELECT pg_advisory_xact_lock_shared(721620)"
        )
        with connection.cursor() as cur:
            cur.execute(sql)


@transaction.atomic
def assign(patient, doctor):
    assignment_guard(True)
    current = Patient.objects.get(pk=patient.pk)
    if not Doctor.objects.filter(pk=doctor.pk, account__is_active=True).exists():
        raise ValidationError("This doctor is no longer active.")
    if current.doctor_id != doctor.pk:
        current.doctor = doctor
        current.save(update_fields=["doctor"])


@transaction.atomic
def deactivate(doctor):
    assignment_guard(True)
    doctor.account.is_active = False
    doctor.account.save(update_fields=["is_active"])


@transaction.atomic
def book(patient, slot_id):
    assignment_guard()
    patient = Patient.objects.select_for_update().get(pk=patient.pk)
    slot = (
        Slot.objects.select_for_update(of=("self",))
        .filter(pk=slot_id, doctor_id=patient.doctor_id, doctor__account__is_active=True)
        .first()
    )
    now = clinic_now()
    if not slot or slot.start <= now or Booking.objects.filter(slot=slot, status="booked").exists():
        raise ValidationError("This time is no longer available. Choose another slot.")
    booking = Booking.objects.create(patient=patient, slot=slot)
    for hours in (24, 1):
        due = slot.start - timedelta(hours=hours)
        if due >= now:
            Job.objects.create(booking=booking, hours=hours, due=due, next_attempt=due)
    return booking


def free_slots(patient):
    taken = Booking.objects.filter(status="booked").values("slot_id")
    return Slot.objects.filter(
        doctor_id=patient.doctor_id, doctor__account__is_active=True, start__gt=clinic_now()
    ).exclude(pk__in=taken)


def top_up_slots(only_if_needed=False):
    """Create the demo's future free slots (days 1, 2, 3, 5, 7 at 09:00, 11:00, 14:00). Existing slots and bookings are untouched."""
    if not settings.DEMO_MODE or not DemoState.objects.exists():
        return None
    doctors = Doctor.objects.filter(account__is_active=True)
    if only_if_needed:
        last = local_time(timezone.localdate() + timedelta(days=7), 9)
        covered = Slot.objects.filter(start=last).values("doctor")
        if not doctors.exclude(pk__in=covered).exists():
            return 0
    count = 0
    for doctor in doctors:
        for offset in (1, 2, 3, 5, 7):
            for hour in (9, 11, 14):
                at = local_time(timezone.localdate() + timedelta(days=offset), hour)
                _, created = Slot.objects.get_or_create(
                    doctor=doctor, start=at, defaults={"end": at + timedelta(minutes=30)}
                )
                count += int(created)
    return count

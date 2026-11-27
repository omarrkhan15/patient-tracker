import json
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from pywebpush import webpush
from .models import Delivery, Job, Subscription
from .services import assignment_guard, clinic_now


@transaction.atomic
def dispatch_one(sender=webpush):
    assignment_guard()
    now = clinic_now()
    job = (
        Job.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(status__in=["pending", "retry"], next_attempt__lte=now)
        .order_by("next_attempt", "pk")
        .first()
    )
    if not job:
        return False
    booking = job.booking
    slot = booking.slot
    if (
        booking.status != "booked"
        or booking.patient.doctor_id != slot.doctor_id
        or not slot.doctor.account.is_active
        or slot.start <= now
    ):
        job.status = "cancelled"
    else:
        tag = f"checkup-{booking.pk}-{job.hours}h"
        notice = json.dumps(
            {
                "title": "Checkup reminder",
                "body": f"Your scheduled checkup is in {job.hours} hour"
                + ("s." if job.hours > 1 else "."),
                "tag": tag,
            }
        )
        subs = Subscription.objects.filter(patient_id=booking.patient_id, active=True)
        job.delivery_set.filter(status__in=["waiting", "retry"]).exclude(
            subscription__in=subs
        ).update(status="retired")
        for sub in subs:
            delivery, _ = Delivery.objects.get_or_create(job=job, subscription=sub)
            if delivery.status in ("accepted", "expired", "failed"):
                continue
            delivery.attempts += 1
            try:
                response = sender(
                    subscription_info=sub.data,
                    data=notice,
                    vapid_private_key=str(settings.KEY_DIR / "push.pem"),
                    vapid_claims={"sub": settings.VAPID_SUBJECT},
                    ttl=min(3600, max(1, int((slot.start - now).total_seconds()))),
                    timeout=6,
                )
                delivery.provider_code = response.status_code
                delivery.status = "accepted"
                delivery.accepted_at = now
            except Exception as exc:
                result = getattr(exc, "response", None)
                code = getattr(result, "status_code", None)
                delivery.provider_code = code
                if code in (404, 410):
                    sub.active = False
                    sub.save(update_fields=["active"])
                    delivery.status = "expired"
                elif delivery.attempts >= 4 or (
                    code is not None and 400 <= code < 500 and code not in (408, 429)
                ):
                    delivery.status = "failed"
                else:
                    delivery.status = "retry"
            delivery.save()
        outcomes = list(job.delivery_set.values_list("status", "attempts"))
        retries = [n for status, n in outcomes if status == "retry"]
        if retries:
            job.status = "retry"
            job.next_attempt = now + timedelta(seconds=30 * 2 ** (max(retries) - 1))
        elif not outcomes:
            job.status = "no_subscription"
        elif any(status != "accepted" for status, _ in outcomes):
            job.status = (
                "partial" if any(status == "accepted" for status, _ in outcomes) else "undelivered"
            )
        else:
            job.status = "accepted"
    job.save(update_fields=["status", "next_attempt"])
    return True

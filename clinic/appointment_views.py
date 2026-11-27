import base64
import hashlib
import json
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from .access import role
from .models import Booking, Subscription, encode
from .record_views import page
from .services import book, clinic_now, free_slots


@role("patient")
def appointments(request):
    patient = request.user.patient
    future = (
        Booking.objects.filter(patient=patient, status="booked", slot__start__gt=clinic_now())
        .select_related("slot__doctor__account")
        .order_by("slot__start")
    )
    return render(
        request,
        "appointments.html",
        {
            "title": "Appointments",
            "patient": patient,
            "bookings": future,
            "page": page(request, free_slots(patient), 24),
            "vapid": (settings.KEY_DIR / "push.public").read_text().strip(),
        },
    )


@role("patient")
def confirm_booking(request, pk):
    patient = request.user.patient
    if request.method == "POST":
        try:
            booked = book(patient, pk)
            messages.success(
                request, "Checkup booked with " + booked.slot.doctor.account.name + "."
            )
        except ValidationError as error:
            messages.error(request, error.messages[0])
        return redirect("/patient/appointments")
    slot = free_slots(patient).filter(pk=pk).first()
    if not slot:
        messages.error(request, "This time is no longer available. Choose another slot.")
        return redirect("/patient/appointments")
    return render(
        request,
        "confirm.html",
        {
            "title": "Review checkup",
            "target": patient.doctor.account.name,
            "slot": slot,
            "button": "Confirm booking",
            "back": "/patient/appointments",
        },
    )


# Only HTTPS endpoints operated by browser push providers. Never accept arbitrary webhook URLs.
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "push.apple.com",
    "notify.windows.com",
    "push.microsoft.com",
)


def decode_key(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


@role("patient")
@require_POST
def subscribe(request):
    try:
        data = json.loads(request.body)
        endpoint = data["endpoint"]
        url = urlsplit(endpoint)
        if (
            len(endpoint) > 4096
            or url.scheme != "https"
            or url.username
            or url.password
            or url.port not in (None, 443)
            or not any(
                url.hostname == h or (url.hostname or "").endswith("." + h) for h in PUSH_HOSTS
            )
        ):
            raise ValueError
        keys = data["keys"]
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), decode_key(keys["p256dh"]))
        if len(decode_key(keys["auth"])) != 16:
            raise ValueError
        clean = {"endpoint": endpoint, "keys": {"auth": keys["auth"], "p256dh": keys["p256dh"]}}
    except (TypeError, ValueError, KeyError, AttributeError, UnicodeError):
        return JsonResponse({"error": "Unsupported browser push subscription."}, status=400)
    Subscription.objects.update_or_create(
        fingerprint=hashlib.sha256(endpoint.encode()).hexdigest(),
        defaults={"patient": request.user.patient, "active": True, "payload": encode(clean)},
    )
    return JsonResponse({"enabled": True})


@role("patient")
@require_POST
def subscription_status(request):
    try:
        endpoint = json.loads(request.body)["endpoint"]
        stamp = hashlib.sha256(endpoint.encode()).hexdigest()
    except (ValueError, KeyError, AttributeError, TypeError):
        return JsonResponse({"enabled": False})
    return JsonResponse(
        {
            "enabled": Subscription.objects.filter(
                patient=request.user.patient, active=True, fingerprint=stamp
            ).exists()
        }
    )

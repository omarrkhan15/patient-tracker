import secrets
import time
from pathlib import Path
from django.conf import settings
from django.db import connection
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import path
from clinic import (
    auth_views as auth,
    record_views as rec,
    admin_views as admin,
    appointment_views as appt,
)


def health(request):
    with connection.cursor() as cur:
        cur.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


def cron_reminders(request):
    """Lets an external scheduler (instead of the worker process) send due reminders."""
    sent = request.headers.get("Authorization", "")
    if not settings.CRON_SECRET or not secrets.compare_digest(
        sent.encode(), f"Bearer {settings.CRON_SECRET}".encode()
    ):
        raise Http404
    from clinic.worker import dispatch_one

    from clinic.services import top_up_slots

    count, stop = 0, time.monotonic() + 8
    while time.monotonic() < stop and dispatch_one():
        count += 1
    slots = top_up_slots(only_if_needed=True)  # keeps the demo's free slots current
    return JsonResponse({"processed": count, "new_slots": slots or 0})


def sw(request):
    response = HttpResponse(
        (Path(__file__).resolve().parent.parent / "clinic/static/clinic/sw.js").read_bytes(),
        content_type="application/javascript",
    )
    response["Cache-Control"] = "no-cache"
    return response


urlpatterns = [
    path("", auth.entry),
    path("login", auth.login),
    path("logout", auth.logout),
    path("signup", auth.signup),
    path("verify", auth.verify),
    path("patient/profile", rec.profile),
    path("patient/profile/edit", rec.edit_profile),
    path("patient/reports", rec.reports),
    path("patient/visits", rec.visits),
    path("patient/appointments", appt.appointments),
    path("patient/appointments/<int:pk>/confirm", appt.confirm_booking),
    path("patient/reminders/enable", appt.subscribe),
    path("patient/reminders/status", appt.subscription_status),
    path("doctor/patients", rec.patients),
    path("doctor/appointments", rec.doctor_appointments),
    path("doctor/patients/<str:code>", rec.record),
    path("doctor/patients/<str:code>/history/<int:pk>", rec.history_detail),
    path("doctor/patients/<str:code>/add-visit", rec.add_visit),
    path("records/<str:code>/reports/<int:pk>", rec.file),
    path("records/<str:code>/visits/<int:pk>", rec.visit_detail),
    path("admin/overview", admin.overview),
    path("admin/doctors", admin.doctors),
    path("admin/doctors/create", admin.create_doctor),
    path("admin/doctors/<int:pk>/deactivate", admin.deactivate_doctor),
    path("admin/assignments", admin.assignments),
    path("admin/assignments/<str:code>", admin.assignment),
    path("admin/usage", admin.usage),
    path("sw.js", sw),
    path("cron/reminders", cron_reminders),
    path("health", health),
]


def denied(request, exception):
    return render(
        request,
        "error.html",
        {
            "title": "Access denied",
            "description": "Your account does not have access to this workspace.",
        },
        status=403,
    )


def missing(request, exception):
    return render(
        request,
        "error.html",
        {
            "title": "Record unavailable",
            "description": "This page is unavailable for your account.",
        },
        status=404,
    )


handler403 = denied
handler404 = missing

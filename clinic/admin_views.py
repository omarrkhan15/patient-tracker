import secrets
from datetime import timedelta
from smtplib import SMTPException
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q, Count
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .access import role
from .forms import DoctorForm, Assignment, UsageForm
from .models import Account, DemoState, Doctor, Patient, Visit
from .record_views import page
from .services import assign, deactivate, local_time


@role("admin")
def overview(request):
    return render(
        request,
        "overview.html",
        {"title": "Admin dashboard"},
    )


@role("admin")
def doctors(request):
    return render(
        request,
        "doctors.html",
        {
            "title": "Doctors",
            "page": page(
                request, Doctor.objects.select_related("account").order_by("account__name")
            ),
        },
    )


@role("admin")
def create_doctor(request):
    form = DoctorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        password = secrets.token_urlsafe(15)
        try:
            with transaction.atomic():
                account = Account.objects.create_user(
                    d["email"], password, name=d["name"], role="doctor"
                )
                Doctor.objects.create(account=account, registration=d["registration"])
                send_mail(
                    "Your verified doctor account",
                    f"Sign in to Patient Tracker with {account.email} and password {password}.",
                    settings.DEFAULT_FROM_EMAIL,
                    [account.email],
                )
            messages.success(request, f"Verified {account.name}. Login credentials sent by email.")
            return redirect("/admin/doctors")
        except IntegrityError:
            form.add_error(None, "This email or registration reference is already in use.")
        except (OSError, SMTPException):
            form.add_error(None, "Email delivery failed. Please retry.")
    return render(
        request,
        "edit.html",
        {
            "title": "Create doctor",
            "form": form,
            "button": "Verify and create doctor",
            "back": "/admin/doctors",
        },
    )


@role("admin")
def deactivate_doctor(request, pk):
    doctor = get_object_or_404(Doctor.objects.select_related("account"), pk=pk)
    if request.method == "POST" and request.POST.get("confirm") == str(pk):
        deactivate(doctor)
        messages.success(request, f"{doctor.account.name} deactivated.")
        return redirect("/admin/doctors")
    return render(
        request,
        "confirm.html",
        {
            "title": "Deactivate doctor",
            "target": doctor.account.name,
            "value": pk,
            "text": "This doctor will no longer be able to log in or access patient data.",
            "button": "Confirm deactivation",
            "back": "/admin/doctors",
        },
    )


@role("admin")
def assignments(request):
    q = request.GET.get("q", "").strip()[:160]
    qs = Patient.objects.select_related("account", "doctor__account").order_by(
        "doctor_id", "account__name", "code"
    )
    if q:
        qs = qs.filter(Q(account__name__icontains=q) | Q(code__icontains=q))
    return render(
        request, "assignments.html", {"title": "Assignments", "q": q, "page": page(request, qs)}
    )


@role("admin")
def assignment(request, code):
    patient = get_object_or_404(
        Patient.objects.select_related("account", "doctor__account"), code=code
    )
    form = Assignment(request.POST or None, initial={"doctor": patient.doctor})
    if request.method == "POST" and form.is_valid():
        doctor = form.cleaned_data["doctor"]
        try:
            assign(patient, doctor)
            messages.success(
                request,
                f"{patient.account.name} ({patient.code}) assigned to {doctor.account.name}.",
            )
            return redirect("/admin/assignments")
        except ValidationError as error:
            form.add_error("doctor", error)
    return render(
        request,
        "edit.html",
        {
            "title": "Assign doctor",
            "subtitle": f"{patient.account.name} · {patient.code}",
            "form": form,
            "button": "Save assignment",
            "back": "/admin/assignments",
        },
    )


@role("admin")
def usage(request):
    fixture = DemoState.objects.first() if settings.DEMO_MODE else None
    start = fixture.range_start if fixture else timezone.localdate() - timedelta(days=6)
    initial = {"start": start, "end": start + timedelta(days=2 if fixture else 6)}
    form = UsageForm(request.GET or initial)
    context = {"title": "Usage", "form": form}
    if form.is_valid():
        a, b = form.cleaned_data["start"], form.cleaned_data["end"]
        if b.year == 9999:
            form.add_error("end", "Choose an end date before year 9999.")
        else:
            limits = {"at__gte": local_time(a), "at__lt": local_time(b + timedelta(days=1))}
            values = dict(
                Visit.objects.filter(**limits)
                .order_by()
                .annotate(day=TruncDate("at"))
                .values("day")
                .annotate(n=Count("pk"))
                .values_list("day", "n")
            )
            context["total"] = Patient.objects.filter(
                registered__gte=limits["at__gte"], registered__lt=limits["at__lt"]
            ).count()
            context["valid"] = True
            days = page(request, range((b - a).days + 1), 31)
            days.object_list = [
                (a + timedelta(days=i), values.get(a + timedelta(days=i), 0)) for i in days
            ]
            context["page"] = days
    return render(request, "usage.html", context)

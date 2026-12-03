import uuid
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import DateTimeField, Exists, F, OuterRef, Q, Subquery, Value
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_deny
from io import BytesIO
from .access import allowed_patient, role
from .forms import HistoryForm, Upload, VisitForm
from .models import Booking, History, Patient, Receipt, Report, Visit, encode, seal, unseal
from .services import assignment_guard, clinic_now, local_time


def page(request, qs, size=15):
    return Paginator(qs, size).get_page(request.GET.get("page"))


@role("patient")
def profile(request):
    patient = request.user.patient
    latest = History.objects.filter(patient=patient).first()
    return render(
        request,
        "profile.html",
        {"title": "My profile", "patient": patient, "detail": latest.data if latest else {}},
    )


@role("patient")
def edit_profile(request):
    patient = request.user.patient
    last = History.objects.filter(patient=patient).first()
    form = HistoryForm(
        request.POST or None,
        initial=last.data
        if last
        else {"name": request.user.name if request.user.name != "New patient" else ""},
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            Patient.objects.select_for_update().get(pk=patient.pk)
            latest = History.objects.filter(patient=patient).first()
            if latest is None or latest.data != form.cleaned_data:
                History.objects.create(patient=patient, payload=encode(form.cleaned_data))
            request.user.name = form.cleaned_data["name"]
            request.user.save(update_fields=["name"])
        messages.success(request, "Medical history saved.")
        return redirect("/patient/profile")
    return render(
        request,
        "edit.html",
        {
            "title": "Edit medical history",
            "form": form,
            "button": "Save profile",
            "back": "/patient/profile",
        },
    )


@role("patient")
def reports(request):
    patient = request.user.patient
    form = Upload(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if getattr(request, "upload_too_large", False):
            form = Upload(request.POST, request.FILES)
            form.is_valid()
            form.errors.pop("file", None)
            form.add_error("file", "The file exceeds 10 MB (10,000,000 bytes).")
        elif form.is_valid():
            file = form.cleaned_data["file"]
            Report.objects.create(
                patient=patient,
                name_cipher=seal(file.name.encode()),
                content=seal(form.contents),
                mime=form.mime,
                size=len(form.contents),
            )
            messages.success(request, "Lab report uploaded.")
            return redirect("/patient/reports")
    return render(
        request,
        "reports.html",
        {
            "title": "Lab reports",
            "patient": patient,
            "form": form,
            "page": page(request, Report.objects.filter(patient=patient).defer("content")),
        },
    )


@role("doctor", "patient")
@xframe_options_deny
def file(request, code, pk):
    patient = allowed_patient(request, code)
    item = get_object_or_404(Report, patient=patient, pk=pk)
    response = FileResponse(
        BytesIO(unseal(item.content)),
        content_type=item.mime,
        as_attachment=False,
        filename=item.name,
    )
    response["Content-Security-Policy"] = "sandbox"
    if request.user.role == "doctor":
        Receipt.objects.get_or_create(doctor=request.user.doctor, report=item)
    return response


@role("doctor")
def patients(request):
    doctor = request.user.doctor
    future = Booking.objects.filter(
        patient_id=OuterRef("pk"),
        status="booked",
        slot__doctor=doctor,
        slot__start__gte=clinic_now(),
    ).order_by("slot__start")
    last = Visit.objects.filter(patient_id=OuterRef("pk")).order_by("-at", "-pk")
    qs = (
        Patient.objects.filter(doctor=doctor)
        .select_related("account")
        .annotate(
            upcoming=Subquery(future.values("slot__start")[:1], output_field=DateTimeField()),
            last_visit=Subquery(last.values("at")[:1]),
        )
        .order_by(F("upcoming").asc(nulls_last=True), "account__name", "code")
    )
    q = request.GET.get("q", "").strip()[:160]
    if q:
        qs = qs.filter(Q(account__name__icontains=q) | Q(code__icontains=q))
    template = (
        "patients_list.html" if request.headers.get("X-Fragment") == "patients" else "patients.html"
    )
    return render(
        request, template, {"title": "Assigned patients", "page": page(request, qs), "q": q}
    )


@role("doctor")
def doctor_appointments(request):
    doctor = request.user.doctor
    bookings = (
        Booking.objects.filter(
            status="booked",
            slot__doctor=doctor,
            slot__start__gte=clinic_now(),
            patient__doctor=doctor,
        )
        .select_related("slot", "patient__account")
        .order_by("slot__start", "pk")
    )
    return render(
        request, "doctor_appointments.html", {"title": "Appointments", "page": page(request, bookings)}
    )


def timeline(request, patient, doctor):
    histories = (
        History.objects.filter(patient=patient)
        .order_by()
        .annotate(kind=Value("history"))
        .values("at", "pk", "kind")
    )
    visits = (
        Visit.objects.filter(patient=patient)
        .order_by()
        .annotate(kind=Value("visit"))
        .values("at", "pk", "kind")
    )
    result = page(request, histories.union(visits, all=True).order_by("-at", "-kind", "-pk"))
    rows = list(result)
    history = (
        History.objects.filter(pk__in=[r["pk"] for r in rows if r["kind"] == "history"])
        .annotate(seen=Exists(Receipt.objects.filter(doctor=doctor, history_id=OuterRef("pk"))))
        .in_bulk()
    )
    visit = (
        Visit.objects.filter(pk__in=[r["pk"] for r in rows if r["kind"] == "visit"])
        .select_related("doctor__account")
        .in_bulk()
    )
    result.object_list = [
        {**r, "item": (history if r["kind"] == "history" else visit)[r["pk"]]} for r in rows
    ]
    return result


@role("doctor")
def record(request, code):
    patient = allowed_patient(request, code)
    tab = request.GET.get("tab", "history")
    if tab not in ("history", "reports", "medicines"):
        tab = "history"
    doctor = request.user.doctor
    if tab == "reports":
        items = page(
            request,
            Report.objects.filter(patient=patient)
            .defer("content")
            .annotate(seen=Exists(Receipt.objects.filter(doctor=doctor, report_id=OuterRef("pk")))),
        )
    else:
        items = timeline(request, patient, doctor)
    latest = History.objects.filter(patient=patient).first()
    return render(
        request,
        "record.html",
        {
            "title": patient.account.name,
            "patient": patient,
            "tab": tab,
            "page": items,
            "latest": latest,
        },
    )


@role("doctor")
def history_detail(request, code, pk):
    patient = allowed_patient(request, code)
    history = get_object_or_404(History, patient=patient, pk=pk)
    Receipt.objects.get_or_create(doctor=request.user.doctor, history=history)
    return render(
        request,
        "detail.html",
        {
            "title": "Submitted medical history",
            "patient": patient,
            "detail": history.data,
            "item": history,
            "back": f"/doctor/patients/{code}",
        },
    )


@role("doctor")
def add_visit(request, code):
    patient = allowed_patient(request, code)
    form = VisitForm(
        request.POST or None, initial={"token": uuid.uuid4(), "date": timezone.localdate()}
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            assignment_guard()
            patient = allowed_patient(request, code)
            data = form.cleaned_data
            visit, created = Visit.objects.get_or_create(
                patient=patient,
                doctor=request.user.doctor,
                token=data["token"],
                defaults={
                    "at": local_time(data["date"], 12),
                    "payload": encode(
                        {key: data[key] for key in ("diagnosis", "notes", "prescription")}
                    ),
                },
            )
        messages.success(
            request, "Visit saved." if created else "This visit has already been saved."
        )
        return redirect(f"/records/{code}/visits/{visit.pk}")
    return render(
        request,
        "edit.html",
        {
            "title": "Add visit",
            "subtitle": f"{patient.account.name} · {code}",
            "form": form,
            "button": "Save visit",
            "back": f"/doctor/patients/{code}",
        },
    )


@role("patient")
def visits(request):
    patient = request.user.patient
    return render(
        request,
        "visits.html",
        {
            "title": "Past visits",
            "patient": patient,
            "page": page(
                request, Visit.objects.filter(patient=patient).select_related("doctor__account")
            ),
        },
    )


@role("patient", "doctor")
def visit_detail(request, code, pk):
    patient = allowed_patient(request, code)
    visit = get_object_or_404(
        Visit.objects.select_related("doctor__account"), patient=patient, pk=pk
    )
    return render(
        request,
        "detail.html",
        {
            "title": "Visit detail",
            "patient": patient,
            "item": visit,
            "visit": visit,
            "detail": visit.data,
            "back": "/patient/visits"
            if request.user.role == "patient"
            else f"/doctor/patients/{code}",
        },
    )

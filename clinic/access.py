from functools import wraps
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, get_object_or_404
from django.utils.cache import add_never_cache_headers
from .models import Patient

HOME = {"patient": "/patient/profile", "doctor": "/doctor/patients", "admin": "/admin/overview"}
NAV = {
    "patient": [
        ("My profile", "/patient/profile", "user"),
        ("Lab reports", "/patient/reports", "file"),
        ("Appointments", "/patient/appointments", "calendar"),
        ("Past visits", "/patient/visits", "history"),
    ],
    "doctor": [
        ("Assigned patients", "/doctor/patients", "users"),
        ("Appointments", "/doctor/appointments", "calendar"),
    ],
    "admin": [
        ("Overview", "/admin/overview", "grid"),
        ("Doctors", "/admin/doctors", "stethoscope"),
        ("Assignments", "/admin/assignments", "users"),
        ("Usage", "/admin/usage", "chart"),
    ],
}


def shell(request):
    role = getattr(request.user, "role", "")
    return {"nav": NAV.get(role, []), "clinic_zone": settings.TIME_ZONE, "demo": settings.DEMO_MODE}


def role(*allowed):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("/login")
            if not request.user.is_active or request.user.role not in allowed:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


def allowed_patient(request, code):
    qs = Patient.objects.select_related("account", "doctor__account")
    if request.user.role == "doctor":
        qs = qs.filter(doctor__account=request.user, doctor__account__is_active=True)
    elif request.user.role == "patient":
        qs = qs.filter(account=request.user)
    else:
        raise PermissionDenied
    return get_object_or_404(qs, code=code)


class PrivatePages:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        add_never_cache_headers(response)
        return response

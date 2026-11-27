import secrets
from datetime import timedelta
from smtplib import SMTPException
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login as start_session, logout as end_session
from django.contrib.auth.hashers import make_password, check_password
from django.core.mail import send_mail
from django.db import transaction, connection
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_post_parameters
from . import forms
from .access import HOME
from .models import Account, Patient, Pending


def entry(request):
    return redirect(HOME[request.user.role] if request.user.is_authenticated else "/login")


@sensitive_post_parameters("password")
def login(request):
    if request.user.is_authenticated:
        return entry(request)
    form = forms.Login(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        account = authenticate(request, username=data["email"], password=data["password"])
        if account:
            start_session(request, account)
            return entry(request)
        inactive = Account.objects.filter(
            email=data["email"], is_active=False, role="doctor"
        ).first()
        form.add_error(
            None,
            "This doctor account has been deactivated."
            if inactive and inactive.check_password(data["password"])
            else "Email or password is incorrect.",
        )
    return render(
        request,
        "auth.html",
        {"form": form, "mode": "login", "title": "Welcome back", "button": "Sign in"},
    )


def send_code(pending):
    code = f"{secrets.randbelow(1_000_000):06}"
    pending.code_hash = make_password(code)
    pending.sent = timezone.now()
    pending.expires = pending.sent + timedelta(minutes=10)
    pending.attempts = 0
    pending.save()
    send_mail(
        "Your Patient Tracker verification code",
        f"Your verification code is {code}. It expires in 10 minutes.",
        settings.DEFAULT_FROM_EMAIL,
        [pending.email],
    )


@sensitive_post_parameters("password")
def signup(request):
    form = forms.Signup(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        try:
            with transaction.atomic():
                if connection.vendor == "postgresql":
                    with connection.cursor() as cur:
                        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [email])
                pending = Pending.objects.select_for_update().filter(email=email).first()
                if Account.objects.filter(email=email).exists():
                    form.add_error(
                        "email", "This email already has an account. Sign in to continue."
                    )
                elif pending and pending.sent > timezone.now() - timedelta(seconds=60):
                    form.add_error(
                        "email",
                        "A code was sent recently. Wait one minute before requesting another.",
                    )
                else:
                    pending = pending or Pending(email=email)
                    pending.password_hash = make_password(form.cleaned_data["password"])
                    send_code(pending)
                    request.session["pending"] = email
                    return redirect("/verify")
        except (OSError, SMTPException):
            form.add_error(None, "Email delivery is unavailable. Please try again.")
    return render(
        request,
        "auth.html",
        {
            "form": form,
            "mode": "signup",
            "title": "Create patient account",
            "button": "Email verification code",
        },
    )


@sensitive_post_parameters("code")
def verify(request):
    email = request.session.get("pending")
    if not email:
        return redirect("/signup")
    form = forms.Verify(request.POST or None)
    with transaction.atomic():
        pending = Pending.objects.select_for_update().filter(email=email).first()
        if not pending:
            return redirect("/signup")
        if request.method == "POST" and form.is_valid():
            if pending.attempts >= 5 or pending.expires <= timezone.now():
                form.add_error("code", "This code is expired or locked. Go back and sign up again to get a new code.")
            elif not check_password(form.cleaned_data["code"], pending.code_hash):
                pending.attempts += 1
                pending.save(update_fields=["attempts"])
                form.add_error("code", "Incorrect verification code.")
            else:
                account, created = Account.objects.get_or_create(
                    email=email,
                    defaults={"password": pending.password_hash, "role": "patient", "name": "New patient"},
                )
                pending.delete()
                del request.session["pending"]
                if not created:
                    messages.error(request, "An account already exists for this email. Sign in to continue.")
                    return redirect("/login")
                Patient.objects.create(account=account)
                start_session(request, account)
                messages.success(request, "Email verified. Add your name and medical history.")
                return redirect("/patient/profile/edit")
    masked = email[0] + "•••@" + email.split("@")[1]
    return render(
        request,
        "auth.html",
        {
            "form": form,
            "mode": "verify",
            "masked": masked,
            "expiry": pending.expires,
            "title": "Check your inbox",
            "button": "Verify account",
        },
    )


@require_POST
def logout(request):
    end_session(request)
    return redirect("/login")

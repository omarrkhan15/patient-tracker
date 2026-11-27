import json
import uuid
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.utils import timezone


def seal(data):
    return Fernet(settings.CLINICAL_KEY).encrypt(data)


def unseal(data):
    return Fernet(settings.CLINICAL_KEY).decrypt(bytes(data))


def encode(obj):
    return seal(json.dumps(obj, ensure_ascii=False).encode())


class AccountManager(BaseUserManager):
    def create_user(self, email, password=None, **fields):
        account = self.model(email=email.strip().lower(), **fields)
        account.set_password(password)
        account.save(using=self._db)
        return account


class Account(AbstractBaseUser):
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=12, choices=[(v, v.title()) for v in ("patient", "doctor", "admin")]
    )
    name = models.CharField(max_length=160)
    is_active = models.BooleanField(default=True)
    objects = AccountManager()
    USERNAME_FIELD = "email"


class Pending(models.Model):
    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=256)
    code_hash = models.CharField(max_length=128)
    expires = models.DateTimeField()
    sent = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)


class Doctor(models.Model):
    account = models.OneToOneField(Account, on_delete=models.CASCADE)
    registration = models.CharField(max_length=120, unique=True)


def new_id():
    return "PT-" + uuid.uuid4().hex[:12].upper()


class Patient(models.Model):
    account = models.OneToOneField(Account, on_delete=models.CASCADE)
    code = models.CharField(max_length=32, default=new_id, unique=True)
    registered = models.DateTimeField(default=timezone.now, db_index=True)
    doctor = models.ForeignKey(Doctor, null=True, blank=True, on_delete=models.SET_NULL)


class Payload(models.Model):
    payload = models.BinaryField()

    @property
    def data(self):
        return json.loads(unseal(self.payload))

    class Meta:
        abstract = True


class History(Payload):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [models.Index(fields=["patient", "-at"])]


class Report(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    name_cipher = models.BinaryField()
    content = models.BinaryField()
    mime = models.CharField(max_length=64)
    size = models.PositiveIntegerField()
    at = models.DateTimeField(default=timezone.now)

    @property
    def name(self):
        return unseal(self.name_cipher).decode()

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [models.Index(fields=["patient", "-at"])]


class Receipt(models.Model):
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE)
    history = models.ForeignKey(History, null=True, on_delete=models.CASCADE)
    report = models.ForeignKey(Report, null=True, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(history__isnull=False, report__isnull=True)
                    | Q(history__isnull=True, report__isnull=False)
                ),
                name="one_read_item",
            ),
            models.UniqueConstraint(fields=["doctor", "history"], name="read_history_once"),
            models.UniqueConstraint(fields=["doctor", "report"], name="read_report_once"),
        ]


class Visit(Payload):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT)
    at = models.DateTimeField(db_index=True)
    token = models.UUIDField(default=uuid.uuid4)

    class Meta:
        ordering = ["-at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "doctor", "token"], name="one_visit_submission"
            )
        ]
        indexes = [models.Index(fields=["patient", "-at"])]


class Slot(models.Model):
    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE)
    start = models.DateTimeField(db_index=True)
    end = models.DateTimeField()

    class Meta:
        ordering = ["start"]
        constraints = [models.UniqueConstraint(fields=["doctor", "start"], name="one_slot_time")]


class Booking(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    slot = models.ForeignKey(Slot, on_delete=models.PROTECT)
    status = models.CharField(max_length=12, default="booked")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slot"], condition=Q(status="booked"), name="one_active_booking"
            )
        ]


class Subscription(Payload):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    fingerprint = models.CharField(max_length=64, unique=True)
    active = models.BooleanField(default=True)


class Job(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE)
    hours = models.PositiveSmallIntegerField()
    due = models.DateTimeField()
    next_attempt = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=20, default="pending")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["booking", "hours"], name="unique_offset")]


class Delivery(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE)
    attempts = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=20, default="waiting")
    provider_code = models.PositiveSmallIntegerField(null=True)
    accepted_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "subscription"], name="one_delivery")]


class DemoState(models.Model):
    clock = models.DateTimeField(null=True)
    range_start = models.DateField()

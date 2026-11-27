"""Non-identifying comparison for a classroom restart or isolated restore drill."""

import hashlib
from django.core.management.base import BaseCommand
from clinic.models import Booking, History, Job, Report, Visit, unseal


class Command(BaseCommand):
    def handle(self, *args, **options):
        sha = hashlib.sha256()
        counts = {}
        for model in (History, Visit, Report, Booking, Job):
            qs = model.objects.order_by("pk")
            counts[model.__name__] = qs.count()
            for obj in qs.iterator():
                sha.update(f"{model.__name__}:{obj.pk}:".encode())
                if model in (History, Visit):
                    sha.update(unseal(obj.payload))
                    sha.update(
                        str((obj.patient_id, obj.at, getattr(obj, "doctor_id", None))).encode()
                    )
                elif model is Report:
                    sha.update(unseal(obj.content))
                    sha.update(unseal(obj.name_cipher))
                    sha.update(str(obj.patient_id).encode())
                elif model is Booking:
                    sha.update(
                        str((obj.patient_id, obj.slot_id, obj.slot.start, obj.status)).encode()
                    )
                else:
                    sha.update(str((obj.booking_id, obj.hours, obj.due, obj.status)).encode())
        self.stdout.write(f"{counts} sha256={sha.hexdigest()}")

from datetime import timedelta
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from clinic.models import DemoState, Doctor, Slot
from clinic.services import local_time


class Command(BaseCommand):
    help = "Refresh future demo slots without changing existing bookings."

    def handle(self, *args, **options):
        if not settings.DEMO_MODE or not DemoState.objects.exists():
            raise CommandError("Requires a seeded classroom demo.")
        count = 0
        for doctor in Doctor.objects.filter(account__is_active=True):
            for offset in (1, 2, 3, 5, 7):
                for hour in (9, 11, 14):
                    at = local_time(timezone.localdate() + timedelta(days=offset), hour)
                    _, created = Slot.objects.get_or_create(
                        doctor=doctor, start=at, defaults={"end": at + timedelta(minutes=30)}
                    )
                    count += int(created)
        self.stdout.write(f"Created {count} free slots.")

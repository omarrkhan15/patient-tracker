from datetime import datetime, timedelta
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from clinic.models import DemoState, Job


class Command(BaseCommand):
    help = "Inspect reminder jobs or set the demo-only scheduling clock."

    def add_arguments(self, p):
        p.add_argument("value", nargs="?", help="real, an ISO instant with offset, or a job ID")
        p.add_argument(
            "--before", action="store_true", help="For a job ID, stop one second before due."
        )

    def handle(self, *args, **opt):
        state = DemoState.objects.first() if settings.DEMO_MODE else None
        if not state:
            raise CommandError("Requires a seeded demo with DEMO_MODE=1.")
        value = opt["value"]
        if value:
            if value == "real":
                state.clock = None
            elif value.isdigit():
                job = Job.objects.filter(pk=value).first()
                if not job:
                    raise CommandError("Unknown job.")
                state.clock = job.due - timedelta(seconds=int(opt["before"]))
            else:
                state.clock = datetime.fromisoformat(value)
                if timezone.is_naive(state.clock):
                    raise CommandError("Include a UTC offset.")
            state.save(update_fields=["clock"])
        self.stdout.write(f"Scheduler clock: {state.clock or 'real time'}")
        for j in Job.objects.select_related("booking__patient").order_by("due"):
            self.stdout.write(
                f"job={j.pk} patient={j.booking.patient.code} booking={j.booking_id} offset={j.hours}h due={j.due.isoformat()} status={j.status} outcomes={list(j.delivery_set.values_list('status', 'provider_code', 'attempts'))}"
            )

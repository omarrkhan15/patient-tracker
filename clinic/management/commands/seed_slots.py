from django.core.management.base import BaseCommand, CommandError
from clinic.services import top_up_slots


class Command(BaseCommand):
    help = "Refresh future demo slots without changing existing bookings."

    def handle(self, *args, **options):
        count = top_up_slots()
        if count is None:
            raise CommandError("Requires a seeded classroom demo.")
        self.stdout.write(f"Created {count} free slots.")

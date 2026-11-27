from pathlib import Path
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from clinic.demo import seed, load_patients
from clinic.models import Account, DemoState


class Command(BaseCommand):
    help = "Create classroom fixtures. Reset is restricted to a marked demo database."

    def add_arguments(self, p):
        group = p.add_mutually_exclusive_group()
        for name in ("--if-empty", "--reset", "--scale"):
            group.add_argument(name, action="store_true")

    def handle(self, *args, **opt):
        if not settings.DEMO_MODE:
            if opt["if_empty"]:
                return
            raise CommandError("Demo mode is disabled.")
        name = Path(str(connection.settings_dict["NAME"])).name
        if name not in ("patient_tracker_demo", "patient_tracker_demo.sqlite3"):
            raise CommandError("Requires the dedicated patient_tracker_demo database.")
        if opt["reset"]:
            if Account.objects.exists() and not DemoState.objects.exists():
                raise CommandError("Missing demo seed marker. Reset refused.")
            call_command("flush", interactive=False, verbosity=0)
        with transaction.atomic():
            if not Account.objects.exists():
                start = seed()
            elif DemoState.objects.exists():
                start = DemoState.objects.first().range_start
            else:
                raise CommandError("This database contains accounts without a demo marker.")
            if opt["scale"] and not Account.objects.filter(email="scale0@load.invalid").exists():
                load_patients()
        from datetime import timedelta

        self.stdout.write(
            f"Seed ready. Usage window {start} through {start + timedelta(days=2)}: 3 registrations; visits 1 / 0 / 2."
        )

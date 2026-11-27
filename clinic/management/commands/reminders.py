import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from clinic.worker import dispatch_one


class Command(BaseCommand):
    help = "Dispatch due reminders. --once drains the currently due jobs."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        while True:
            count = 0
            while dispatch_one():
                count += 1
            if options["once"]:
                self.stdout.write(f"Processed {count} due jobs.")
                return
            close_old_connections()
            time.sleep(5)

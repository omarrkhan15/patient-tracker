from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from clinic.models import Account


class Command(BaseCommand):
    help = "Provision a hospital administrator using an interactive password."

    def add_arguments(self, p):
        p.add_argument("email")
        p.add_argument("name")

    def handle(self, *args, **opt):
        password = getpass("New admin password (at least 12 characters): ")
        if len(password) < 12 or password != getpass("Confirm password: "):
            raise CommandError("Password too short or confirmation differs.")
        Account.objects.create_user(opt["email"], password, role="admin", name=opt["name"])
        self.stdout.write("Administrator created.")

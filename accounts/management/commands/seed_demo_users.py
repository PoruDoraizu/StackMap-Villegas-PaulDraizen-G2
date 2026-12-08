from django.core.management.base import BaseCommand

from accounts.models import User

DEMO_USERS = [
    {"username": "admin_demo", "email": "admin@stackmap.test", "first_name": "Ada",
     "last_name": "Administrator", "role": User.Role.ADMIN},
    {"username": "evaluator_demo", "email": "evaluator@stackmap.test", "first_name": "Evan",
     "last_name": "Evaluator", "role": User.Role.EVALUATOR},
    {"username": "student_demo", "email": "student@stackmap.test", "first_name": "Sam",
     "last_name": "Student", "role": User.Role.STUDENT, "student_number": "2026-00001"},
]


class Command(BaseCommand):
    help = "Create one demo account per role (admin, evaluator, student) for testing dashboards."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True, help="Password to give every demo account.")

    def handle(self, *args, password, **options):
        for data in DEMO_USERS:
            user, created = User.objects.get_or_create(username=data["username"], defaults=data)
            user.set_password(password)
            user.save()
            verb = "Created" if created else "Reset password for"
            self.stdout.write(self.style.SUCCESS(f"{verb} {user.username} ({user.get_role_display()})"))

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

phone_validator = RegexValidator(
    regex=r"^\+?[0-9][0-9\s-]{6,18}$",
    message="Enter a valid contact number, e.g. 09171234567 or +63 917 123 4567.",
)


class StackMapUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Superusers are always STACKMAP administrators.
        extra_fields.setdefault("role", User.Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """A STACKMAP account. Each account has one role: student, evaluator or admin."""

    class Role(models.TextChoices):
        STUDENT = "STUDENT", "Student"
        EVALUATOR = "EVALUATOR", "Academic Evaluator"
        ADMIN = "ADMIN", "Administrator"

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)
    student_number = models.CharField(
        "student ID number",
        max_length=20,
        blank=True,
        help_text="Required for student accounts.",
    )
    contact_number = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    profile_photo = models.ImageField(upload_to="profile_photos/", blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = StackMapUserManager()

    class Meta:
        ordering = ["last_name", "first_name", "username"]
        constraints = [
            models.UniqueConstraint(
                fields=["student_number"],
                condition=~Q(student_number=""),
                name="unique_student_number_when_set",
            )
        ]

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_evaluator(self):
        return self.role == self.Role.EVALUATOR

    @property
    def is_stackmap_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def dashboard_url_name(self):
        return {
            self.Role.STUDENT: "accounts:student_dashboard",
            self.Role.EVALUATOR: "accounts:evaluator_dashboard",
            self.Role.ADMIN: "accounts:admin_dashboard",
        }[self.role]

    @property
    def initials(self):
        parts = [self.first_name[:1], self.last_name[:1]]
        return ("".join(parts) or self.username[:2]).upper()

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Program(TimeStampedModel):
    """A degree program, e.g. BS Information Technology."""

    code = models.CharField(max_length=20, unique=True, help_text="Short code, e.g. BSIT.")
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, max_length=1000)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} – {self.name}"


class Course(TimeStampedModel):
    """A course in a degree program that may be credited through a microcredential."""

    program = models.ForeignKey(Program, on_delete=models.PROTECT, related_name="courses")
    code = models.CharField(max_length=20, help_text="e.g. IT 221")
    title = models.CharField(max_length=200)
    units = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(6)]
    )
    description = models.TextField(blank=True, max_length=1000)
    accepts_equivalency = models.BooleanField(
        "open for equivalency requests",
        default=True,
        help_text="Students can request recognition of a microcredential for this course.",
    )
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["program__code", "code"]
        constraints = [
            models.UniqueConstraint(fields=["program", "code"], name="unique_course_code_per_program"),
            models.CheckConstraint(
                condition=Q(units__gte=1, units__lte=6),
                name="course_units_1_to_6",
                violation_error_message="A course has between 1 and 6 units.",
            ),
        ]

    def __str__(self):
        return f"{self.code} – {self.title}"

    @property
    def is_requestable(self):
        return self.is_active and self.accepts_equivalency and self.program.is_active


class CourseOutcome(TimeStampedModel):
    """A course learning outcome (CLO) that a microcredential may be mapped to."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="outcomes")
    code = models.CharField(max_length=10, help_text="e.g. CLO1")
    description = models.TextField(max_length=500)

    class Meta:
        ordering = ["course", "code"]
        constraints = [
            models.UniqueConstraint(fields=["course", "code"], name="unique_outcome_code_per_course")
        ]

    def __str__(self):
        return f"{self.code}: {self.description[:80]}"


class CredentialIssuer(TimeStampedModel):
    """An organization that issues microcredentials."""

    class IssuerType(models.TextChoices):
        INDUSTRY = "INDUSTRY", "Industry / company"
        ONLINE = "ONLINE", "Online learning platform"
        ACADEMIC = "ACADEMIC", "Academic institution"
        GOVERNMENT = "GOVERNMENT", "Government agency"
        PROFESSIONAL = "PROFESSIONAL", "Professional organization"

    name = models.CharField(max_length=200, unique=True)
    issuer_type = models.CharField("type", max_length=20, choices=IssuerType.choices)
    website = models.URLField(blank=True)
    description = models.TextField(blank=True, max_length=1000)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

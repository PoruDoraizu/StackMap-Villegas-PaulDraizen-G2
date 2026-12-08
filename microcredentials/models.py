from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import storages
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from catalog.models import CredentialIssuer

EVIDENCE_EXTENSIONS = ["pdf", "jpg", "jpeg", "png"]


def private_storage():
    """Evidence lives in the private "evidence" storage (a local folder outside MEDIA_ROOT,
    or a private Supabase bucket), so it is only reachable through a permission-checked view."""
    return storages["evidence"]


def evidence_upload_path(instance, filename):
    return f"evidence/user_{instance.student_id}/{filename}"


class Microcredential(models.Model):
    """An external microcredential earned by a student."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="microcredentials"
    )
    issuer = models.ForeignKey(CredentialIssuer, on_delete=models.PROTECT, related_name="microcredentials")
    title = models.CharField(max_length=200)
    credential_number = models.CharField(
        "credential ID", max_length=100, blank=True, help_text="The ID printed on the certificate, if any."
    )
    completion_date = models.DateField()
    expiry_date = models.DateField(null=True, blank=True, help_text="Leave blank if it does not expire.")
    learning_hours = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(2000)]
    )
    verification_url = models.URLField(blank=True, help_text="Public link where the credential can be verified.")
    evidence = models.FileField(
        upload_to=evidence_upload_path,
        storage=private_storage,
        validators=[FileExtensionValidator(EVIDENCE_EXTENSIONS)],
        help_text="Certificate or badge as PDF, JPG or PNG, up to 5 MB.",
    )
    description = models.TextField(blank=True, max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-completion_date", "title"]
        constraints = [
            models.CheckConstraint(
                condition=Q(expiry_date__isnull=True) | Q(expiry_date__gte=F("completion_date")),
                name="credential_expiry_not_before_completion",
                violation_error_message="The expiry date cannot be before the completion date.",
            ),
            models.CheckConstraint(
                condition=Q(learning_hours__isnull=True) | Q(learning_hours__gte=1, learning_hours__lte=2000),
                name="credential_learning_hours_1_to_2000",
                violation_error_message="Learning hours must be between 1 and 2000.",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.issuer})"

    def get_absolute_url(self):
        return reverse("microcredentials:detail", args=[self.pk])

    def clean(self):
        errors = {}
        today = timezone.localdate()
        if self.completion_date and self.completion_date > today:
            errors["completion_date"] = "The completion date cannot be in the future."
        if self.completion_date and self.expiry_date and self.expiry_date < self.completion_date:
            errors["expiry_date"] = "The expiry date cannot be before the completion date."
        if errors:
            raise ValidationError(errors)

    @property
    def evidence_filename(self):
        return Path(self.evidence.name).name if self.evidence else ""

    @property
    def is_locked(self):
        """Locked once an evaluator has started reviewing a request that uses this credential,
        so the evidence and outcomes being evaluated cannot change underneath them."""
        return self.equivalency_requests.exclude(status="SUBMITTED").exists()

    @property
    def is_expired(self):
        return bool(self.expiry_date and self.expiry_date < timezone.localdate())


class CredentialOutcome(models.Model):
    """A learning outcome stated by the microcredential's issuer."""

    microcredential = models.ForeignKey(Microcredential, on_delete=models.CASCADE, related_name="outcomes")
    description = models.TextField("learning outcome", max_length=500)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.description[:80]

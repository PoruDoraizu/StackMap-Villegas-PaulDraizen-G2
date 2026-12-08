from dataclasses import dataclass, field

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from catalog.models import Course, CourseOutcome
from microcredentials.models import CredentialOutcome, Microcredential


class EquivalencyRequest(models.Model):
    """A student's request to have a microcredential recognized for a course."""

    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        APPROVED = "APPROVED", "Approved"
        DENIED = "DENIED", "Denied"

    OPEN_STATUSES = (Status.SUBMITTED, Status.UNDER_REVIEW)
    DECIDED_STATUSES = (Status.APPROVED, Status.DENIED)

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="equivalency_requests"
    )
    microcredential = models.ForeignKey(
        Microcredential, on_delete=models.PROTECT, related_name="equivalency_requests"
    )
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="equivalency_requests")
    justification = models.TextField(
        max_length=2000,
        help_text="Explain why this microcredential covers what the course teaches."
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_requests",
    )
    decision_remarks = models.TextField(blank=True, max_length=2000)
    recommendation = models.TextField(blank=True, max_length=1000)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    review_started_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            # A student cannot have two open or approved requests for the same course.
            models.UniqueConstraint(
                fields=["student", "course"],
                condition=Q(status__in=["SUBMITTED", "UNDER_REVIEW", "APPROVED"]),
                name="one_active_request_per_course",
            ),
            # Every status after SUBMITTED has passed through review.
            models.CheckConstraint(
                condition=Q(status="SUBMITTED") | Q(review_started_at__isnull=False),
                name="reviewed_requests_have_review_start",
            ),
            # Approved and denied requests carry a decision date and remarks; open ones do not.
            models.CheckConstraint(
                condition=(
                    Q(status__in=["APPROVED", "DENIED"], decided_at__isnull=False) & ~Q(decision_remarks="")
                ) | Q(status__in=["SUBMITTED", "UNDER_REVIEW"], decided_at__isnull=True),
                name="decision_fields_match_status",
            ),
        ]

    def __str__(self):
        return f"REQ-{self.pk:05d}" if self.pk else "New request"

    def get_absolute_url(self):
        return reverse("equivalency:detail", args=[self.pk])

    @property
    def reference(self):
        return str(self)

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    @property
    def is_decided(self):
        return self.status in self.DECIDED_STATUSES

    @property
    def can_student_change(self):
        """Students may edit or delete a request only until an evaluator starts reviewing it."""
        return self.status == self.Status.SUBMITTED

    def is_reviewer(self, user):
        return (
            user.is_authenticated
            and user.is_evaluator
            and self.evaluator_id == user.pk
            and self.status == self.Status.UNDER_REVIEW
        )

    def outcome_coverage(self):
        """For each course learning outcome, the mappings that point to it and whether it is covered."""
        mappings = list(self.mappings.select_related("credential_outcome", "course_outcome"))
        rows = []
        for outcome in self.course.outcomes.all():
            linked = [m for m in mappings if m.course_outcome_id == outcome.pk]
            rows.append(CoverageRow(outcome, linked))
        return rows

    def uncovered_outcomes(self):
        return [row.outcome for row in self.outcome_coverage() if not row.covered]


@dataclass
class CoverageRow:
    outcome: CourseOutcome
    mappings: list = field(default_factory=list)

    @property
    def covered(self):
        return any(m.counts_as_coverage for m in self.mappings)


class OutcomeMapping(models.Model):
    """An evaluator's judgement that a credential outcome corresponds to a course outcome."""

    class Level(models.TextChoices):
        FULL = "FULL", "Fully corresponds"
        PARTIAL = "PARTIAL", "Partially corresponds"
        MINIMAL = "MINIMAL", "Minimally corresponds"

    COVERING_LEVELS = (Level.FULL, Level.PARTIAL)

    request = models.ForeignKey(EquivalencyRequest, on_delete=models.CASCADE, related_name="mappings")
    credential_outcome = models.ForeignKey(
        CredentialOutcome, on_delete=models.PROTECT, related_name="mappings"
    )
    course_outcome = models.ForeignKey(CourseOutcome, on_delete=models.PROTECT, related_name="mappings")
    level = models.CharField("level of correspondence", max_length=10, choices=Level.choices)
    remarks = models.TextField(blank=True, max_length=1000)
    mapped_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="outcome_mappings"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["course_outcome__code", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["request", "credential_outcome", "course_outcome"], name="unique_outcome_mapping"
            )
        ]

    def __str__(self):
        return f"{self.course_outcome.code} ← {self.credential_outcome} ({self.get_level_display()})"

    @property
    def counts_as_coverage(self):
        return self.level in self.COVERING_LEVELS


class RequestActivity(models.Model):
    """Append-only history of everything that happens to a request."""

    class Action(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Request submitted"
        UPDATED = "UPDATED", "Request updated"
        REVIEW_STARTED = "REVIEW_STARTED", "Review started"
        MAPPING_ADDED = "MAPPING_ADDED", "Outcome mapping added"
        MAPPING_UPDATED = "MAPPING_UPDATED", "Outcome mapping updated"
        MAPPING_REMOVED = "MAPPING_REMOVED", "Outcome mapping removed"
        DECIDED = "DECIDED", "Decision recorded"

    request = models.ForeignKey(EquivalencyRequest, on_delete=models.CASCADE, related_name="activities")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="request_activities"
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    from_status = models.CharField(max_length=20, choices=EquivalencyRequest.Status.choices, blank=True)
    to_status = models.CharField(max_length=20, choices=EquivalencyRequest.Status.choices, blank=True)
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "request activities"

    def __str__(self):
        return f"{self.request}: {self.get_action_display()}"

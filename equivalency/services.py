"""Status changes for equivalency requests. Every change is written to RequestActivity."""

import textwrap

from django.db import transaction
from django.utils import timezone

from .models import EquivalencyRequest, RequestActivity

Status = EquivalencyRequest.Status
Action = RequestActivity.Action


class TransitionError(Exception):
    """Raised when a request is not in a state that allows the action."""


def log(request_obj, actor, action, details="", from_status="", to_status=""):
    return RequestActivity.objects.create(
        request=request_obj, actor=actor, action=action, details=details,
        from_status=from_status, to_status=to_status,
    )


@transaction.atomic
def submit(form, student):
    req = form.save(commit=False)
    req.student = student
    req.status = Status.SUBMITTED
    req.save()
    log(req, student, Action.SUBMITTED, to_status=Status.SUBMITTED,
        details=f"{req.microcredential.title} for {req.course.code}")
    return req


@transaction.atomic
def update_by_student(form, student):
    req = form.save()
    changed = ", ".join(str(form[name].label) for name in form.changed_data)
    log(req, student, Action.UPDATED, details=f"Changed: {changed}" if changed else "")
    return req


@transaction.atomic
def start_review(req, evaluator):
    # Lock the row so two evaluators cannot claim the same request at once.
    req = EquivalencyRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != Status.SUBMITTED:
        raise TransitionError("This request is no longer waiting for review.")
    req.status = Status.UNDER_REVIEW
    req.evaluator = evaluator
    req.review_started_at = timezone.now()
    req.save()
    log(req, evaluator, Action.REVIEW_STARTED, from_status=Status.SUBMITTED, to_status=Status.UNDER_REVIEW)
    return req


@transaction.atomic
def save_mapping(form, req, evaluator):
    created = form.instance.pk is None
    mapping = form.save(commit=False)
    mapping.request = req
    mapping.mapped_by = evaluator
    mapping.save()
    action = Action.MAPPING_ADDED if created else Action.MAPPING_UPDATED
    log(req, evaluator, action, details=describe_mapping(mapping))
    return mapping


@transaction.atomic
def delete_mapping(mapping, evaluator):
    req, details = mapping.request, describe_mapping(mapping)
    mapping.delete()
    log(req, evaluator, Action.MAPPING_REMOVED, details=details)


@transaction.atomic
def record_decision(form, evaluator):
    req = EquivalencyRequest.objects.select_for_update().get(pk=form.instance.pk)
    if req.status != Status.UNDER_REVIEW or req.evaluator_id != evaluator.pk:
        raise TransitionError("Only the assigned evaluator can decide a request that is under review.")
    req.status = form.cleaned_data["decision"]
    req.decision_remarks = form.cleaned_data["decision_remarks"]
    req.recommendation = form.cleaned_data["recommendation"]
    req.decided_at = timezone.now()
    req.save()
    log(req, evaluator, Action.DECIDED, from_status=Status.UNDER_REVIEW, to_status=req.status,
        details=req.decision_remarks)
    return req


def describe_mapping(mapping):
    outcome = textwrap.shorten(mapping.credential_outcome.description, width=70, placeholder="…")
    return (
        f"{mapping.course_outcome.code} ← “{outcome}” "
        f"({mapping.get_level_display()})"
    )

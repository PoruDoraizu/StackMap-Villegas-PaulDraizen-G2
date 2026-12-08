from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from catalog.models import Course, Program

from . import services
from .forms import DUPLICATE_MAPPING, DecisionForm, EquivalencyRequestForm, OutcomeMappingForm
from .models import EquivalencyRequest, OutcomeMapping

Status = EquivalencyRequest.Status


# ---------- helpers ----------

def visible_requests(user):
    """Students see their own requests; evaluators and admins see all of them."""
    qs = EquivalencyRequest.objects.select_related(
        "student", "microcredential__issuer", "course__program", "evaluator"
    )
    if user.is_student:
        qs = qs.filter(student=user)
    return qs


def get_visible_request(user, pk):
    return get_object_or_404(visible_requests(user), pk=pk)


def get_own_changeable_request(request, pk):
    req = get_object_or_404(EquivalencyRequest, pk=pk)
    if req.student_id != request.user.pk:
        raise PermissionDenied("You can only change your own requests.")
    return req


def get_reviewable_request(user, pk):
    req = get_object_or_404(EquivalencyRequest, pk=pk)
    if not req.is_reviewer(user):
        raise PermissionDenied("Only the evaluator reviewing this request can do this.")
    return req


# ---------- list and detail ----------

@never_cache
@login_required
def request_list(request):
    qs = visible_requests(request.user)
    params = request.GET
    q = params.get("q", "").strip()
    status = params.get("status", "")
    program = params.get("program", "")
    course = params.get("course", "")
    mine = params.get("mine") == "1"

    if q:
        search = (
            Q(microcredential__title__icontains=q) | Q(microcredential__issuer__name__icontains=q)
            | Q(course__code__icontains=q) | Q(course__title__icontains=q)
        )
        if not request.user.is_student:
            search |= (
                Q(student__first_name__icontains=q) | Q(student__last_name__icontains=q)
                | Q(student__username__icontains=q) | Q(student__student_number__icontains=q)
            )
        qs = qs.filter(search)
    if status == "open":
        qs = qs.filter(status__in=EquivalencyRequest.OPEN_STATUSES)
    elif status in Status.values:
        qs = qs.filter(status=status)
    if program.isdigit():
        qs = qs.filter(course__program_id=program)
    if course.isdigit():
        qs = qs.filter(course_id=course)
    if mine and request.user.is_evaluator:
        qs = qs.filter(evaluator=request.user)

    page = Paginator(qs, 20).get_page(params.get("page"))
    return render(request, "equivalency/list.html", {
        "page_obj": page,
        "requests": page.object_list,
        "statuses": Status.choices,
        "programs": Program.objects.all(),
        "courses": Course.objects.select_related("program"),
        "selected": {"status": status, "program": program, "course": course, "mine": mine},
    })


@never_cache
@login_required
def request_detail(request, pk):
    req = get_visible_request(request.user, pk)
    return render(request, "equivalency/detail.html", {
        "req": req,
        "coverage": req.outcome_coverage(),
        "credential_outcomes": req.microcredential.outcomes.all(),
        "activities": req.activities.select_related("actor"),
        "is_owner": req.student_id == request.user.pk,
        "is_reviewer": req.is_reviewer(request.user),
        "can_start_review": request.user.is_evaluator and req.status == Status.SUBMITTED,
    })


# ---------- student actions ----------

@never_cache
@role_required(User.Role.STUDENT)
def request_create(request):
    if request.method == "POST":
        form = EquivalencyRequestForm(request.POST, student=request.user)
        if form.is_valid():
            try:
                req = services.submit(form, request.user)
            except IntegrityError:
                form.add_error("course", "You already have an open or approved request for this course.")
            else:
                messages.success(request, f"Request {req.reference} was submitted for evaluation.")
                return redirect(req)
        messages.error(request, "Please correct the errors below.")
    else:
        initial = {}
        credential = request.GET.get("microcredential", "")
        if credential.isdigit() and request.user.microcredentials.filter(pk=credential).exists():
            initial["microcredential"] = credential
        form = EquivalencyRequestForm(student=request.user, initial=initial)

    return render(request, "equivalency/request_form.html", {
        "form": form,
        "page_title": "New equivalency request",
        "has_credentials": request.user.microcredentials.exists(),
    })


@never_cache
@role_required(User.Role.STUDENT)
def request_update(request, pk):
    req = get_own_changeable_request(request, pk)
    if not req.can_student_change:
        messages.error(request, "This request can no longer be edited because its review has started.")
        return redirect(req)

    if request.method == "POST":
        form = EquivalencyRequestForm(request.POST, instance=req, student=request.user)
        if form.is_valid():
            try:
                services.update_by_student(form, request.user)
            except IntegrityError:
                form.add_error("course", "You already have an open or approved request for this course.")
            else:
                messages.success(request, f"Request {req.reference} was updated.")
                return redirect(req)
        messages.error(request, "Please correct the errors below.")
    else:
        form = EquivalencyRequestForm(instance=req, student=request.user)
    return render(request, "equivalency/request_form.html", {
        "form": form, "req": req, "page_title": f"Edit request {req.reference}", "has_credentials": True,
    })


@never_cache
@role_required(User.Role.STUDENT)
def request_delete(request, pk):
    req = get_own_changeable_request(request, pk)
    if not req.can_student_change:
        messages.error(request, "This request can no longer be deleted because its review has started.")
        return redirect(req)
    if request.method == "POST":
        reference = req.reference
        req.delete()
        messages.success(request, f"Request {reference} was deleted.")
        return redirect("equivalency:list")
    return render(request, "equivalency/confirm_delete.html", {"req": req})


# ---------- evaluator actions ----------

@require_POST
@role_required(User.Role.EVALUATOR)
def start_review(request, pk):
    req = get_object_or_404(EquivalencyRequest, pk=pk)
    try:
        services.start_review(req, request.user)
    except services.TransitionError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"You are now reviewing {req.reference}.")
    return redirect("equivalency:detail", pk=pk)


def save_mapping_or_report(form, req, evaluator):
    """Save the mapping; if another save created the same pair meanwhile, show it as a form error."""
    try:
        services.save_mapping(form, req, evaluator)
    except IntegrityError:
        form.add_error(None, DUPLICATE_MAPPING)
        return False
    return True


@never_cache
@role_required(User.Role.EVALUATOR)
def mapping_create(request, pk):
    req = get_reviewable_request(request.user, pk)
    form = OutcomeMappingForm(request.POST or None, equivalency_request=req, initial={
        "course_outcome": request.GET.get("course_outcome"),
    })
    if request.method == "POST":
        if form.is_valid() and save_mapping_or_report(form, req, request.user):
            messages.success(request, "Outcome mapping added.")
            if "add_another" in request.POST:
                return redirect("equivalency:mapping_create", pk=req.pk)
            return redirect(req)
        messages.error(request, "Please correct the errors below.")
    return render(request, "equivalency/mapping_form.html", {"form": form, "req": req, "page_title": "Map learning outcomes"})


@never_cache
@role_required(User.Role.EVALUATOR)
def mapping_update(request, pk):
    mapping = get_object_or_404(OutcomeMapping.objects.select_related("request"), pk=pk)
    req = get_reviewable_request(request.user, mapping.request_id)
    form = OutcomeMappingForm(request.POST or None, instance=mapping, equivalency_request=req)
    if request.method == "POST":
        if form.is_valid() and save_mapping_or_report(form, req, request.user):
            messages.success(request, "Outcome mapping updated.")
            return redirect(req)
        messages.error(request, "Please correct the errors below.")
    return render(request, "equivalency/mapping_form.html", {
        "form": form, "req": req, "mapping": mapping, "page_title": "Edit outcome mapping",
    })


@require_POST
@role_required(User.Role.EVALUATOR)
def mapping_delete(request, pk):
    mapping = get_object_or_404(OutcomeMapping, pk=pk)
    req = get_reviewable_request(request.user, mapping.request_id)
    services.delete_mapping(mapping, request.user)
    messages.success(request, "Outcome mapping removed.")
    return redirect(req)


@never_cache
@role_required(User.Role.EVALUATOR)
def record_decision(request, pk):
    req = get_reviewable_request(request.user, pk)
    form = DecisionForm(request.POST or None, instance=req)
    if request.method == "POST":
        if form.is_valid():
            try:
                req = services.record_decision(form, request.user)
            except services.TransitionError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, f"{req.reference} was {req.get_status_display().lower()}.")
            return redirect("equivalency:detail", pk=pk)
        messages.error(request, "Please correct the errors below.")
    return render(request, "equivalency/decision_form.html", {
        "form": form, "req": req, "coverage": req.outcome_coverage(),
    })

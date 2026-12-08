from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache

from accounts.decorators import role_required
from accounts.models import User
from catalog.models import CredentialIssuer

from .forms import CredentialOutcomeFormSet, MicrocredentialForm
from .models import Microcredential


def visible_credentials(user):
    """Students see only their own credentials; evaluators and admins see all."""
    qs = Microcredential.objects.select_related("issuer", "student")
    if user.is_student:
        qs = qs.filter(student=user)
    return qs


def get_visible_credential(user, pk):
    # A student asking for someone else's credential gets 404, not a hint that it exists.
    return get_object_or_404(visible_credentials(user), pk=pk)


def get_own_credential(user, pk):
    credential = get_object_or_404(Microcredential, pk=pk)
    if credential.student_id != user.pk:
        raise PermissionDenied("You can only change your own microcredentials.")
    return credential


@never_cache
@login_required
def credential_list(request):
    qs = (
        visible_credentials(request.user)
        .annotate(outcome_count=Count("outcomes"))
        .order_by("-completion_date", "title", "pk")
    )
    q = request.GET.get("q", "").strip()
    issuer = request.GET.get("issuer", "")
    if q:
        search = Q(title__icontains=q) | Q(issuer__name__icontains=q) | Q(credential_number__icontains=q)
        if not request.user.is_student:
            search |= (
                Q(student__first_name__icontains=q) | Q(student__last_name__icontains=q)
                | Q(student__username__icontains=q) | Q(student__student_number__icontains=q)
            )
        qs = qs.filter(search)
    if issuer.isdigit():
        qs = qs.filter(issuer_id=issuer)

    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "microcredentials/list.html", {
        "page_obj": page,
        "credentials": page.object_list,
        "issuers": CredentialIssuer.objects.all(),
        "selected_issuer": issuer,
    })


def save_credential(request, form, formset, created):
    with transaction.atomic():
        credential = form.save(commit=False)
        if created:
            credential.student = request.user
        credential.save()
        formset.instance = credential
        formset.save()
    verb = "registered" if created else "updated"
    messages.success(request, f"“{credential.title}” was {verb}.")
    return redirect(credential)


@never_cache
@role_required(User.Role.STUDENT)
def credential_create(request):
    credential = Microcredential(student=request.user)
    if request.method == "POST":
        form = MicrocredentialForm(request.POST, request.FILES, instance=credential)
        formset = CredentialOutcomeFormSet(request.POST, instance=credential)
        if form.is_valid() and formset.is_valid():
            return save_credential(request, form, formset, created=True)
        messages.error(request, "Please correct the errors below.")
    else:
        form = MicrocredentialForm(instance=credential)
        formset = CredentialOutcomeFormSet(instance=credential)
    return render(request, "microcredentials/form.html", {
        "form": form, "formset": formset, "page_title": "Register a microcredential",
    })


@never_cache
@role_required(User.Role.STUDENT)
def credential_update(request, pk):
    credential = get_own_credential(request.user, pk)
    if credential.is_locked:
        messages.error(request, "This microcredential is part of a request under review or already decided, so it can no longer be edited.")
        return redirect(credential)
    if request.method == "POST":
        form = MicrocredentialForm(request.POST, request.FILES, instance=credential)
        formset = CredentialOutcomeFormSet(request.POST, instance=credential)
        if form.is_valid() and formset.is_valid():
            return save_credential(request, form, formset, created=False)
        messages.error(request, "Please correct the errors below.")
    else:
        form = MicrocredentialForm(instance=credential)
        formset = CredentialOutcomeFormSet(instance=credential)
    return render(request, "microcredentials/form.html", {
        "form": form, "formset": formset, "credential": credential,
        "page_title": f"Edit {credential.title}",
    })


@never_cache
@login_required
def credential_detail(request, pk):
    credential = get_visible_credential(request.user, pk)
    return render(request, "microcredentials/detail.html", {
        "credential": credential,
        "is_owner": credential.student_id == request.user.pk,
        "equivalency_requests": credential.equivalency_requests.select_related("course"),
    })


@never_cache
@role_required(User.Role.STUDENT)
def credential_delete(request, pk):
    credential = get_own_credential(request.user, pk)
    if request.method == "POST":
        title = credential.title
        try:
            credential.delete()
        except ProtectedError:
            messages.error(request, f"“{title}” cannot be deleted because it is used in an equivalency request.")
            return redirect(credential)
        # The evidence file is removed by stackmap.file_cleanup after the delete commits.
        messages.success(request, f"“{title}” was deleted.")
        return redirect("microcredentials:list")
    return render(request, "microcredentials/confirm_delete.html", {"credential": credential})


@login_required
def credential_evidence(request, pk):
    """Serve the evidence file only to the owner, evaluators and admins."""
    credential = get_visible_credential(request.user, pk)
    if not credential.evidence:
        raise Http404("No evidence file.")
    try:
        handle = credential.evidence.open("rb")
    except FileNotFoundError:
        raise Http404("The evidence file is missing from storage.")
    return FileResponse(handle, filename=credential.evidence_filename)

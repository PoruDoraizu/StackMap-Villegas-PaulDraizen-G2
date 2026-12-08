from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from accounts.mixins import RoleRequiredMixin
from accounts.models import User

from .forms import CourseForm, CourseOutcomeForm, CredentialIssuerForm, ProgramForm
from .models import Course, CourseOutcome, CredentialIssuer, Program


class AdminOnlyMixin(RoleRequiredMixin):
    allowed_roles = (User.Role.ADMIN,)


class FormPageMixin:
    """Shared context and success message for the catalog create/update pages."""

    template_name = "catalog/form.html"
    page_title = ""
    cancel_url = None
    success_verb = "saved"

    def get_cancel_url(self):
        if self.cancel_url:
            return self.cancel_url
        if getattr(self, "success_url", None):
            return str(self.success_url)
        return self.get_success_url()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(page_title=self.get_page_title(), cancel_url=self.get_cancel_url())
        return context

    def get_page_title(self):
        return self.page_title

    def form_valid(self, form):
        # The forms check for duplicate codes and names, but two admins saving at the same
        # moment can both pass that check; the database constraint then rejects the second.
        adding = form.instance._state.adding
        try:
            with transaction.atomic():
                response = super().form_valid(form)
        except IntegrityError:
            if adding:  # the insert was rolled back, so the form is still for a new record
                form.instance.pk, form.instance._state.adding, self.object = None, True, None
            form.add_error(None, "Another record with the same code or name was saved just now. Please check and try again.")
            return self.form_invalid(form)
        messages.success(self.request, f"{self.object} was {self.success_verb}.")
        return response

    def form_invalid(self, form):
        messages.error(self.request, "Please correct the errors below.")
        return super().form_invalid(form)


class CatalogDeleteView(AdminOnlyMixin, DeleteView):
    """Deletes a record, or explains why it cannot be deleted when other records use it."""

    template_name = "catalog/confirm_delete.html"

    def form_valid(self, form):
        success_url = self.get_success_url()
        label = str(self.object)
        try:
            self.object.delete()
        except ProtectedError:
            messages.error(
                self.request,
                f"“{label}” cannot be deleted because other records use it. "
                "Mark it inactive instead.",
            )
            return redirect(self.get_protected_redirect_url())
        messages.success(self.request, f"“{label}” was deleted.")
        return redirect(success_url)

    def get_protected_redirect_url(self):
        return self.get_success_url()


# ---------- Programs ----------

class ProgramListView(AdminOnlyMixin, ListView):
    model = Program
    template_name = "catalog/program_list.html"
    paginate_by = 20

    def get_queryset(self):
        qs = Program.objects.annotate(course_count=Count("courses")).order_by("code", "pk")
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q))
        return qs


class ProgramCreateView(AdminOnlyMixin, FormPageMixin, CreateView):
    model = Program
    form_class = ProgramForm
    page_title = "Add degree program"
    success_url = reverse_lazy("catalog:program_list")
    success_verb = "added"


class ProgramUpdateView(AdminOnlyMixin, FormPageMixin, UpdateView):
    model = Program
    form_class = ProgramForm
    success_url = reverse_lazy("catalog:program_list")
    success_verb = "updated"

    def get_page_title(self):
        return f"Edit program: {self.object.code}"


class ProgramDeleteView(CatalogDeleteView):
    model = Program
    success_url = reverse_lazy("catalog:program_list")


# ---------- Courses ----------

class CourseListView(AdminOnlyMixin, ListView):
    model = Course
    template_name = "catalog/course_list.html"
    paginate_by = 20

    def get_queryset(self):
        qs = (
            Course.objects.select_related("program")
            .annotate(outcome_count=Count("outcomes"))
            .order_by("program__code", "code", "pk")
        )
        q = self.request.GET.get("q", "").strip()
        program = self.request.GET.get("program", "")
        if q:
            qs = qs.filter(Q(code__icontains=q) | Q(title__icontains=q))
        if program.isdigit():
            qs = qs.filter(program_id=program)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["programs"] = Program.objects.all()
        context["selected_program"] = self.request.GET.get("program", "")
        return context


class CourseDetailView(AdminOnlyMixin, DetailView):
    model = Course
    template_name = "catalog/course_detail.html"

    def get_queryset(self):
        return Course.objects.select_related("program").prefetch_related("outcomes")


class CourseCreateView(AdminOnlyMixin, FormPageMixin, CreateView):
    model = Course
    form_class = CourseForm
    page_title = "Add course"
    cancel_url = reverse_lazy("catalog:course_list")
    success_verb = "added"

    def get_initial(self):
        program = self.request.GET.get("program")
        return {"program": program} if program and program.isdigit() else {}

    def get_success_url(self):
        return reverse("catalog:course_detail", args=[self.object.pk])


class CourseUpdateView(AdminOnlyMixin, FormPageMixin, UpdateView):
    model = Course
    form_class = CourseForm
    success_verb = "updated"

    def get_page_title(self):
        return f"Edit course: {self.object.code}"

    def get_success_url(self):
        return reverse("catalog:course_detail", args=[self.object.pk])


class CourseDeleteView(CatalogDeleteView):
    model = Course
    success_url = reverse_lazy("catalog:course_list")

    def get_protected_redirect_url(self):
        return reverse("catalog:course_detail", args=[self.object.pk])


# ---------- Course learning outcomes ----------

class CourseOutcomeCreateView(AdminOnlyMixin, FormPageMixin, CreateView):
    model = CourseOutcome
    form_class = CourseOutcomeForm
    success_verb = "added"

    @cached_property
    def course(self):
        # Looked up on first use, after AdminOnlyMixin has checked login and role,
        # so other users cannot probe which course ids exist.
        return get_object_or_404(Course, pk=self.kwargs["course_pk"])

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "course": self.course}

    def get_initial(self):
        return {"code": f"CLO{self.course.outcomes.count() + 1}"}

    def get_page_title(self):
        return f"Add learning outcome to {self.course.code}"

    def get_success_url(self):
        return reverse("catalog:course_detail", args=[self.course.pk])


class CourseOutcomeUpdateView(AdminOnlyMixin, FormPageMixin, UpdateView):
    model = CourseOutcome
    form_class = CourseOutcomeForm
    success_verb = "updated"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "course": self.object.course}

    def get_page_title(self):
        return f"Edit {self.object.code} of {self.object.course.code}"

    def get_success_url(self):
        return reverse("catalog:course_detail", args=[self.object.course_id])


class CourseOutcomeDeleteView(CatalogDeleteView):
    model = CourseOutcome

    def get_success_url(self):
        return reverse("catalog:course_detail", args=[self.object.course_id])


# ---------- Credential issuers ----------

class IssuerListView(AdminOnlyMixin, ListView):
    model = CredentialIssuer
    template_name = "catalog/issuer_list.html"
    paginate_by = 20

    def get_queryset(self):
        qs = CredentialIssuer.objects.all()
        q = self.request.GET.get("q", "").strip()
        issuer_type = self.request.GET.get("type", "")
        if q:
            qs = qs.filter(name__icontains=q)
        if issuer_type in CredentialIssuer.IssuerType.values:
            qs = qs.filter(issuer_type=issuer_type)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["issuer_types"] = CredentialIssuer.IssuerType.choices
        context["selected_type"] = self.request.GET.get("type", "")
        return context


class IssuerCreateView(AdminOnlyMixin, FormPageMixin, CreateView):
    model = CredentialIssuer
    form_class = CredentialIssuerForm
    page_title = "Add credential issuer"
    success_url = reverse_lazy("catalog:issuer_list")
    success_verb = "added"


class IssuerUpdateView(AdminOnlyMixin, FormPageMixin, UpdateView):
    model = CredentialIssuer
    form_class = CredentialIssuerForm
    success_url = reverse_lazy("catalog:issuer_list")
    success_verb = "updated"

    def get_page_title(self):
        return f"Edit issuer: {self.object.name}"


class IssuerDeleteView(CatalogDeleteView):
    model = CredentialIssuer
    success_url = reverse_lazy("catalog:issuer_list")

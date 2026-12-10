from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache

from catalog.models import Course, CredentialIssuer, Program
from equivalency.models import EquivalencyRequest, OutcomeMapping, RequestActivity

from .decorators import role_required
from .forms import LoginForm, ProfileForm, RegistrationForm, RoleForm
from .models import User


def home(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    return render(request, "accounts/home.html")


@never_cache
def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                f"Account created for {user.username}. You can now log in.",
            )
            return redirect("accounts:login")
        messages.error(request, "Please correct the errors below.")
    else:
        form = RegistrationForm()
    return render(request, "accounts/register.html", {"form": form})


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Welcome back, {self.request.user.first_name or self.request.user.username}!")
        return response


class LogoutView(auth_views.LogoutView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been logged out.")
        return response


@login_required
def dashboard(request):
    """Send each user to the dashboard for their role."""
    return redirect(request.user.dashboard_url_name)


def status_counts(queryset):
    counts = dict(queryset.values_list("status").annotate(n=Count("id")))
    return {status.lower(): counts.get(status, 0) for status in EquivalencyRequest.Status.values}


@never_cache
@role_required(User.Role.STUDENT)
def student_dashboard(request):
    my_requests = request.user.equivalency_requests.select_related("course", "microcredential")
    context = {
        "credential_count": request.user.microcredentials.count(),
        "request_count": my_requests.count(),
        "counts": status_counts(my_requests),
        "recent_requests": my_requests[:5],
    }
    return render(request, "dashboards/student.html", context)


@never_cache
@role_required(User.Role.EVALUATOR)
def evaluator_dashboard(request):
    Status = EquivalencyRequest.Status
    requests = EquivalencyRequest.objects.select_related("student", "course", "microcredential")
    context = {
        "pending_count": requests.filter(status=Status.SUBMITTED).count(),
        "my_review_count": requests.filter(status=Status.UNDER_REVIEW, evaluator=request.user).count(),
        "my_mapping_count": OutcomeMapping.objects.filter(mapped_by=request.user).count(),
        "my_decision_count": requests.filter(
            evaluator=request.user, status__in=EquivalencyRequest.DECIDED_STATUSES
        ).count(),
        "waiting": requests.filter(status=Status.SUBMITTED).order_by("submitted_at")[:5],
        "my_reviews": requests.filter(status=Status.UNDER_REVIEW, evaluator=request.user)[:5],
    }
    return render(request, "dashboards/evaluator.html", context)


@never_cache
@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    counts = dict(User.objects.values_list("role").annotate(n=Count("id")))
    context = {
        "total_users": sum(counts.values()),
        "student_count": counts.get(User.Role.STUDENT, 0),
        "evaluator_count": counts.get(User.Role.EVALUATOR, 0),
        "admin_count": counts.get(User.Role.ADMIN, 0),
        "recent_users": User.objects.order_by("-date_joined")[:5],
        "program_count": Program.objects.count(),
        "course_count": Course.objects.count(),
        "issuer_count": CredentialIssuer.objects.count(),
        "request_total": EquivalencyRequest.objects.count(),
        "request_counts": status_counts(EquivalencyRequest.objects.all()),
        "recent_activity": RequestActivity.objects.select_related("request", "actor")[:6],
    }
    return render(request, "dashboards/admin.html", context)


@never_cache
@role_required(User.Role.ADMIN)
def user_list(request):
    users = User.objects.all()
    query = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
            | Q(student_number__icontains=query)
        )
    if role in User.Role.values:
        users = users.filter(role=role)
    return render(
        request,
        "accounts/user_list.html",
        {"users": users, "query": query, "role": role, "roles": User.Role.choices},
    )


@never_cache
@role_required(User.Role.ADMIN)
def user_edit_role(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target == request.user:
        messages.error(request, "You cannot change your own role or deactivate your own account.")
        return redirect("accounts:user_list")

    if request.method == "POST":
        form = RoleForm(request.POST, instance=target)
        if form.is_valid():
            form.save()
            messages.success(request, f"Updated {target.username}: {target.get_role_display()}.")
            return redirect("accounts:user_list")
    else:
        form = RoleForm(instance=target)
    return render(request, "accounts/user_edit_role.html", {"form": form, "target": target})


@never_cache
@login_required
def profile(request):
    # Always the logged-in user's own record; there is no user id in the URL.
    return render(request, "accounts/profile.html", {"profile_user": request.user})


@never_cache
@login_required
def profile_edit(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("accounts:profile")
        messages.error(request, "Please correct the errors below.")
    else:
        form = ProfileForm(instance=request.user)
    return render(request, "accounts/profile_edit.html", {"form": form})


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Your password has been changed.")
        return response


# ---------- forgotten password ----------
# Django's token views: the link is single-use (the token depends on the password hash) and
# expires after PASSWORD_RESET_TIMEOUT. The "sent" page looks the same whether or not the
# email belongs to an account, so the form cannot be used to find out who has one.

class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/emails/password_reset_email.txt"
    html_email_template_name = "accounts/emails/password_reset_email.html"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"

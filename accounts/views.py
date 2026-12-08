from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache

from .decorators import role_required
from .forms import LoginForm, ProfileForm, RegistrationForm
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


@never_cache
@role_required(User.Role.STUDENT)
def student_dashboard(request):
    return render(request, "dashboards/student.html")


@never_cache
@role_required(User.Role.EVALUATOR)
def evaluator_dashboard(request):
    return render(request, "dashboards/evaluator.html")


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
    }
    return render(request, "dashboards/admin.html", context)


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

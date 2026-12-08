from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(LoginRequiredMixin):
    """Class-based view version of @role_required.

    Logged-out users go to the login page; logged-in users whose role is not
    in ``allowed_roles`` get a 403 page.
    """

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role not in self.allowed_roles:
            raise PermissionDenied("Your account role cannot open this page.")
        return super().dispatch(request, *args, **kwargs)

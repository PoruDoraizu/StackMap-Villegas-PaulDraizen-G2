from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Allow a view only to logged-in users with one of the given roles.

    Logged-out users are sent to the login page; logged-in users with another
    role get a 403 page, so typing another role's URL does not work.
    """

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("Your account role cannot open this page.")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator

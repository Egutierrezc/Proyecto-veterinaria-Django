from functools import wraps

from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.utils import timezone

from .models import UserSession


def session_required(view_func):
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        session_key = request.session.session_key
        is_valid_session = bool(
            session_key
            and UserSession.objects.filter(
                user=request.user,
                django_session_key=session_key,
                is_revoked=False,
                expires_at__gt=timezone.now(),
            ).exists()
        )
        if not is_valid_session:
            login_redirect = redirect_to_login(request.get_full_path())
            logout(request)
            return login_redirect

        return view_func(request, *args, **kwargs)

    return wrapped_view

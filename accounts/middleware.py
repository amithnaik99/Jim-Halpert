"""Middleware enforcing the first-login mandatory password change."""

from django.shortcuts import redirect


class ForcePasswordChangeMiddleware:
    """Block app access until a flagged user (USN + default password) changes it.

    Public pages, login/logout, static/media files and the change-password
    screen remain reachable so the user can complete the reset.

    Note: this middleware runs before URL resolution, so ``request.resolver_match``
    is not available yet. Allowed locations are therefore matched by path.
    """

    # Path prefixes that stay accessible while a password change is pending.
    ALLOWED_PREFIXES = (
        "/accounts/login/",
        "/accounts/logout/",
        "/accounts/first-login/password/",
        "/static/",
        "/media/",
        "/campus/",  # public campus navigation
    )
    # Exact public paths (landing page and Get Help).
    ALLOWED_EXACT_PATHS = {"/", "/help/"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and getattr(user, "must_change_password", False)
            and not self._is_allowed(request.path)
        ):
            return redirect("accounts:force_password_change")
        return self.get_response(request)

    def _is_allowed(self, path):
        if path in self.ALLOWED_EXACT_PATHS:
            return True
        return path.startswith(self.ALLOWED_PREFIXES)

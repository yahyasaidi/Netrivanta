"""Role-based permission classes shared by every API view.

All classes require an authenticated, active user.  Inactive accounts are
treated the same as unauthenticated ones — they may not use the API at all.

has_role() is a plain function so it can be called from non-view code (e.g.
TechnicianListView, which checks the role manually before returning data).
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Role


def has_role(user, *roles) -> bool:
    """Return True when user is authenticated, active, and has one of the given roles."""
    return bool(user and user.is_authenticated and user.is_active and user.role in roles)


class IsAdministrator(BasePermission):
    """Only administrators may access this view at all."""

    def has_permission(self, request, view):
        return has_role(request.user, Role.ADMINISTRATOR)


class IsAdministratorOrReadOnly(BasePermission):
    """Any signed-in user may read; only administrators may write (POST/PATCH/etc.)."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            # GET and HEAD are allowed for any authenticated, active role.
            return has_role(request.user, *Role.values)
        return has_role(request.user, Role.ADMINISTRATOR)

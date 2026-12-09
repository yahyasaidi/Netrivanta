from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from apps.core.activity import log_activity
from apps.core.exceptions import ConflictError

from .models import Role, User

# Fields that can be set when creating or updating an account.
PROFILE_FIELDS = ["username", "first_name", "last_name", "email", "phone", "role"]


@transaction.atomic
def create_user(*, actor, password: str, **data) -> User:
    """Create a new account and validate the password before saving.

    validate_password checks minimum length, the common-password list, and
    similarity to the username. It raises DjangoValidationError, which the
    exception handler in core/exceptions.py converts to a 400 response.
    """
    user = User(**data)
    validate_password(password, user)
    user.set_password(password)
    user.save()
    log_activity(actor, "user.created", user, f"Created account {user.username} ({user.role})")
    return user


@transaction.atomic
def update_user(*, actor, user: User, **data) -> User:
    """Update an existing account.

    A person can't change their own role. Without this guard, the last
    administrator could accidentally demote themselves and lock everyone out.

    If a technician is being downgraded to another role, we release all their
    open work first so incidents and maintenance don't sit assigned to someone
    who can no longer act on them.
    """
    new_role = data.get("role", user.role)
    if user.pk == actor.pk and new_role != user.role:
        raise ConflictError("You cannot change your own role.")
    if user.role == Role.TECHNICIAN and new_role != Role.TECHNICIAN:
        # Losing technician access — unassign everything before the role changes.
        release_work(user, actor)
    for field, value in data.items():
        setattr(user, field, value)
    user.save()
    log_activity(actor, "user.updated", user, f"Updated account {user.username}")
    return user


@transaction.atomic
def set_user_active(*, actor, user: User, active: bool) -> User:
    """Activate or deactivate an account.

    Deactivating a technician releases their open work automatically so it
    goes back to the queue instead of sitting assigned to someone who can't
    log in anymore. You also can't deactivate your own account.
    """
    if user.pk == actor.pk and not active:
        raise ConflictError("You cannot deactivate your own account.")
    if not active:
        release_work(user, actor)
    user.is_active = active
    user.save(update_fields=["is_active"])
    action = "user.activated" if active else "user.deactivated"
    log_activity(actor, action, user, f"{'Activated' if active else 'Deactivated'} {user.username}")
    return user


def set_password(*, actor, user: User, password: str) -> None:
    """Change a password, running it through the same validators as create_user."""
    validate_password(password, user)
    user.set_password(password)
    user.save(update_fields=["password"])
    log_activity(actor, "user.password_changed", user, f"Password changed for {user.username}")


def release_work(user: User, actor) -> None:
    """Return all open work to the queue when a technician becomes unavailable.

    Called on deactivation and on role downgrade. The imports are inside the
    function to avoid a circular import — incidents and maintenance both import
    from accounts at the module level, so accounts can't import from them at
    the top of this file.
    """
    from apps.incidents.services import release_technician_incidents
    from apps.maintenance.services import release_technician_maintenance

    release_technician_incidents(user, actor)
    release_technician_maintenance(user, actor)
    # Clear the name from device and site records so they don't show a ghost.
    user.assigned_devices.update(assigned_technician=None)
    user.responsible_sites.update(responsible_technician=None)

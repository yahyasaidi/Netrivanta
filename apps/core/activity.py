from .models import ActivityLog


def log_activity(actor, action: str, target=None, description: str = "") -> ActivityLog:
    """Write one entry to the audit trail.

    actor       — the user who did the thing, or None for system actions
                  like the monitoring engine resolving an incident automatically.
    action      — a dotted string identifying what happened, e.g. "incident.created"
                  or "user.deactivated". Kept short so it's easy to filter.
    target      — any model instance. Its class name and pk are stored so the
                  entry can be linked back to the record later.
    description — a plain-language summary that shows up in the activity log UI.
    """
    # An unauthenticated request object can land here in tests. Treat it as a system action.
    if actor is not None and not actor.is_authenticated:
        actor = None

    return ActivityLog.objects.create(
        actor=actor,
        action=action,
        target_type=target._meta.model_name if target is not None else "",
        target_id=target.pk if target is not None else None,
        # Truncate at 300 characters to match the field length. Fall back to the action
        # string itself if no description was provided.
        description=(description or str(target or action))[:300],
    )

from apps.accounts.models import Role, User

from .models import Notification, NotificationKind


def notify(users, kind: str, title: str, link: str = "", dedupe_key: str = "", exclude=None) -> None:
    """Create a notification for each distinct active recipient.

    users      — any iterable that may contain User objects or Nones.
                 Nones are silently skipped (makes callers simpler).
    exclude    — the person who triggered the event. We skip them so they
                 don't get a notification about their own action.
    dedupe_key — when set, a second call with the same (recipient, key) pair
                 is a no-op. The database unique constraint handles this via
                 bulk_create's ignore_conflicts flag.
    """
    # Key by pk so duplicates in the users list are automatically collapsed.
    recipients = {u.pk: u for u in users if u is not None and u.is_active}
    if exclude is not None:
        recipients.pop(exclude.pk, None)
    Notification.objects.bulk_create(
        [
            Notification(recipient=user, kind=kind, title=title[:200], link=link,
                         dedupe_key=dedupe_key)
            for user in recipients.values()
        ],
        ignore_conflicts=bool(dedupe_key),
    )


def managers():
    """Return every active administrator and supervisor.

    Used when something happens that the whole oversight team needs to know about —
    a new critical incident, a device going offline, an automatic resolution, etc.
    """
    return list(
        User.objects.filter(role__in=[Role.ADMINISTRATOR, Role.SUPERVISOR], is_active=True)
    )


def notify_device_alert(device, title: str, source: str) -> None:
    """Notify managers and the device's assigned technician about a monitoring event.

    Simulated alerts get a [Simulated] prefix so nobody mistakes them for
    alerts about real equipment.
    """
    if source == "simulated":
        title = f"[Simulated] {title}"
    notify(
        [*managers(), device.assigned_technician],
        NotificationKind.DEVICE_ALERT,
        title,
        f"/devices/{device.pk}/monitoring/",
    )

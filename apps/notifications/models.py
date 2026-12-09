from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class NotificationKind(models.TextChoices):
    INCIDENT_ASSIGNED = "incident_assigned", "Incident assigned"
    INCIDENT_CRITICAL = "incident_critical", "Critical incident"
    INCIDENT_STATUS = "incident_status", "Incident update"
    MAINTENANCE_ASSIGNED = "maintenance_assigned", "Maintenance assigned"
    MAINTENANCE_UPCOMING = "maintenance_upcoming", "Upcoming maintenance"
    DEVICE_ALERT = "device_alert", "Device alert"


class Notification(models.Model):
    """An in-app message for one user.

    Notifications only live inside the app — there's no email or SMS for alerts.
    (Email is used for password reset only.)

    dedupe_key is for messages that should only appear once per event. When a
    key is set, the unique constraint on (recipient, dedupe_key) means a second
    bulk_create with ignore_conflicts simply does nothing — the duplicate is
    silently dropped. This is how 24-hour maintenance reminders work: the
    reminder job fires every hour, but each technician only ever sees one
    reminder per task per day.

    If a notification should always be delivered no matter what — like
    "incident assigned to you" — leave dedupe_key blank.
    """

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=24, choices=NotificationKind.choices)
    title = models.CharField(max_length=200)
    link = models.CharField(max_length=200, blank=True)
    dedupe_key = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    # Null means unread. We store a timestamp instead of a plain boolean so
    # we could later show something like "read 5 minutes ago" if we wanted to.
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # Only deduplicate when a key is actually set — an empty string means
            # "always deliver", so we exclude those rows from the unique constraint.
            models.UniqueConstraint(
                fields=["recipient", "dedupe_key"], condition=~Q(dedupe_key=""),
                name="notification_dedupe_unique",
            )
        ]
        indexes = [
            # The unread-count endpoint runs on every page load, so we index
            # only the unread rows instead of the whole table.
            models.Index(fields=["recipient"], condition=Q(read_at__isnull=True),
                         name="notification_unread_idx")
        ]

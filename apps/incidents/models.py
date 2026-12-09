from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.models import ReferencedModel
from apps.inventory.models import Level, NetworkDevice, Site


class IncidentStatus(models.TextChoices):
    OPEN = "open", "Open"
    ASSIGNED = "assigned", "Assigned"
    IN_PROGRESS = "in_progress", "In progress"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"


# Anything in this list means someone still needs to deal with this incident.
ACTIVE_INCIDENT = [IncidentStatus.OPEN, IncidentStatus.ASSIGNED, IncidentStatus.IN_PROGRESS]


class Priority(models.TextChoices):
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    URGENT = "urgent", "Urgent"


class IncidentSource(models.TextChoices):
    MANUAL = "manual", "Reported by a person"
    AUTOMATIC = "automatic", "Raised by monitoring"


class Incident(ReferencedModel):
    """A problem record tied to one network device.

    Incidents come from two places: someone on the team notices something and
    files it manually, or the monitoring engine opens one automatically when a
    device goes offline. The source field records which.

    A few design choices worth knowing about:
    - We copy the site from the device at creation time. If the device later
      gets transferred to a different site, the incident still shows where the
      problem actually happened.
    - reported_by is null for automatic incidents because the monitoring engine
      doesn't have a user account.
    - The database enforces the same lifecycle rules the service layer does.
      That way a concurrent request can't sneak past the checks in services.py
      and leave the incident in an inconsistent state.
    """

    REFERENCE_PREFIX = "INC"

    title = models.CharField(max_length=160)
    description = models.TextField()
    device = models.ForeignKey(NetworkDevice, on_delete=models.PROTECT, related_name="incidents")
    # Snapshot of the device's site at the time the incident was opened.
    # Keeps history accurate if the device moves later.
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="incidents")
    severity = models.CharField(max_length=10, choices=Level.choices, default=Level.MEDIUM)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    status = models.CharField(max_length=12, choices=IncidentStatus.choices,
                              default=IncidentStatus.OPEN)
    source = models.CharField(max_length=10, choices=IncidentSource.choices,
                              default=IncidentSource.MANUAL)
    # Null when the incident was opened by the monitoring engine rather than a person.
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="reported_incidents",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="assigned_incidents",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    resolution = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # Only one active automatic incident per device at a time.
            # This is the last safety net if two monitoring cycles overlap and both
            # try to open an incident — the second INSERT will fail with an IntegrityError
            # rather than creating a duplicate.
            models.UniqueConstraint(
                fields=["device"],
                condition=Q(source="automatic", status__in=["open", "assigned", "in_progress"]),
                name="incident_one_active_automatic_per_device",
            ),
            # You can't mark an incident "assigned" or "in progress" without a technician.
            # The database enforces this so the service layer can't accidentally skip it.
            models.CheckConstraint(
                condition=~Q(status__in=["assigned", "in_progress"])
                | Q(assigned_to__isnull=False),
                name="incident_assigned_requires_technician",
            ),
            # You can't resolve or close an incident without a resolution text and timestamp.
            # Same idea — belt-and-suspenders enforcement alongside the service checks.
            models.CheckConstraint(
                condition=~Q(status__in=["resolved", "closed"])
                | (Q(resolved_at__isnull=False) & ~Q(resolution="")),
                name="incident_resolved_requires_resolution",
            ),
        ]
        indexes = [
            # Covers the most common filters on the incident list page.
            models.Index(fields=["status", "severity"], name="incident_status_sev_idx"),
            # Powers the technician's "my incidents" view.
            models.Index(fields=["assigned_to", "status"], name="incident_assignee_idx"),
        ]

    def __str__(self):
        return f"{self.reference} {self.title}"


class NoteKind(models.TextChoices):
    NOTE = "note", "Investigation note"    # a person typed this
    SYSTEM = "system", "Timeline entry"   # the application wrote this automatically


class IncidentNote(models.Model):
    """One entry in an incident's history.

    Two kinds live here together:
    - NOTE entries are written by team members as they investigate. These show
      up as comments in the incident timeline.
    - SYSTEM entries are written by the service layer whenever something changes
      (assigned, status changed, device recovered, etc.). They form the
      chronological record of what happened and when.

    Together they give anyone reading the incident a full picture without having
    to piece together events from separate tables.
    """

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="notes")
    # Null for system entries — the monitoring engine has no user account.
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    kind = models.CharField(max_length=8, choices=NoteKind.choices, default=NoteKind.NOTE)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]

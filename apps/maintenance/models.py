from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.models import ReferencedModel
from apps.inventory.models import NetworkDevice, Site


class MaintenanceType(models.TextChoices):
    PREVENTIVE = "preventive", "Preventive"
    CORRECTIVE = "corrective", "Corrective"


class MaintenanceStatus(models.TextChoices):
    # Created but no date or technician yet — still being planned.
    PLANNED = "planned", "Planned"
    # Has both a date and an assigned technician — ready to go.
    SCHEDULED = "scheduled", "Scheduled"
    IN_PROGRESS = "in_progress", "In progress"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


# A task is "active" if it still needs attention — not yet finished or cancelled.
ACTIVE_MAINTENANCE = [
    MaintenanceStatus.PLANNED, MaintenanceStatus.SCHEDULED, MaintenanceStatus.IN_PROGRESS
]


class Maintenance(ReferencedModel):
    """A planned or ongoing maintenance task on a network device.

    Lifecycle:
      Planned → Scheduled (once a date and technician are both set) →
      In progress → Completed
      (or Cancelled from any active status)

    The service layer prevents double-booking: a device or a technician
    can't appear in two Scheduled or In-progress tasks with overlapping
    time windows. That check uses row-level locks so two simultaneous
    requests can't both see "no conflict" and both commit.

    scheduled_end is computed automatically on every save from scheduled_for
    plus estimated_minutes. It's used for overlap detection and for the
    is_overdue check — we never store it manually.
    """

    REFERENCE_PREFIX = "MNT"

    device = models.ForeignKey(
        NetworkDevice, on_delete=models.PROTECT, related_name="maintenance_tasks"
    )
    # Like Incident.site, we snapshot this at creation time so the history
    # still makes sense if the device moves to a different site later.
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="maintenance_tasks")
    maintenance_type = models.CharField(max_length=12, choices=MaintenanceType.choices)
    description = models.TextField()
    status = models.CharField(
        max_length=12, choices=MaintenanceStatus.choices, default=MaintenanceStatus.PLANNED
    )
    scheduled_for = models.DateTimeField(null=True, blank=True)
    # Capped at 7 days (10 080 minutes). Minimum 5 minutes.
    estimated_minutes = models.PositiveIntegerField(
        default=60, validators=[MinValueValidator(5), MaxValueValidator(10080)]
    )
    # Computed by save() every time. Don't set this field directly.
    scheduled_end = models.DateTimeField(null=True, blank=True, editable=False)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="maintenance_tasks",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    work_performed = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    # The admin who created the task. Separate from assigned_to because
    # the person who plans the work and the person who does it are often different.
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["scheduled_for", "-created_at"]
        constraints = [
            # Once a task is Scheduled, In progress, or Completed it must have
            # both a date and a technician. This mirrors the service rule and
            # gives us database-level assurance it can't be bypassed.
            models.CheckConstraint(
                condition=~Q(status__in=["scheduled", "in_progress", "completed"])
                | (Q(scheduled_for__isnull=False) & Q(assigned_to__isnull=False)),
                name="maintenance_scheduled_requires_date_and_technician",
            ),
            # You can't mark a task Completed without recording what was done.
            models.CheckConstraint(
                condition=~Q(status="completed")
                | (Q(completed_at__isnull=False) & ~Q(work_performed="")),
                name="maintenance_completed_requires_work",
            ),
        ]
        indexes = [models.Index(fields=["status", "scheduled_for"], name="maint_status_date_idx")]

    def save(self, *args, **kwargs):
        # Always keep scheduled_end in sync with the current date and duration.
        self.scheduled_end = (
            self.scheduled_for + timedelta(minutes=self.estimated_minutes)
            if self.scheduled_for else None
        )
        super().save(*args, **kwargs)

    @property
    def is_overdue(self) -> bool:
        """True if the scheduled window has passed but the task isn't finished yet."""
        return bool(
            self.status in ACTIVE_MAINTENANCE
            and self.scheduled_end
            and self.scheduled_end < timezone.now()
        )

    def __str__(self):
        return f"{self.reference} {self.device.name}"


class InterventionOutcome(models.TextChoices):
    RESOLVED = "resolved", "Problem resolved"
    PARTIAL = "partial", "Partially resolved"
    UNRESOLVED = "unresolved", "Not resolved"
    ESCALATED = "escalated", "Escalated"


class Intervention(ReferencedModel):
    """A written record of work a technician performed on a device.

    Technicians fill these in after a visit to document what they found,
    what they did, and what the outcome was.

    Optionally linked to an incident (the problem that triggered the visit)
    and/or a maintenance task (the scheduled job it was part of). The service
    makes sure any linked record belongs to the same device as the intervention.
    """

    REFERENCE_PREFIX = "INT"

    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="interventions"
    )
    device = models.ForeignKey(
        NetworkDevice, on_delete=models.PROTECT, related_name="interventions"
    )
    # Optional — a technician might make a visit that isn't tied to any open incident.
    incident = models.ForeignKey(
        "incidents.Incident", null=True, blank=True,
        on_delete=models.PROTECT, related_name="interventions",
    )
    # Optional — an ad-hoc visit might not be part of a formal maintenance task.
    maintenance = models.ForeignKey(
        Maintenance, null=True, blank=True, on_delete=models.PROTECT, related_name="interventions"
    )
    performed_at = models.DateTimeField()
    problem = models.TextField()
    diagnostics = models.TextField(blank=True)
    actions_performed = models.TextField()
    outcome = models.CharField(max_length=12, choices=InterventionOutcome.choices)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-performed_at", "-id"]

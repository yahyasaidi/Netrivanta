"""Maintenance scheduling, task lifecycle and intervention records."""

from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core.activity import log_activity
from apps.core.exceptions import ConflictError
from apps.inventory.models import NetworkDevice
from apps.notifications.models import NotificationKind
from apps.notifications.services import notify

from .models import ACTIVE_MAINTENANCE, Intervention, Maintenance, MaintenanceStatus

S = MaintenanceStatus
EDITABLE_FIELDS = ["maintenance_type", "description", "scheduled_for", "estimated_minutes",
                   "assigned_to", "notes"]


def is_under_maintenance(device) -> bool:
    """Is someone actively working on this device right now?

    The monitoring engine calls this before deciding whether to open an incident
    for a device that just went offline. If a maintenance task is In progress,
    the outage is expected — we record a suppressed event instead of an incident.
    """
    return device.maintenance_tasks.filter(status=S.IN_PROGRESS).exists()


def _link(task):
    return f"/maintenance/{task.pk}/"


def _lock(task):
    """Re-fetch the task with a row lock before making any changes.

    Prevents two simultaneous requests (say, two admins clicking at the same time)
    from both passing a state check and then both committing conflicting updates.
    """
    return Maintenance.objects.select_for_update(of=("self",)).get(pk=task.pk)


def _require_admin(actor):
    if actor.role != Role.ADMINISTRATOR:
        raise PermissionDenied("Only an administrator can do this.")


def _require_worker(actor, task):
    """Allow the assigned technician or any administrator to proceed."""
    if actor.role != Role.ADMINISTRATOR and not (
        actor.role == Role.TECHNICIAN and task.assigned_to_id == actor.pk
    ):
        raise PermissionDenied("Only the assigned technician or an administrator can do this.")


def _check_assignee(user):
    """Raise if the proposed assignee isn't an active technician."""
    if user is not None and (user.role != Role.TECHNICIAN or not user.is_active):
        raise ValidationError({"assigned_to": "Choose an active technician."})


def _check_overlap(task):
    """Refuse to save if this task would double-book a device or a technician.

    Two tasks overlap when their time windows intersect:
      task starts before other ends  AND  task ends after other starts.

    We lock the device row and the technician row before running the check.
    Without those locks, two simultaneous requests could both see "no conflict"
    and both commit — leaving two tasks booked for the same slot.
    """
    if not task.scheduled_for:
        return
    # Lock both rows so concurrent requests can't slip past this check at the same time.
    NetworkDevice.objects.select_for_update().get(pk=task.device_id)
    if task.assigned_to_id:
        User.objects.select_for_update().get(pk=task.assigned_to_id)
    end = task.scheduled_for + timedelta(minutes=task.estimated_minutes)
    # The conflict applies to either the same device or the same technician.
    resources = Q(device_id=task.device_id)
    if task.assigned_to_id:
        resources |= Q(assigned_to_id=task.assigned_to_id)
    clash = (
        Maintenance.objects.filter(
            resources, status__in=[S.SCHEDULED, S.IN_PROGRESS],
            scheduled_for__lt=end, scheduled_end__gt=task.scheduled_for,
        )
        .exclude(pk=task.pk)   # don't flag the task against itself when updating
        .first()
    )
    if clash:
        subject = "This device" if clash.device_id == task.device_id else "This technician"
        raise ConflictError(f"{subject} is already booked by {clash.reference} at that time.")


def _check_future(moment):
    """Reject dates more than 5 minutes in the past.

    The 5-minute grace covers the gap between someone picking a time in the
    form and the request reaching the server.
    """
    if moment and moment < timezone.now() - timedelta(minutes=5):
        raise ValidationError({"scheduled_for": "The date cannot be in the past."})


def _notify_assignment(task, actor):
    notify([task.assigned_to], NotificationKind.MAINTENANCE_ASSIGNED,
           f"{task.reference} assigned to you: {task.device.name}", _link(task), exclude=actor)


@transaction.atomic
def create_maintenance(*, actor, device, **data) -> Maintenance:
    """Create a new maintenance task.

    If the task already has both a date and a technician, it goes straight
    to Scheduled. Without one or both it starts as Planned and can be
    promoted later when the missing info is filled in.
    """
    _require_admin(actor)
    if not device.is_active:
        raise ConflictError("Maintenance cannot be planned on an inactive device.")
    task = Maintenance(device=device, site=device.site, created_by=actor, **data)
    _check_assignee(task.assigned_to)
    _check_future(task.scheduled_for)
    if task.scheduled_for and task.assigned_to:
        _check_overlap(task)
        task.status = S.SCHEDULED
    task.save()
    log_activity(actor, "maintenance.created", task, f"{task.reference} created")
    if task.assigned_to:
        _notify_assignment(task, actor)
    return task


@transaction.atomic
def update_maintenance(*, actor, task, **data) -> Maintenance:
    """Update a maintenance task's details.

    Once a task is In progress, only notes and description can change —
    we don't want to reschedule something that has already started.
    After saving, status is recomputed based on whether a date and technician
    are both present.
    """
    _require_admin(actor)
    task = _lock(task)
    if task.status not in ACTIVE_MAINTENANCE:
        raise ConflictError("Completed or cancelled maintenance cannot be changed.")
    if task.status == S.IN_PROGRESS and set(data) - {"notes", "description"}:
        raise ConflictError("Only notes and description can change while work is in progress.")
    previous_assignee, previous_date = task.assigned_to_id, task.scheduled_for
    for field in EDITABLE_FIELDS:
        if field in data:
            setattr(task, field, data[field])
    _check_assignee(task.assigned_to)
    if task.scheduled_for != previous_date:
        _check_future(task.scheduled_for)
    if task.status != S.IN_PROGRESS:
        # Recalculate status now that the date/technician may have changed.
        if task.scheduled_for and task.assigned_to:
            _check_overlap(task)
            task.status = S.SCHEDULED
        else:
            task.status = S.PLANNED
    task.save()
    log_activity(actor, "maintenance.updated", task, f"{task.reference} updated")
    if task.assigned_to_id and task.assigned_to_id != previous_assignee:
        _notify_assignment(task, actor)
    return task


@transaction.atomic
def transition_maintenance(*, actor, task, action: str, work_performed: str = "") -> Maintenance:
    """Move a task through its lifecycle.

    start    — Scheduled → In progress   (assigned technician or admin)
    complete — In progress → Completed   (requires a description of what was done)
    cancel   — any active status → Cancelled   (admin only)
    """
    task = _lock(task)
    if action == "start":
        _require_worker(actor, task)
        if task.status != S.SCHEDULED:
            raise ConflictError("Only scheduled maintenance can be started.")
        task.status, task.started_at = S.IN_PROGRESS, timezone.now()
    elif action == "complete":
        _require_worker(actor, task)
        if task.status != S.IN_PROGRESS:
            raise ConflictError("Only maintenance in progress can be completed.")
        if not work_performed.strip():
            raise ValidationError({"work_performed": "Describe the work performed."})
        task.status, task.completed_at = S.COMPLETED, timezone.now()
        task.work_performed = work_performed.strip()
    elif action == "cancel":
        _require_admin(actor)
        if task.status not in ACTIVE_MAINTENANCE:
            raise ConflictError("This maintenance is already finished.")
        task.status = S.CANCELLED
    else:
        raise ValidationError({"action": "Unknown action."})
    task.save()
    log_activity(actor, f"maintenance.{action}", task,
                 f"{task.reference} is now {task.get_status_display().lower()}")
    return task


def allowed_actions(user, task) -> list[str]:
    """List the actions this user can take on this task right now.

    The API sends this list to the front end so it knows which buttons to show.
    The server still verifies permissions when the user actually submits an action —
    this list is just a convenience hint, not the enforcement.
    """
    actions = []
    worker = user.role == Role.ADMINISTRATOR or (
        user.role == Role.TECHNICIAN and task.assigned_to_id == user.pk
    )
    if worker and task.status == S.SCHEDULED:
        actions.append("start")
    if worker and task.status == S.IN_PROGRESS:
        actions.append("complete")
    if user.role == Role.ADMINISTRATOR and task.status in ACTIVE_MAINTENANCE:
        actions += ["cancel", "edit"]
    return actions


def cancel_pending_for_device(device, actor) -> None:
    """Cancel all active maintenance tasks when a device is deactivated.

    There's no point keeping scheduled work for a device that's been retired.
    We append a note to each task so the history is clear about why it was cancelled.
    """
    for task in device.maintenance_tasks.filter(status__in=ACTIVE_MAINTENANCE):
        task.status = S.CANCELLED
        task.notes = f"{task.notes}\nCancelled because the device was deactivated.".strip()
        task.save()


def release_technician_maintenance(user, actor) -> None:
    """Move all of a technician's active tasks back to Planned.

    Called when their account is deactivated or their role changes so tasks
    don't stay assigned to someone who can no longer work them. We also clear
    started_at so the task looks properly unstarted again.
    """
    for task in Maintenance.objects.filter(assigned_to=user, status__in=ACTIVE_MAINTENANCE):
        task.assigned_to, task.status, task.started_at = None, S.PLANNED, None
        task.save()


def send_upcoming_reminders() -> int:
    """Send a reminder to technicians about tasks starting in the next 24 hours.

    The dedupe_key means each task only gets one reminder per day, even if
    this function runs multiple times (which it will — the worker calls it
    roughly every hour).
    """
    now = timezone.now()
    tasks = Maintenance.objects.select_related("assigned_to", "device").filter(
        status=S.SCHEDULED, scheduled_for__gte=now, scheduled_for__lte=now + timedelta(hours=24)
    )
    for task in tasks:
        notify([task.assigned_to], NotificationKind.MAINTENANCE_UPCOMING,
               f"{task.reference} starts within 24 hours: {task.device.name}", _link(task),
               dedupe_key=f"reminder-{task.pk}-{timezone.localdate(task.scheduled_for)}")
    return len(tasks)


@transaction.atomic
def save_intervention(*, actor, intervention: Intervention | None = None, **data) -> Intervention:
    """Create or update an intervention record.

    Supervisors can read interventions but not write them — that's the technician's job.
    Technicians always record under their own name and can only edit their own records.
    Administrators can create on behalf of anyone and edit anything.

    Two things are validated beyond the basic field checks:
    - performed_at can't be in the future (5-minute grace for clock skew).
    - Any linked incident or maintenance task must belong to the same device.
    """
    if actor.role == Role.SUPERVISOR:
        raise PermissionDenied("Supervisors cannot record interventions.")
    creating = intervention is None
    if creating:
        intervention = Intervention()
        # Technicians always record under their own name, no exceptions.
        if actor.role == Role.TECHNICIAN:
            data["technician"] = actor
        else:
            data.setdefault("technician", actor)
    else:
        if actor.role != Role.ADMINISTRATOR and intervention.technician_id != actor.pk:
            raise PermissionDenied("Only the author or an administrator can edit this record.")
        # Device and technician are fixed once an intervention is saved.
        data.pop("device", None)
        data.pop("technician", None)
    for field, value in data.items():
        setattr(intervention, field, value)
    if intervention.performed_at > timezone.now() + timedelta(minutes=5):
        raise ValidationError({"performed_at": "An intervention cannot be dated in the future."})
    # Make sure any linked record actually belongs to this device.
    for name in ("incident", "maintenance"):
        linked = getattr(intervention, name)
        if linked is not None and linked.device_id != intervention.device_id:
            raise ValidationError({name: "This record belongs to a different device."})
    intervention.save()
    verb = "recorded" if creating else "updated"
    log_activity(actor, f"intervention.{verb}", intervention,
                 f"{intervention.reference} {verb}")
    return intervention
